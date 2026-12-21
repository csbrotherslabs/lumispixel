"""Trusted server-side capture and bounded projection; no HTTP producers yet.

Capture and processing are deliberately restricted to isolated test settings
until producer/policy approval. The event row is the durable database outbox.
"""
from collections import Counter
from datetime import timedelta, timezone as utc_timezone
from hashlib import sha256

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from .iw14_models import ProductEvent, ProductEventKind, ProductWorkspaceDay, V1_KINDS, ENTRY_KINDS
from .iw14_contracts import GROWTH_KEYS
from .models import MetricAggregationLease, MetricDefinition, MetricSnapshot

LEASE = "iw14-product-events"
MAX_BATCH = 500
LATE_WINDOW = timedelta(days=7)



def _enabled(flag):
    # No production activation path in Batch A, even if a setting is overridden.
    return bool(getattr(settings, "LUMISPIXEL_ISOLATED_TEST_SETTINGS", False)
                and getattr(settings, flag, False))


def event_identity(kind, source_id):
    version = 1 if kind in V1_KINDS else 2
    identity_kind = "workspace.created" if kind in ENTRY_KINDS else kind
    return version, sha256(f"iw14:v{version}:{identity_kind}:{source_id}".encode("ascii")).hexdigest()


def finalized_photo_sources():
    from apps.galleries.models import GalleryPhoto
    from django.db.models.functions import Coalesce
    return (GalleryPhoto.objects.filter(status=GalleryPhoto.Status.COMPLETED,
        file_size__gt=0, gallery__photographer_id=F("photographer_id")).exclude(file="")
        .filter(Q(multipart_upload__isnull=True) | Q(
            multipart_upload__completed_at__isnull=False, multipart_upload__aborted_at__isnull=True,
            multipart_upload__photographer_id=F("photographer_id"), multipart_upload__gallery_id=F("gallery_id")))
        .annotate(finalized_at=Coalesce("multipart_upload__completed_at", "created_at"))
        .filter(finalized_at__gte=F("gallery__created_at")).order_by())


def _source(kind, source_id, workspace_id):
    """Only allowlisted canonical creation facts; never trust client timestamps."""
    from apps.clients.models import Client, Lead
    from apps.galleries.models import Gallery

    from apps.accounts.models import PhotographerProfile
    if kind == ProductEventKind.UPLOAD_FINALIZED:
        row = finalized_photo_sources().filter(pk=source_id, photographer_id=workspace_id).values("finalized_at").first()
        if row is None:
            raise ValidationError("Finalized image evidence unavailable in workspace.")
        return row["finalized_at"]
    if kind in ENTRY_KINDS or kind in (ProductEventKind.OWNER_VERIFIED, ProductEventKind.ONBOARDING_COMPLETED):
        if source_id != workspace_id:
            raise ValidationError("Workspace source identity mismatch.")
        row = PhotographerProfile.objects.filter(pk=workspace_id).values(
            "created_at", "updated_at", "onboarding_completed", "user__email_verified", "user__email_verified_at").first()
        if row is None:
            raise ValidationError("Workspace source unavailable.")
        if kind == ProductEventKind.OWNER_VERIFIED:
            if not row["user__email_verified"] or row["user__email_verified_at"] is None:
                raise ValidationError("Verification evidence unavailable.")
            return row["user__email_verified_at"]
        if kind == ProductEventKind.ONBOARDING_COMPLETED:
            if not row["onboarding_completed"]:
                raise ValidationError("Completed onboarding evidence unavailable.")
            return row["updated_at"]
        return row["created_at"]
    sources = {
        ProductEventKind.GALLERY_CREATED: Gallery,
        ProductEventKind.LEAD_CREATED: Lead,
        ProductEventKind.CLIENT_CREATED: Client,
    }
    if kind not in sources:
        raise ValidationError("Unsupported product event kind.")
    row = sources[kind].objects.filter(pk=source_id, photographer_id=workspace_id).order_by().values(
        "created_at").first()
    if row is None:
        raise ValidationError("Source unavailable in workspace.")
    return row["created_at"]


