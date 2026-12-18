"""Durable report admission and attempt identity; no dispatch or artifact writes."""
import uuid
from django.conf import settings
from django.db import models

class ReportRequest(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    token = models.UUIDField()
    report_key = models.CharField(max_length=16)
    definition_version = models.PositiveIntegerField()
    period_start = models.DateTimeField()
    period_end = models.DateTimeField()
    currency = models.CharField(max_length=3, blank=True)
    format = models.CharField(max_length=8)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.REQUESTED)
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "token"], name="iw15_request_token"),
            models.CheckConstraint(condition=models.Q(period_end__gt=models.F("period_start"), definition_version__gt=0,
                format__in=["pdf", "xlsx", "csv"]), name="iw15_request_valid"),
            models.CheckConstraint(condition=models.Q(status="requested", cancelled_at__isnull=True) |
                models.Q(status="cancelled", cancelled_at__isnull=False), name="iw15_request_state"),
        ]
        indexes = [models.Index(fields=["owner", "-created_at", "id"], name="iw15_request_owner_recent")]

class ReportRun(models.Model):
    """Reserved execution history; no attempt can be started through Batch A."""
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    id = models.BigAutoField(primary_key=True, serialize=False)
    request = models.ForeignKey(ReportRequest, on_delete=models.PROTECT, related_name="runs")
    attempt = models.PositiveSmallIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "attempt"], name="iw15_run_attempt"),
            models.UniqueConstraint(fields=["request"], condition=models.Q(status="running"), name="iw15_run_active"),
            models.CheckConstraint(condition=models.Q(attempt__gt=0), name="iw15_run_attempt_positive"),
            models.CheckConstraint(condition=models.Q(status="running", finished_at__isnull=True) |
                models.Q(status__in=["succeeded", "failed"], finished_at__isnull=False, finished_at__gte=models.F("started_at")),
                name="iw15_run_state"),
        ]
