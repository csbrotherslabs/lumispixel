"""Read-only marketplace provenance; no anonymous tracking or inferred demand."""
from django.db.models import Q
from apps.marketplace.models import PlatformBooking
from .iw14_cohorts import _bounded, MAX_FACTS
from .iw14_events import _enabled


def marketplace_observations(period):
    """Count retained client-origin bookings and acknowledgements at event time.

    Acknowledgement does not imply confirmation, payment or search conversion.
    Reject the affected slice if provenance is internally inconsistent.
    """
    if not _enabled("IW14_EVENT_PROCESSING_ENABLED"):
        return None
    rows = _bounded(PlatformBooking.objects.filter(origin="client").filter(
        Q(created_at__gte=period.start, created_at__lt=period.end) |
        Q(acknowledged_at__gte=period.start, acknowledged_at__lt=period.end)
    ).order_by("pk").values_list("photographer_id", "session__photographer_id",
        "session__client__photographer_id", "session__event_kind", "created_at", "acknowledged_at"), MAX_FACTS)
    if rows is None:
        return None
    if any(w != session_owner or w != client_owner or event_kind != "booking"
           or (ack is not None and ack < created)
           for w, session_owner, client_owner, event_kind, created, ack in rows):
        return None
    created = [(w, when) for w, _, _, _, when, _ in rows if period.start <= when < period.end]
    acknowledged = [(w, ack) for w, _, _, _, _, ack in rows if ack is not None and period.start <= ack < period.end]
    return {"observed_marketplace_bookings": len(created),
            "observed_marketplace_acknowledgements": len(acknowledged),
            "observed_marketplace_booking_workspaces": len({w for w, _ in created})}
