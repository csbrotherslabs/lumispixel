from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from .models import AutomationJob


def snapshot():
    counts = AutomationJob.objects.aggregate(**{
        status: Count("pk", filter=Q(status=status)) for status in AutomationJob.Status.values
    }, overdue=Count("pk", filter=Q(status__in=[AutomationJob.Status.PENDING, AutomationJob.Status.RETRY],
        available_at__lt=timezone.now() - timedelta(minutes=15))))
    counts["total"] = sum(counts[status] for status in AutomationJob.Status.values)
    return counts
