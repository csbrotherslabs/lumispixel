"""Restricted event facts and additive participation projection (IW14 A).

No actor identity, arbitrary payload, request data or raw source identifier.
Workspace references are pseudonymous, not anonymous. No automatic disposal.
"""
from django.db import models


class ProductEventKind(models.TextChoices):
    GALLERY_CREATED = "gallery.created", "Gallery created"
    LEAD_CREATED = "crm.lead_created", "CRM lead created"
    CLIENT_CREATED = "crm.client_created", "CRM client created"


class ProductEvent(models.Model):
    workspace = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=32, choices=ProductEventKind.choices)
    schema_version = models.PositiveSmallIntegerField(default=1)
    policy_version = models.PositiveSmallIntegerField(default=1)
    source_digest = models.CharField(max_length=64, unique=True, editable=False)
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)
    projected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=ProductEventKind.values), name="iw14_event_kind_valid"),
            models.CheckConstraint(condition=models.Q(schema_version=1, policy_version=1), name="iw14_event_version_valid"),
            models.CheckConstraint(condition=models.Q(occurred_at__lte=models.F("received_at")), name="iw14_event_time_order"),
            models.CheckConstraint(condition=models.Q(projected_at__isnull=True) | models.Q(projected_at__gte=models.F("received_at")), name="iw14_event_project_order"),
        ]
        indexes = [
            models.Index(fields=["id"], condition=models.Q(projected_at__isnull=True), name="iw14_event_pending_idx"),
            models.Index(fields=["occurred_at", "projected_at"], name="iw14_event_period_idx"),
            models.Index(fields=["workspace", "occurred_at"], name="iw14_event_workspace_idx"),
        ]


class ProductWorkspaceDay(models.Model):
    """One row per UTC day/workspace/kind. Not a second metric registry."""
    workspace = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE, related_name="+")
    day = models.DateField()
    kind = models.CharField(max_length=32, choices=ProductEventKind.choices)
    event_count = models.PositiveBigIntegerField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["workspace", "day", "kind"], name="iw14_workspace_day_kind_unique"),
            models.CheckConstraint(condition=models.Q(event_count__gt=0, kind__in=ProductEventKind.values), name="iw14_workspace_day_valid"),
        ]
        indexes = [models.Index(fields=["day", "workspace"], name="iw14_day_workspace_idx")]
