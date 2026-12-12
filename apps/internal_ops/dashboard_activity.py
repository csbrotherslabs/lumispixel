"""Bounded dashboard audit preview; full audit surface remains unchanged."""
from datetime import datetime, time, timedelta
from django.utils import timezone
from .audit_permissions import visible_audit_events, summary_rows, project_events
from .models import InternalAuditEvent

ACTIVITY_LIMIT = 1000


def activity_preview(user, *, day=None):
    day = day or timezone.localdate()
    start = timezone.make_aware(datetime.combine(day, time.min))
    end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min))
    activity = visible_audit_events(user, InternalAuditEvent.objects.all())
    # Bound the count without weakening visibility or using an approximate
    # global table statistic. PostgreSQL can stop after the first 1001 matches.
    daily = activity.filter(created_at__gte=start, created_at__lt=end).order_by("-created_at", "-pk")
    count = daily.values("pk")[:ACTIVITY_LIMIT + 1].count()
    recent = project_events(summary_rows(activity).order_by("-created_at", "-pk")[:8], include_metadata=False)
    return {"activity_today": min(count, ACTIVITY_LIMIT),
            "activity_today_capped": count > ACTIVITY_LIMIT,
            "recent_activity": recent}
