"""Fenced, bounded reporting execution using existing Celery conventions.

Database is the source of truth; no broker calls or rendering in transactions.
Only isolated test settings admit or execute work until release authorization.
"""
from datetime import timedelta
from hashlib import sha256
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone

from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from ..access import Capability
from ..intelligence_contracts import Period
from .models import ReportArtifact, ReportRequest, ReportRun, ReportSchedule
from .permissions import _identity, authorize_report
from .periods import window
from .preview import preview
from .rendering import digest, render, snapshot, MAX_BYTES
from .services import _audit, _enabled

MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=5)
RETRY_DELAY = timedelta(minutes=1)
RETENTION = timedelta(days=7)
RETRYABLE = ("render_failed","lease_expired")


def _valid_id(value):
    try:
        return value if isinstance(value,UUID) else UUID(value) if isinstance(value,str) else None
    except (ValueError,TypeError):
        return None


def _locked_request(pk):
    # Schedule -> request -> attempt ordering, consistent with materialization.
    info=ReportRequest.objects.filter(pk=pk).values("schedule_id").first()
    if info is None:
        return None
    if info["schedule_id"]:
        ReportSchedule.objects.select_for_update().get(pk=info["schedule_id"])
    row=ReportRequest.objects.select_for_update().filter(pk=pk).first()
    return row


def _authorize(row, *, download=False):
    if row.status!=ReportRequest.Status.REQUESTED or row.owner_id is None:
        raise PermissionDenied
    actor,definition=authorize_report(row.owner,row.report_key,Capability.REPORTING_EXPORT)
    if not download:
        authorize_report(actor,row.report_key,Capability.REPORTING_GENERATE)
    if (definition.version!=row.definition_version or row.format not in definition.formats
            or (row.currency not in SUPPORTED_CURRENCIES if definition.currency_required else row.currency!="")):
        raise PermissionDenied
    if row.schedule_id and not download:
        schedule=ReportSchedule.objects.get(pk=row.schedule_id)
        from .scheduling import _authorize as schedule_authorize
        schedule_authorize(actor,schedule.report_key,schedule.notify_owner)
        if (not schedule.active or schedule.owner_id!=row.owner_id or
                (schedule.report_key,schedule.definition_version,schedule.format,schedule.currency,schedule.notify_owner)!=
                (row.report_key,row.definition_version,row.format,row.currency,row.notify_owner)):
            raise PermissionDenied
    if row.notify_owner and not download:
        _identity(actor,Capability.REPORTING_DISTRIBUTION_MANAGE)
    window(Period(row.period_start,row.period_end))
    return actor


def _fail(row,run,code,actor=None):
    run.status=ReportRun.Status.FAILED
    run.finished_at=timezone.now()
    run.error_code=code
    run.save(update_fields=["status","finished_at","error_code"])
    _audit(actor,row,"failed")


@transaction.atomic
def claim(request_id):
    _enabled()
    pk=_valid_id(request_id)
    if pk is None:
        return None
    row=_locked_request(pk)
    if row is None or row.status!=ReportRequest.Status.REQUESTED:
        return None
    last=row.runs.order_by("-attempt").first()
    now=timezone.now()
    if last:
        if last.status==ReportRun.Status.SUCCEEDED:
            return None
        if last.status==ReportRun.Status.RUNNING:
            if last.started_at<=now-LEASE:
                _fail(row,last,"lease_expired")
            return None
        if (last.attempt>=MAX_ATTEMPTS or last.error_code not in RETRYABLE
                or last.finished_at is None or last.finished_at>now-RETRY_DELAY):
            return None
    run=ReportRun.objects.create(request=row,attempt=last.attempt+1 if last else 1)
    try:
        actor=_authorize(row)
    except (PermissionDenied,ValidationError):
        _fail(row,run,"access_denied")
        return None
    _audit(actor,row,"claim")
    return run.pk


def _document(row,actor):
    projection=preview(actor,row.report_key,Period(row.period_start,row.period_end),currency=row.currency)
    if projection.definition.version!=row.definition_version:
        raise PermissionDenied
    return snapshot(projection)


def _notice(actor,row,artifact):
    """Owner-only in-app notice. No EmailDelivery/EmailIntent or external send."""
    from apps.notifications.models import NotificationEventReceipt
    from apps.notifications.services import notify_user
    from django.urls import reverse
    event_key=sha256(f"iw15-report:{artifact.pk}".encode()).hexdigest()
    receipt,created=NotificationEventReceipt.objects.get_or_create(recipient=actor,event_key=event_key)
    if created:
        receipt.notification=notify_user(recipient=actor,title="Internal report available",
            message="Open the authorized reporting workspace to access your report.",
            action_url=reverse("internal_ops:report_download",args=[row.pk]),action_label="Open report")
        receipt.save(update_fields=["notification"])
    artifact.notified_at=timezone.now()
    artifact.save(update_fields=["notified_at"])
    _audit(actor,row,"notify")


