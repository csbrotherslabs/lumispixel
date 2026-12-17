"""Bounded synthetic activation reconciliation; never a production certificate."""
from datetime import date, time, timedelta
from django.conf import settings
from django.utils import timezone
from apps.accounts.models import PhotographerProfile
from apps.galleries.models import Gallery
from .iw14_events import event_identity, finalized_photo_sources, _enabled
from .iw14_models import ProductEvent, ProductEventKind as Kind, ENTRY_KINDS

MAX_COHORT = 5000
MAX_FACTS = 20000
ACTIVATION_WINDOW = timedelta(days=14)


def _bounded(qs, limit):
    result = list(qs[:limit+1])
    return result if len(result) <= limit else None


def activation_members(period):
    """Exact retained-source reconciliation of a mature, declared synthetic cohort."""
    coverage = getattr(settings, "IW14_SYNTHETIC_COVERAGE_START", None)
    if (not _enabled("IW14_EVENT_PROCESSING_ENABLED") or type(coverage) is not date
            or period.start.date() < coverage or period.start.time() != time.min
            or period.end.time() != time.min or period.end-period.start > timedelta(days=90)
            or period.end+ACTIVATION_WINDOW > timezone.now()):
        return None
    end = period.end+ACTIVATION_WINDOW
    cohort = _bounded(PhotographerProfile.objects.filter(created_at__gte=period.start,
        created_at__lt=period.end).order_by("pk").values_list("pk", "created_at"), MAX_COHORT)
    if cohort is None:
        return None
    entries = dict(cohort)
    entry_events = _bounded(ProductEvent.objects.filter(kind__in=ENTRY_KINDS,
        occurred_at__gte=period.start, occurred_at__lt=period.end).order_by("pk").values_list(
            "workspace_id", "kind", "source_digest", "occurred_at", "projected_at"), MAX_COHORT)
    if entry_events is None or len(entry_events) != len(entries):
        return None
    if ({w for w,*_ in entry_events} != set(entries) or
        any(entries[w] != when or digest != event_identity(kind,w)[1] or projected is None
            for w,kind,digest,when,projected in entry_events)):
        return None
    galleries = _bounded(Gallery.objects.filter(photographer_id__in=entries,
        created_at__gte=period.start, created_at__lt=end).order_by("pk").values_list(
            "pk","photographer_id","created_at"), MAX_FACTS)
    photos = _bounded(finalized_photo_sources().filter(photographer_id__in=entries,
        finalized_at__gte=period.start, finalized_at__lt=end).order_by("pk").values_list(
            "pk","photographer_id","finalized_at","gallery_id"), MAX_FACTS)
    if galleries is None or photos is None or len(galleries)+len(photos)>MAX_FACTS:
        return None
    expected = {(event_identity(Kind.GALLERY_CREATED,pk)[1],w,Kind.GALLERY_CREATED,when)
                for pk,w,when in galleries}
    expected |= {(event_identity(Kind.UPLOAD_FINALIZED,pk)[1],w,Kind.UPLOAD_FINALIZED,when)
                 for pk,w,when,_ in photos}
    facts = _bounded(ProductEvent.objects.filter(workspace_id__in=entries,
        occurred_at__gte=period.start, occurred_at__lt=end, kind__in=(Kind.GALLERY_CREATED,Kind.UPLOAD_FINALIZED))
        .order_by("pk").values_list("source_digest","workspace_id","kind","occurred_at","projected_at"), MAX_FACTS)
    if facts is None or any(row[-1] is None for row in facts) or {row[:4] for row in facts} != expected:
        return None
    gallery_times = {pk:(w,when) for pk,w,when in galleries}
    activated = {w for _,w,when,g in photos if g in gallery_times and gallery_times[g][0]==w
                 and entries[w]<=gallery_times[g][1]<=when<entries[w]+ACTIVATION_WINDOW}
    return entries, activated


def reconcile_activation(period):
    members = activation_members(period)
    return (len(members[0]), len(members[1])) if members is not None else None
