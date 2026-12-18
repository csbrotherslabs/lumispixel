"""Existing Email Operations handoff, explicitly local-memory test only.

No real recipient configuration, attachment, provider call, or production
activation. An owner can request a generic report-ready notice in isolation;
normal outbox lifecycle checks reauthorize again before claim.
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from ..access import Capability
from .execution import _authorize, _document, _valid_id
from .models import ReportArtifact, ReportRun
from .permissions import _identity
from .rendering import digest
from .services import _owned, _audit

KIND = "iw15.report.ready"


def _isolated_email():
    return (getattr(settings,"LUMISPIXEL_ISOLATED_TEST_SETTINGS",False)
            and settings.EMAIL_BACKEND=="django.core.mail.backends.locmem.EmailBackend"
            and settings.TRANSACTIONAL_EMAIL_TRANSPORT=="smtp"
            and settings.CELERY_BROKER_URL=="memory://")


def _metadata(row):
    return ReportArtifact.objects.filter(request=row,run__request=row,run__status=ReportRun.Status.SUCCEEDED,
        purged_at__isnull=True,expires_at__gt=timezone.now()).defer("payload").first()


def _eligible(row,artifact):
    if artifact is None:
        raise PermissionDenied
    actor=_authorize(row,download=True)
    _identity(actor,Capability.REPORTING_DISTRIBUTION_MANAGE)
    if not actor.email or digest(_document(row,actor))!=artifact.source_digest:
        raise PermissionDenied
    return actor


@transaction.atomic
def queue_report_email(actor,request_id):
    """Explicit opt-in by the owner, never invoked by a schedule or worker."""
    if not _isolated_email():
        raise PermissionDenied
    current,row=_owned(actor,request_id,capability=Capability.REPORTING_EXPORT,lock=True)
    artifact=_metadata(row)
    current=_eligible(row,artifact)
    from apps.notifications.email_delivery import queue_transactional_email, public_url
    link=public_url(reverse("internal_ops:report_download",args=[row.pk]))
    result=queue_transactional_email(event_key=f"iw15.report.ready:{artifact.pk}",
        recipients=(current.email,),subject="Internal report available",
        plain_body="An internal report is available. Sign in to your authorized workspace: "+link,
        expires_at=artifact.expires_at,lifecycle_kind=KIND,
        lifecycle_context={"request_id":str(row.pk),"artifact_id":str(artifact.pk)},sensitive=True)
    if result is None:
        raise PermissionDenied
    _audit(current,row,"notify")
    return result


def email_eligible(delivery):
    if not _isolated_email() or not delivery.sensitive:
        return False
    context=delivery.lifecycle_context
    if not isinstance(context,dict) or set(context)!={"request_id","artifact_id"}:
        return False
    request_id,artifact_id=_valid_id(context["request_id"]),_valid_id(context["artifact_id"])
    if request_id is None or artifact_id is None:
        return False
    artifact=ReportArtifact.objects.select_related("request__owner").defer("payload").filter(
        pk=artifact_id,request_id=request_id,run__request_id=request_id,run__status=ReportRun.Status.SUCCEEDED,
        purged_at__isnull=True,expires_at__gt=timezone.now()).first()
    if artifact is None or delivery.event_key!=f"iw15.report.ready:{artifact.pk}":
        return False
    if delivery.expires_at is None or delivery.expires_at>artifact.expires_at or delivery.expires_at<=timezone.now():
        return False
    try:
        actor=_eligible(artifact.request,artifact)
        return delivery.recipients==[actor.email] or (
            isinstance(delivery.recipients,list) and len(delivery.recipients)==1
            and isinstance(delivery.recipients[0],str) and delivery.recipients[0].casefold()==actor.email.casefold())
    except (PermissionDenied,ValidationError,ValueError):
        return False
