from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Q
from django.utils import timezone


class AIJobQuerySet(models.QuerySet):
    def for_photographer(self, photographer):
        return self.filter(photographer=photographer)

    def active(self):
        return self.filter(status__in=[AIJob.Status.QUEUED, AIJob.Status.RUNNING])


class AIJob(models.Model):
    """A durable, worker-agnostic request to process one gallery."""

    class TaskType(models.TextChoices):
        FACE_DETECTION = "face_detection", "Face Detection"
        FACE_CLUSTERING = "face_clustering", "Face Clustering"
        DUPLICATE_DETECTION = "duplicate_detection", "Duplicate Detection"
        BLUR_DETECTION = "blur_detection", "Blur Detection"
        CLOSED_EYES_DETECTION = "closed_eyes_detection", "Closed Eyes Detection"
        IMAGE_QUALITY_SCORING = "image_quality_scoring", "Image Quality Scoring"
        SCENE_RECOGNITION = "scene_recognition", "Scene Recognition"
        OBJECT_DETECTION = "object_detection", "Object Detection"
        COLOR_DETECTION = "color_detection", "Color Detection"
        KEYWORD_GENERATION = "keyword_generation", "Keyword Generation"
        SEARCH_INDEXING = "search_indexing", "Search Indexing"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="ai_jobs")
    gallery = models.ForeignKey("galleries.Gallery", on_delete=models.CASCADE, related_name="ai_jobs")
    task_type = models.CharField(max_length=40, choices=TaskType.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    celery_task_id = models.CharField(max_length=255, blank=True, db_index=True, help_text="Reserved for a future background-worker task id.")
    priority = models.PositiveSmallIntegerField(default=5)
    queued_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    estimated_seconds = models.PositiveIntegerField(blank=True, null=True)
    error_summary = models.CharField(max_length=300, blank=True)
    error_details = models.TextField(blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    worker_metadata = models.JSONField(default=dict, blank=True)
    usage_reservation = models.ForeignKey(
        "billing.AIUsageTransaction",
        on_delete=models.PROTECT,
        related_name="ai_jobs",
        blank=True,
        null=True,
        help_text="Current-attempt AI usage reservation. Historical ledger rows remain append-only.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    objects = AIJobQuerySet.as_manager()

    class Meta:
        ordering = ["-queued_at"]
        indexes = [models.Index(fields=["-queued_at","-id"], name="iw3_ai_job_recent_idx"), 
            models.Index(fields=["photographer", "status", "-queued_at"], name="ai_job_owner_status"),
            models.Index(fields=["gallery", "task_type", "status"], name="ai_job_gallery_task"),
        ]

    def clean(self):
        if self.gallery_id and self.photographer_id and self.gallery.photographer_id != self.photographer_id:
            raise ValidationError({"gallery": "Gallery must belong to this photographer."})

    @staticmethod
    def _extend_update_fields(kwargs, *fields):
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | set(fields)

    def save(self, *args, **kwargs):
        """Keep processing status and AI-credit accounting in one DB transaction.

        Jobs are free while queued. Entering RUNNING reserves one AI action per
        gallery image. COMPLETED settles the reservation; FAILED/CANCELLED
        releases it. Each retry gets a new attempt-scoped idempotency key.
        """
        if self._state.adding or not self.pk:
            return super().save(*args, **kwargs)

        from apps.billing.ai_usage import release_ai_usage, reserve_ai_usage, settle_ai_usage

        terminal_statuses = {self.Status.COMPLETED, self.Status.FAILED, self.Status.CANCELLED}
        with transaction.atomic():
            previous = AIJob.objects.select_for_update().get(pk=self.pk)
            status_written = kwargs.get("update_fields") is None or "status" in kwargs["update_fields"]
            entering_running = status_written and self.status == self.Status.RUNNING and previous.status != self.Status.RUNNING
            entering_terminal = status_written and self.status in terminal_statuses and previous.status not in terminal_statuses

            if status_written and previous.status == self.Status.RUNNING and self.status == self.Status.QUEUED:
                if previous.usage_reservation_id:
                    release_ai_usage(previous.usage_reservation_id,
                        idempotency_key=f"ai-job:{self.pk}:attempt:{previous.attempts}:release",
                        metadata={"job_id": self.pk, "status": "requeued"})
                self.usage_reservation = None
                self._extend_update_fields(kwargs, "usage_reservation")
            elif status_written and previous.status in terminal_statuses and self.status == self.Status.QUEUED:
                # A queued retry must not retain the prior resolved reservation.
                self.usage_reservation = None
                self._extend_update_fields(kwargs, "usage_reservation")

            if entering_running:
                self.attempts = previous.attempts + 1
                self.started_at = timezone.now()
                self.completed_at = None
                image_units = self.gallery.image_count
                if image_units > 0:
                    reservation = reserve_ai_usage(
                        self.photographer,
                        self.task_type,
                        units=image_units,
                        idempotency_key=f"ai-job:{self.pk}:attempt:{self.attempts}:reserve",
                        source_reference=f"ai-job:{self.pk}",
                        metadata={"job_id": self.pk, "gallery_id": self.gallery_id, "attempt": self.attempts},
                    )
                    self.usage_reservation = reservation
                else:
                    self.usage_reservation = None
                self._extend_update_fields(kwargs, "attempts", "started_at", "completed_at", "usage_reservation")

            if entering_terminal:
                reservation = previous.usage_reservation
                if reservation is not None:
                    if self.status == self.Status.COMPLETED:
                        progress = AIProcessingStatus.objects.filter(job_id=self.pk).first()
                        actual_units = reservation.total_units
                        if progress is not None and progress.completed_images > 0:
                            actual_units = min(progress.completed_images, reservation.total_units)
                        settle_ai_usage(
                            reservation,
                            actual_units=actual_units,
                            idempotency_key=f"ai-job:{self.pk}:attempt:{previous.attempts}:settle",
                            metadata={"job_id": self.pk, "status": self.status},
                        )
                    else:
                        release_ai_usage(
                            reservation,
                            idempotency_key=f"ai-job:{self.pk}:attempt:{previous.attempts}:release",
                            metadata={"job_id": self.pk, "status": self.status},
                        )
                self.completed_at = self.completed_at or timezone.now()
                self._extend_update_fields(kwargs, "completed_at")

            result = super().save(*args, **kwargs)
            from .telemetry import begin_attempt, finish_attempt
            if entering_running:
                begin_attempt("gallery", self.pk, self.attempts)
            elif entering_terminal:
                finish_attempt("gallery", self.pk, previous.attempts, self.status)
            elif status_written and previous.status == self.Status.RUNNING and self.status == self.Status.QUEUED:
                finish_attempt("gallery", self.pk, previous.attempts, "interrupted")
            return result

    def __str__(self):
        return f"{self.gallery} — {self.get_task_type_display()}"


class AIProcessingStatus(models.Model):
    """Mutable progress snapshot kept separate from the immutable job request."""

    job = models.OneToOneField(AIJob, on_delete=models.CASCADE, related_name="progress")
    total_images = models.PositiveIntegerField(default=0)
    completed_images = models.PositiveIntegerField(default=0)
    failed_images = models.PositiveIntegerField(default=0)
    current_stage = models.CharField(max_length=120, blank=True)
    heartbeat_at = models.DateTimeField(blank=True, null=True, help_text="Future workers can use this to report liveness.")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "AI processing statuses"
        constraints = [
            models.CheckConstraint(condition=Q(completed_images__lte=F("total_images")), name="ai_completed_lte_total"),
            models.CheckConstraint(condition=Q(failed_images__lte=F("total_images")), name="ai_failed_lte_total"),
        ]

    @property
    def percent_complete(self):
        return min(round(self.completed_images / self.total_images * 100), 100) if self.total_images else 0

    def __str__(self):
        return f"{self.job} ({self.percent_complete}%)"

class ProcessingAttempt(models.Model):
    """Observed attempt only; no payload, biometric data, worker name or cost."""
    class Outcome(models.TextChoices):
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        RETRY = "retry", "Retry scheduled"
        CANCELLED = "cancelled", "Cancelled"
        INTERRUPTED = "interrupted", "Interrupted / superseded"

    gallery_job = models.ForeignKey(AIJob, null=True, blank=True, on_delete=models.CASCADE, related_name="observed_attempts")
    face_job = models.ForeignKey("visual_search.FaceIndexJob", null=True, blank=True, on_delete=models.CASCADE, related_name="observed_attempts")
    semantic_job = models.ForeignKey("visual_search.SemanticIndexJob", null=True, blank=True, on_delete=models.CASCADE, related_name="observed_attempts")
    sequence = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    observed_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=16, choices=Outcome.choices, default=Outcome.ACTIVE)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=(
                Q(gallery_job__isnull=False, face_job__isnull=True, semantic_job__isnull=True)
                | Q(gallery_job__isnull=True, face_job__isnull=False, semantic_job__isnull=True)
                | Q(gallery_job__isnull=True, face_job__isnull=True, semantic_job__isnull=False)
            ), name="iw10_attempt_one_source"),
            models.CheckConstraint(condition=Q(sequence__gte=1), name="iw10_attempt_positive_seq"),
            models.CheckConstraint(condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")), name="iw10_attempt_time_order"),
            models.CheckConstraint(condition=(
                Q(outcome__in=["active", "interrupted"], ended_at__isnull=True)
                | Q(outcome__in=["completed", "failed", "retry", "cancelled"], ended_at__isnull=False)
            ), name="iw10_attempt_outcome_time"),
            models.UniqueConstraint(fields=["gallery_job", "sequence"], name="iw10_gallery_attempt_seq"),
            models.UniqueConstraint(fields=["face_job", "sequence"], name="iw10_face_attempt_seq"),
            models.UniqueConstraint(fields=["semantic_job", "sequence"], name="iw10_semantic_attempt_seq"),
        ]
        indexes = [models.Index(fields=["-started_at", "-id"], name="iw10_attempt_recent")]


class WorkerObservation(models.Model):
    """Latest aggregate sample, never worker identities or transport details."""
    observed_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=[("observed", "Observed"), ("unavailable", "Unavailable")])
    responding_workers = models.PositiveIntegerField(null=True, blank=True)
    default_queue_workers = models.PositiveIntegerField(null=True, blank=True)
    visual_queue_workers = models.PositiveIntegerField(null=True, blank=True)
    dedicated_queues = models.BooleanField(default=False)