def capture_creation(kind, *, source_id, workspace_id):
    """Record one immutable allowlisted transition fact in the caller's source transaction.

    Callers must already have authorized the source transition. This is not an
    authorization service, public endpoint, or generic event ingestion API.
    """
    if not _enabled("IW14_EVENT_CAPTURE_ENABLED"):
        return None
    if not connection.in_atomic_block:
        raise ValidationError("Capture requires a source transaction.")
    if (not isinstance(kind, str) or kind not in ProductEventKind.values
            or type(source_id) is not int or type(workspace_id) is not int
            or not 0 < source_id <= 2**63-1 or not 0 < workspace_id <= 2**63-1):
        raise ValidationError("Invalid product event identity.")
    occurred_at = _source(kind, source_id, workspace_id)
    now = timezone.now()
    if not timezone.is_aware(occurred_at) or occurred_at > now:
        raise ValidationError("Invalid source occurrence time.")
    # Digest is stable across retries and source reassignment, not a claim of anonymity.
    version, digest = event_identity(kind, source_id)
    defaults = dict(workspace_id=workspace_id, kind=kind, occurred_at=occurred_at,
                    schema_version=version, policy_version=1)
    with transaction.atomic():
        prior = ProductEvent.objects.filter(source_digest=digest).first()
        if prior is None:
            if now - occurred_at > LATE_WINDOW:
                raise ValidationError("Source outside bounded capture window.")
            prior, _ = ProductEvent.objects.get_or_create(source_digest=digest, defaults=defaults)
        compare = defaults
        if kind == ProductEventKind.ONBOARDING_COMPLETED:
            # Preserve first completion time on replay of a mutable profile.
            compare = {k:v for k,v in defaults.items() if k != "occurred_at"}
        if any(getattr(prior, field) != value for field, value in compare.items()):
            raise ValidationError("Conflicting product event identity.")
        return prior


def _invalidate_snapshots(days, now):
    if not days:
        return
    # Bounded by MAX_BATCH; invalidate all exact-period observations affected by
    # the new evidence, not just the daily slice. Older observations remain intact.
    from datetime import datetime, time
    affected = Q(pk__in=[])
    for day in sorted(days):
        start = datetime.combine(day, time.min, tzinfo=utc_timezone.utc)
        affected |= Q(period_start__lt=start+timedelta(days=61), period_end__gt=start-timedelta(days=60))
    MetricSnapshot.objects.filter(affected, definition__key__in=GROWTH_KEYS,
                                  status="measured", calculated_at__lte=now).update(refresh_failed_at=now)


def process_pending(*, limit=MAX_BATCH):
    """Process at most one batch. Serialize workers via the existing lease.

    No sequence watermark: a transaction committing an older ID later remains
    pending. Projection and acknowledgement commit together, so replay is safe.
    """
    if not _enabled("IW14_EVENT_PROCESSING_ENABLED"):
        return {"status": "disabled", "processed": 0}
    if type(limit) is not int or not 1 <= limit <= MAX_BATCH:
        raise ValidationError("Invalid event projection batch size.")
    MetricAggregationLease.objects.get_or_create(key=LEASE)
    with transaction.atomic():
        # Coordinate with IW5 publication's definition-lock order before
        # changing evidence or invalidating snapshots.
        list(MetricDefinition.objects.select_for_update().filter(key__in=GROWTH_KEYS)
             .order_by("pk").values_list("pk", flat=True))
        lease = MetricAggregationLease.objects.select_for_update().get(key=LEASE)
        rows = list(ProductEvent.objects.select_for_update().filter(
            projected_at__isnull=True).order_by("pk")[:limit])
        counts = Counter((r.workspace_id, r.occurred_at.astimezone(utc_timezone.utc).date(), r.kind)
                         for r in rows)
        now = timezone.now()
        for (workspace, day, kind), count in sorted(counts.items()):
            row, created = ProductWorkspaceDay.objects.get_or_create(
                workspace_id=workspace, day=day, kind=kind,
                defaults={"event_count": count, "updated_at": now})
            if not created:
                ProductWorkspaceDay.objects.filter(pk=row.pk).update(
                    event_count=F("event_count")+count, updated_at=now)
        if rows:
            ProductEvent.objects.filter(pk__in=[r.pk for r in rows]).update(projected_at=now)
            _invalidate_snapshots({key[1] for key in counts}, now)
        lease.last_success_at = now
        lease.last_error_code = ""
        lease.save(update_fields=["last_success_at", "last_error_code"])
        return {"status": "succeeded", "processed": len(rows)}


def process_scheduled_batch():
    """Trusted worker task, with durable sanitized failure evidence."""
    if not _enabled("IW14_EVENT_PROCESSING_ENABLED"):
        return {"status": "disabled", "processed": 0}
    started = timezone.now()
    try:
        return process_pending()
    except Exception:
        with transaction.atomic():
            lease, _ = MetricAggregationLease.objects.select_for_update().get_or_create(key=LEASE)
            if lease.last_success_at is None or lease.last_success_at < started:
                lease.last_error_code = "projection_failed"
                lease.save(update_fields=["last_error_code"])
        raise
