from django.conf import settings
from django.db import models
from django.utils import timezone


class AutomationJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RETRY = "retry", "Retry"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.PROTECT)
    kind = models.CharField(max_length=100)
    event_key = models.CharField(max_length=255)
    target_id = models.PositiveBigIntegerField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    available_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    manual_recoveries = models.PositiveSmallIntegerField(default=0)
    finished_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["photographer", "kind", "event_key"], name="platform_job_event_unique")]
        indexes = [models.Index(fields=["status", "available_at"], name="platform_job_due_idx"),
                   models.Index(fields=["status", "claimed_at", "id"], name="iw12_job_claim_idx")]


class AutomationAttempt(models.Model):
    job = models.ForeignKey(AutomationJob, on_delete=models.PROTECT, related_name="history")
    number = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=16)
    error_code = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "number"], name="platform_job_attempt_unique")]
        indexes = [models.Index(fields=["started_at"], name="iw12_job_attempt_start_idx"),
                   models.Index(fields=["finished_at"], name="iw12_job_attempt_end_idx")]


class OperationalException(models.Model):
    """Rebuildable finding with durable operator lifecycle; never a business-state authority."""
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        RESOLVED = "resolved", "Resolved"

    source = models.CharField(max_length=64)
    # Source models use both integer and UUID primary keys.
    source_id = models.CharField(max_length=64)
    code = models.CharField(max_length=64)
    evidence = models.CharField(max_length=64, default="observed")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="automation_exceptions")
    first_seen_at = models.DateTimeField(default=timezone.now)
    last_checked_at = models.DateTimeField(default=timezone.now)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "source_id"], name="iw12_exception_source_unique")]
        indexes = [models.Index(fields=["status", "last_checked_at", "id"], name="iw12_exception_refresh_idx"),
                   models.Index(fields=["-first_seen_at", "-id"], name="iw12_exception_recent_idx")]


class ExceptionScanCursor(models.Model):
    source = models.CharField(max_length=64, primary_key=True)
    # Store the native key losslessly; decode through the source model for scans.
    last_pk = models.CharField(max_length=64, blank=True, default="")
    last_completed_at = models.DateTimeField(null=True, blank=True)


class OperationalReconciliationState(models.Model):
    """Latest durable outcome of a scheduled reconciliation, not delivery proof."""
    key = models.CharField(primary_key=True, max_length=32, serialize=False)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField()
    outcome = models.CharField(max_length=12, choices=(("completed", "Completed"), ("degraded", "Degraded"), ("failed", "Failed")))
