"""Worker-only retained activity reconciliation and mature retention cohorts."""
from datetime import date, time, timedelta
from django.conf import settings
from django.utils import timezone
from apps.clients.models import Client, Lead
from apps.galleries.models import Gallery
from .iw14_cohorts import activation_members, _bounded, MAX_FACTS
from .iw14_events import _enabled, event_identity, finalized_photo_sources
from .iw14_models import ProductEvent, ProductEventKind as Kind

ACTIVITY = (Kind.GALLERY_CREATED, Kind.UPLOAD_FINALIZED, Kind.LEAD_CREATED, Kind.CLIENT_CREATED)
RETENTION_WINDOW = timedelta(days=60)


def covered(start, end):
    coverage = getattr(settings, "IW14_SYNTHETIC_COVERAGE_START", None)
    return (_enabled("IW14_EVENT_PROCESSING_ENABLED") and type(coverage) is date
            and start.date() >= coverage and start.time() == end.time() == time.min
            and start < end <= timezone.now())


def reconciled_activity(start, end, workspace_ids=None):
    """Exact source identities/timestamps in the retained synthetic window.

    No absence claim outside the synthetic coverage declaration. A deleted,
    reassigned, unprojected or uninstrumented fact invalidates the window.
    """
    if not covered(start, end) or end-start > timedelta(days=150):
        return None
    if workspace_ids is not None and len(workspace_ids) > 5000:
        return None
    expected = set()
    for kind, qs, field in (
        (Kind.GALLERY_CREATED, Gallery.objects.all(), "created_at"),
        (Kind.LEAD_CREATED, Lead.objects.all(), "created_at"),
        (Kind.CLIENT_CREATED, Client.objects.all(), "created_at"),
        (Kind.UPLOAD_FINALIZED, finalized_photo_sources(), "finalized_at"),
    ):
        qs = qs.filter(**{field+"__gte": start, field+"__lt": end})
        if workspace_ids is not None:
            qs = qs.filter(photographer_id__in=workspace_ids)
        rows = _bounded(qs.order_by("pk").values_list("pk", "photographer_id", field), MAX_FACTS-len(expected))
        if rows is None:
            return None
        expected.update((event_identity(kind, pk)[1], w, kind, when) for pk, w, when in rows)
    facts = ProductEvent.objects.filter(kind__in=ACTIVITY, occurred_at__gte=start, occurred_at__lt=end)
    if workspace_ids is not None:
        facts = facts.filter(workspace_id__in=workspace_ids)
    rows = _bounded(facts.order_by("pk").values_list(
        "source_digest", "workspace_id", "kind", "occurred_at", "projected_at"), MAX_FACTS)
    if rows is None or any(r[-1] is None for r in rows) or {r[:4] for r in rows} != expected:
        return None
    return tuple((w, when) for _, w, _, when in expected)


def reconcile_retention(period):
    """Activated owner cohort; one retained workspace, not one event."""
    end = period.end + RETENTION_WINDOW
    if not covered(period.start, end):
        return None
    members = activation_members(period)
    if members is None:
        return None
    entries, activated = members
    activity = reconciled_activity(period.start, end, activated)
    if activity is None:
        return None
    retained = {w for w, when in activity
                if entries[w]+timedelta(days=30) <= when < entries[w]+RETENTION_WINDOW}
    return len(activated), len(retained)


def reconcile_inactivity(close):
    """Previously observed active in days -60..-31, no activity -30..-1.

    This is a review signal for retained synthetic workspaces, not churn or
    a prediction. Newly created or never-active workspaces are not classified.
    """
    activity = reconciled_activity(close-timedelta(days=60), close)
    if activity is None:
        return None
    boundary = close-timedelta(days=30)
    earlier = {w for w, when in activity if when < boundary}
    recent = {w for w, when in activity if when >= boundary}
    return earlier-recent
