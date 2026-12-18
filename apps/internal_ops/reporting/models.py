"""Durable report admission, execution, bounded private artifacts and schedules."""
import uuid
from django.conf import settings
from django.db import models

class ReportSchedule(models.Model):
    class Cadence(models.TextChoices):
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    token = models.UUIDField()
    report_key = models.CharField(max_length=16)
    definition_version = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, blank=True)
    format = models.CharField(max_length=8)
    cadence = models.CharField(max_length=12, choices=Cadence.choices)
    next_due_at = models.DateTimeField()
    active = models.BooleanField(default=True)
    notify_owner = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "token"], name="iw15_schedule_token"),
            models.CheckConstraint(condition=models.Q(definition_version__gt=0,
                cadence__in=["daily","weekly","monthly","quarterly"], format__in=["pdf","xlsx","csv"]),
                name="iw15_schedule_valid"),
        ]
        indexes = [models.Index(fields=["active","next_due_at","id"], name="iw15_schedule_due")]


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
    schedule = models.ForeignKey(ReportSchedule, on_delete=models.PROTECT, null=True, blank=True, related_name="requests")
    notify_owner = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "token"], name="iw15_request_token"),
            models.CheckConstraint(condition=models.Q(period_end__gt=models.F("period_start"), definition_version__gt=0,
                format__in=["pdf", "xlsx", "csv"]), name="iw15_request_valid"),
            models.CheckConstraint(condition=models.Q(status="requested", cancelled_at__isnull=True) |
                models.Q(status="cancelled", cancelled_at__isnull=False), name="iw15_request_state"),
        ]
        indexes = [models.Index(fields=["owner", "-created_at", "id"], name="iw15_request_owner_recent"),
                   models.Index(fields=["status","created_at","id"], name="iw15_request_due")]

class ReportRun(models.Model):
    """Fenced attempt history; one running attempt per request."""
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
    error_code = models.CharField(max_length=32, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["request", "attempt"], name="iw15_run_attempt"),
            models.UniqueConstraint(fields=["request"], condition=models.Q(status="running"), name="iw15_run_active"),
            models.CheckConstraint(condition=models.Q(attempt__gt=0), name="iw15_run_attempt_positive"),
            models.CheckConstraint(condition=models.Q(status="running", finished_at__isnull=True) |
                models.Q(status__in=["succeeded", "failed"], finished_at__isnull=False, finished_at__gte=models.F("started_at")),
                name="iw15_run_state"),
        ]



class ReportArtifact(models.Model):
    """Private bounded aggregate document; no public storage key or URL."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.OneToOneField(ReportRequest, on_delete=models.PROTECT, related_name="artifact")
    run = models.OneToOneField(ReportRun, on_delete=models.PROTECT, related_name="artifact")
    payload = models.BinaryField(null=True, editable=False)
    byte_count = models.PositiveIntegerField()
    checksum = models.CharField(max_length=64)
    source_digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    purged_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(byte_count__gt=0, byte_count__lte=2097152),
                name="iw15_artifact_size"),
            models.CheckConstraint(condition=models.Q(payload__isnull=False, purged_at__isnull=True) |
                models.Q(payload__isnull=True, purged_at__isnull=False), name="iw15_artifact_state"),
            models.CheckConstraint(condition=models.Q(expires_at__gt=models.F("created_at")),
                name="iw15_artifact_expiry"),
        ]
        indexes = [models.Index(fields=["purged_at","expires_at","id"], name="iw15_artifact_expire")]
