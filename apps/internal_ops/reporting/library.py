"""Owner-scoped metadata and revalidated, private artifact download."""
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone

from ..access import Capability
from .execution import _authorize, _document
from .models import ReportArtifact, ReportRequest, ReportRun
from .permissions import _identity, catalog
from .rendering import digest, MAX_BYTES
from .services import _audit, _enabled, _owned


def library(actor, *, limit=20, before=None):
    _enabled()
    if type(limit) is not int or not 1<=limit<=50:
        raise ValidationError("Invalid report library page size.")
    current=_identity(actor,Capability.REPORTING_READ)
    permitted=Q(pk__in=[])
    for definition in catalog(current):
        if definition.formats:
            permitted |= Q(report_key=definition.key,definition_version=definition.version)
    qs=ReportRequest.objects.filter(permitted,owner=current)
    if before is not None:
        if (not isinstance(before,tuple) or len(before)!=2 or not isinstance(before[0],datetime)
                or not timezone.is_aware(before[0]) or not isinstance(before[1],UUID)):
            raise ValidationError("Invalid report library cursor.")
        stamp,pk=before
        qs=qs.filter(Q(created_at__lt=stamp)|Q(created_at=stamp,pk__lt=pk))
    latest=ReportRun.objects.filter(request_id=OuterRef("pk")).order_by("-attempt")
    return list(qs.annotate(attempt_state=Subquery(latest.values("status")[:1]),
                    attempt_number=Subquery(latest.values("attempt")[:1]),
                    error_code=Subquery(latest.values("error_code")[:1]),
                    attempt_started=Subquery(latest.values("started_at")[:1]),
                    attempt_finished=Subquery(latest.values("finished_at")[:1]))
        .order_by("-created_at","-pk").values("pk","report_key","definition_version","format","currency",
            "period_start","period_end","status","created_at","attempt_state","attempt_number","error_code","attempt_started","attempt_finished",
            "artifact__expires_at","artifact__purged_at","artifact__byte_count")[:limit])


def download(actor,request_id):
    _enabled()
    current,row=_owned(actor,request_id,capability=Capability.REPORTING_EXPORT)
    _authorize(row,download=True)
    meta=ReportArtifact.objects.filter(request=row,run__request=row,run__status=ReportRun.Status.SUCCEEDED,
        purged_at__isnull=True,expires_at__gt=timezone.now()).values("pk","source_digest").first()
    if not meta:
        raise PermissionDenied
    # Re-observation invalidates artifacts when metrics, lineage, source
    # freshness, suppression or deletion evidence have changed. No stored
    # raw cohort evidence, and no download based solely on a historical grant.
    if digest(_document(row,current))!=meta["source_digest"]:
        raise PermissionDenied
    with transaction.atomic():
        current,row=_owned(current,request_id,capability=Capability.REPORTING_EXPORT,lock=True)
        _authorize(row,download=True)
        artifact=ReportArtifact.objects.select_for_update().filter(pk=meta["pk"],request=row,
            run__request=row,run__status=ReportRun.Status.SUCCEEDED,source_digest=meta["source_digest"],
            purged_at__isnull=True,expires_at__gt=timezone.now()).first()
        if artifact is None or artifact.payload is None or not 0<artifact.byte_count<=MAX_BYTES:
            raise PermissionDenied
        data=bytes(artifact.payload)
        if len(data)!=artifact.byte_count or sha256(data).hexdigest()!=artifact.checksum:
            raise PermissionDenied
        _audit(current,row,"download")
        return row.format,data


def attempt_history(actor, *, limit=50):
    """Bounded execution history; metadata only and current source authorization."""
    _enabled()
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValidationError("Invalid report activity page size.")
    current = _identity(actor, Capability.REPORTING_READ)
    permitted = Q(pk__in=[])
    for definition in catalog(current):
        if definition.formats:
            permitted |= Q(request__report_key=definition.key,
                           request__definition_version=definition.version)
    return list(ReportRun.objects.filter(permitted,request__owner=current)
        .order_by("-started_at","-pk").values("request__report_key","request__definition_version",
            "request__format","attempt","status","started_at","finished_at","error_code")[:limit])
