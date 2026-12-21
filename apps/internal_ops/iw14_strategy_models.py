"""Immutable proposal revisions for record-only IW14 strategy."""
import uuid
from django.conf import settings
from django.db import models


class GrowthPlan(models.Model):
    class Kind(models.TextChoices):
        CAMPAIGN = "campaign", "Marketing campaign"
        SPEND = "spend", "Marketing spend statement"
        EXPERIMENT = "experiment", "Experiment plan"
        TARGET = "target", "Metric target"
        INITIATIVE = "initiative", "Strategic initiative"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    series = models.UUIDField(default=uuid.uuid4, editable=False)
    revision = models.PositiveIntegerField(default=1)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    title = models.CharField(max_length=120)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["series", "revision"], name="iw14_strategy_revision_unique"),
            models.CheckConstraint(condition=models.Q(revision__gt=0, kind__in=["campaign", "spend", "experiment", "target", "initiative"]), name="iw14_strategy_valid"),
        ]
        indexes = [models.Index(fields=["kind", "-created_at"], name="iw14_strategy_kind_recent")]
