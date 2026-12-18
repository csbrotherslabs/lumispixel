"""Isolated-test admission; production activation remains explicitly disabled."""
from uuid import UUID
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from ..access import Capability
from ..models import InternalAuditEvent
from .models import ReportRequest
from .permissions import authorize_report
from .periods import window

def _enabled():
    if not getattr(settings, "LUMISPIXEL_ISOLATED_TEST_SETTINGS", False):
        raise PermissionDenied("Reporting admission is not activated.")

def _audit(current, row, action):
    InternalAuditEvent.objects.create(
        actor=getattr(current, "employee_profile", None), category="security",
        action=f"iw15.report.{action}", target_type="iw15_report",
        target_id=str(row.pk), summary={"request": "Admitted internal report request",
            "cancel": "Cancelled internal report request",
            "claim": "Claimed internal report attempt", "success": "Published private report artifact",
            "failed": "Internal report attempt failed", "download": "Authorized report download",
            "purge": "Purged private report artifact", "schedule": "Configured internal report schedule",
            "pause": "Paused internal report schedule", "resume": "Resumed internal report schedule",
            "retry": "Requested report retry", "notify": "Created internal report notice"}[action])

def request_report(actor, key, period, *, token, format, currency="", notify_owner=False):
    return _admit_report(actor,key,period,token=token,format=format,currency=currency,notify_owner=notify_owner)


@transaction.atomic
def _admit_report(actor, key, period, *, token, format, currency="", notify_owner=False, schedule=None):
    _enabled()
    current, definition = authorize_report(actor, key, Capability.REPORTING_GENERATE)
    period = window(period)
    monetary = definition.currency_required
    if (not isinstance(token, UUID) or not isinstance(format, str) or format not in definition.formats
            or not isinstance(currency, str) or (currency not in SUPPORTED_CURRENCIES if monetary else currency != "")):
        raise ValidationError("Invalid report parameters.")
    if type(notify_owner) is not bool:
        raise ValidationError("Invalid report notification setting.")
    if notify_owner:
        from .permissions import _identity
        _identity(current, Capability.REPORTING_DISTRIBUTION_MANAGE)
    if schedule is not None and (schedule.owner_id != current.pk or not schedule.active or
            (schedule.report_key,schedule.definition_version,schedule.format,schedule.currency,schedule.notify_owner) !=
            (key,definition.version,format,currency,notify_owner)):
        raise PermissionDenied
    params = dict(schedule_id=schedule.pk if schedule else None, notify_owner=notify_owner, report_key=key, definition_version=definition.version,
                  period_start=period.start, period_end=period.end, format=format, currency=currency)
    row, created = ReportRequest.objects.get_or_create(owner=current, token=token, defaults=params)
    if any(getattr(row, k) != v for k, v in params.items()):
        raise ValidationError("Report request identity collision.")
    if created:
        _audit(current, row, "request")
    return row

def _owned(actor, request_id, *, capability=Capability.REPORTING_READ, lock=False):
    # Lookup is deliberately owner-scoped, including for superusers.
    from .permissions import _identity
    current = _identity(actor, capability)
    if not isinstance(request_id, UUID):
        raise PermissionDenied
    rows = ReportRequest.objects.filter(owner=current)
    if lock:
        rows = rows.select_for_update()
    row = rows.filter(pk=request_id).first()
    if row is None:
        raise PermissionDenied
    current, definition = authorize_report(current, row.report_key, capability)
    if row.definition_version != definition.version:
        raise PermissionDenied
    return current, row

def get_request(actor, request_id):
    return _owned(actor, request_id)[1]

@transaction.atomic
def cancel_request(actor, request_id):
    _enabled()
    current, row = _owned(actor, request_id, capability=Capability.REPORTING_GENERATE, lock=True)
    if row.runs.exists():
        raise ValidationError("Request has execution history.")
    if row.status == ReportRequest.Status.REQUESTED:
        row.status = ReportRequest.Status.CANCELLED
        row.cancelled_at = timezone.now()
        row.save(update_fields=["status", "cancelled_at"])
        _audit(current, row, "cancel")
    return row