@transaction.atomic
def finish(request_id,run_id,*,document=None,data=None,error=""):
    """Only the currently running, unexpired attempt can publish."""
    _enabled()
    row=_locked_request(request_id)
    if row is None:
        return False
    run=row.runs.select_for_update().filter(pk=run_id,status=ReportRun.Status.RUNNING).first()
    if run is None:
        return False
    if run.started_at<=timezone.now()-LEASE:
        _fail(row,run,"lease_expired")
        return False
    try:
        actor=_authorize(row)
    except (PermissionDenied,ValidationError):
        _fail(row,run,"access_denied")
        return False
    if error:
        _fail(row,run,error if error in RETRYABLE or error=="access_denied" else "render_failed",actor)
        return False
    if not isinstance(data,bytes) or not 0<len(data)<=MAX_BYTES or document is None:
        _fail(row,run,"render_failed",actor)
        return False
    # The final bounded read belongs inside the request/attempt fence, not
    # before acquiring it: evidence or access may change during lock waits.
    # This is not a global snapshot lock; download still re-observes evidence.
    try:
        source_digest=digest(document)
        current_digest=digest(_document(row,actor))
        actor=_authorize(row)
    except (PermissionDenied,ValidationError):
        _fail(row,run,"access_denied")
        return False
    except (TypeError,ValueError):
        _fail(row,run,"render_failed",actor)
        return False
    if current_digest!=source_digest:
        _fail(row,run,"render_failed",actor)
        return False
    if run.started_at<=timezone.now()-LEASE:
        _fail(row,run,"lease_expired",actor)
        return False
    artifact=ReportArtifact.objects.create(request=row,run=run,payload=data,byte_count=len(data),
        checksum=sha256(data).hexdigest(),source_digest=source_digest,expires_at=timezone.now()+RETENTION)
    run.status=ReportRun.Status.SUCCEEDED
    run.finished_at=timezone.now()
    run.save(update_fields=["status","finished_at"])
    _audit(actor,row,"success")
    if row.notify_owner:
        _notice(actor,row,artifact)
    return True


def execute(request_id):
    run_id=claim(request_id)
    if run_id is None:
        return False
    row=ReportRun.objects.select_related("request__owner").get(pk=run_id).request
    try:
        actor=_authorize(row)
        document=_document(row,actor)
        data=render(document,row.format)
    except (PermissionDenied,ValidationError):
        return finish(row.pk,run_id,error="access_denied")
    except Exception:
        # No provider/renderer exception content or personal data persisted.
        return finish(row.pk,run_id,error="render_failed")
    return finish(row.pk,run_id,document=document,data=data)


def due_ids(limit=20):
    _enabled()
    if type(limit) is not int or not 1<=limit<=20:
        raise ValidationError("Invalid report dispatch batch size.")
    latest=ReportRun.objects.filter(request_id=OuterRef("pk")).order_by("-attempt")
    now=timezone.now()
    qs=ReportRequest.objects.filter(status=ReportRequest.Status.REQUESTED).annotate(
        last_state=Subquery(latest.values("status")[:1]),last_attempt=Subquery(latest.values("attempt")[:1]),
        last_started=Subquery(latest.values("started_at")[:1]),last_finished=Subquery(latest.values("finished_at")[:1]),
        last_error=Subquery(latest.values("error_code")[:1])).filter(
            Q(last_state__isnull=True) | Q(last_state="running",last_started__lte=now-LEASE) |
            Q(last_state="failed",last_attempt__lt=MAX_ATTEMPTS,last_error__in=RETRYABLE,
              last_finished__lte=now-RETRY_DELAY))
    return list(qs.order_by("created_at","pk").values_list("pk",flat=True)[:limit])


@transaction.atomic
def _purge(pk):
    row=ReportArtifact.objects.select_for_update().defer("payload").filter(pk=pk,purged_at__isnull=True).first()
    if row is None or (row.expires_at>timezone.now() and row.request.owner_id is not None):
        return False
    row.payload=None
    row.purged_at=timezone.now()
    row.save(update_fields=["payload","purged_at"])
    _audit(None,row.request,"purge")
    return True


def purge_expired(limit=20):
    _enabled()
    if type(limit) is not int or not 1<=limit<=20:
        raise ValidationError("Invalid purge batch size.")
    ids=list(ReportArtifact.objects.filter(purged_at__isnull=True).filter(
        Q(expires_at__lte=timezone.now())|Q(request__owner__isnull=True)).order_by("expires_at","pk")
        .values_list("pk",flat=True)[:limit])
    return sum(_purge(pk) for pk in ids)


@transaction.atomic
def request_retry(actor,request_id):
    """Audited owner recovery; no resetting of attempts, timestamps or limits."""
    _enabled()
    current=_identity(actor,Capability.REPORTING_RECOVERY_MANAGE)
    if not isinstance(request_id,UUID):
        raise PermissionDenied
    row=_locked_request(request_id)
    if row is None or row.owner_id!=current.pk:
        raise PermissionDenied
    _authorize(row)
    latest=row.runs.order_by("-attempt").first()
    if latest is None:
        raise ValidationError("No report attempt to recover.")
    now=timezone.now()
    eligible=(latest.status==ReportRun.Status.RUNNING and latest.started_at<=now-LEASE) or (
        latest.status==ReportRun.Status.FAILED and latest.error_code in RETRYABLE
        and latest.attempt<MAX_ATTEMPTS and latest.finished_at is not None and latest.finished_at<=now-RETRY_DELAY)
    if not eligible:
        raise ValidationError("Report attempt is not eligible for retry.")
    _audit(current,row,"retry")
    def dispatch():
        from django.conf import settings
        if settings.CELERY_BROKER_URL!="memory://":
            return
        from ..tasks import execute_internal_report
        try:
            execute_internal_report.delay(str(row.pk))
        except Exception:
            pass  # durable scanner will pick up the same eligible request
    transaction.on_commit(dispatch)
    return row
