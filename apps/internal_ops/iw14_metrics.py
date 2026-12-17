"""IW14 readings integrate with IW5; business metrics await verified producers."""
from datetime import time, timedelta

from django.db.models import Sum
from django.utils import timezone

from .iw14_events import LEASE, _enabled
from .iw14_models import ProductEvent, ProductWorkspaceDay
from .models import MetricAggregationLease

from .iw14_contracts import GROWTH_KEYS


def growth_readings(period):
    """Called only by trusted snapshot capture; absence is not evidence of zero."""
    from .intelligence_contracts import Reading
    readings = {key: Reading(key, None, status="unavailable") for key in GROWTH_KEYS}
    if not _enabled("IW14_EVENT_PROCESSING_ENABLED"):
        return tuple(readings.values())
    if (period.start.time() != time.min or period.end.time() != time.min
            or period.end > timezone.now() or period.end-period.start > timedelta(days=90)):
        return tuple(readings.values())
    lease = MetricAggregationLease.objects.filter(pk=LEASE).values(
        "last_success_at", "last_error_code").first()
    if (not lease or not lease["last_success_at"] or lease["last_error_code"]
            or timezone.now()-lease["last_success_at"] > timedelta(hours=1)):
        return tuple(readings.values())
    facts = ProductEvent.objects.filter(occurred_at__gte=period.start, occurred_at__lt=period.end)
    if facts.filter(projected_at__isnull=True).exists():
        return tuple(readings.values())
    rows = ProductWorkspaceDay.objects.filter(day__gte=period.start.date(), day__lt=period.end.date())
    total = rows.aggregate(total=Sum("event_count"))["total"]
    # These are observations, not a coverage certificate. A future producer
    # reconciliation contract is needed to distinguish genuine zero from absence.
    if total and total == facts.filter(projected_at__isnull=False).count():
        activity_days = rows.order_by().values("workspace_id", "day").distinct().count()
        if 0 < activity_days <= total:
            readings["growth.observed_events"] = Reading("growth.observed_events", total)
            readings["growth.observed_workspace_days"] = Reading("growth.observed_workspace_days", activity_days)
    return tuple(readings.values())
