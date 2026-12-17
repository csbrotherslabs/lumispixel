"""IW13 foundation: typed case identities and references, not raw evidence.

No domain execution, signal capture, retention, or case lifecycle is enabled by
these models. All application writes belong to iw13_services.
"""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class CaseIdentity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assigned_to = models.ForeignKey("internal_ops.EmployeeProfile", on_delete=models.SET_NULL,
                                    null=True, blank=True, related_name="+")
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                  null=True, related_name="+")
    revision = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        indexes = [models.Index(fields=["assigned_to", "-created_at", "-id"],
                                name="i13_%(class)s_a")]


class SecurityIncident(CaseIdentity):
    class Kind(models.TextChoices):
        ACCOUNT = "account", "Account security"
        ACCESS = "access", "Unauthorized access"
        MEDIA = "media", "Media security"
        OTHER = "other", "Other security concern"

    kind = models.CharField(max_length=20, choices=Kind.choices)

    class Meta(CaseIdentity.Meta):
        constraints = [models.CheckConstraint(condition=Q(kind__in=("account", "access", "media", "other")),
                                              name="iw13_sec_kind")]


class TrustSafetyCase(CaseIdentity):
    class Kind(models.TextChoices):
        ABUSE = "abuse", "Abuse report"
        COPYRIGHT = "copyright", "Copyright concern"
        IMPERSONATION = "impersonation", "Impersonation concern"
        OTHER = "other", "Other safety concern"

    kind = models.CharField(max_length=20, choices=Kind.choices)

    class Meta(CaseIdentity.Meta):
        constraints = [models.CheckConstraint(condition=Q(kind__in=("abuse", "copyright", "impersonation", "other")),
                                              name="iw13_safety_kind")]


class PrivacyRequest(CaseIdentity):
    class Kind(models.TextChoices):
        ACCESS = "access", "Access"
        CORRECTION = "correction", "Correction"
        ERASURE = "erasure", "Erasure"
        RESTRICTION = "restriction", "Restriction"
        PORTABILITY = "portability", "Portability"
        OTHER = "other", "Other privacy request"

    kind = models.CharField(max_length=20, choices=Kind.choices)

    class Meta(CaseIdentity.Meta):
        constraints = [models.CheckConstraint(condition=Q(kind__in=(
            "access", "correction", "erasure", "restriction", "portability", "other")), name="iw13_priv_kind")]


class ComplianceObligation(CaseIdentity):
    class Kind(models.TextChoices):
        RETENTION = "retention", "Retention review"
        POLICY = "policy", "Policy review"
        REMEDIATION = "remediation", "Remediation review"

    kind = models.CharField(max_length=20, choices=Kind.choices)

    class Meta(CaseIdentity.Meta):
        constraints = [models.CheckConstraint(condition=Q(kind__in=("retention", "policy", "remediation")),
                                              name="iw13_comp_kind")]


CASE_FIELDS = ("security_incident", "safety_case", "privacy_request", "compliance_obligation")


def exactly_one_case():
    condition = Q(pk__in=[])
    for field in CASE_FIELDS:
        condition |= Q(**{f"{name}__isnull": name != field for name in CASE_FIELDS})
    return condition


class CaseBound(models.Model):
    security_incident = models.ForeignKey(SecurityIncident, on_delete=models.PROTECT, null=True, blank=True,
                                          related_name="+")
    safety_case = models.ForeignKey(TrustSafetyCase, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    privacy_request = models.ForeignKey(PrivacyRequest, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    compliance_obligation = models.ForeignKey(ComplianceObligation, on_delete=models.PROTECT, null=True, blank=True,
                                               related_name="+")

    class Meta:
        abstract = True


class EvidenceReference(CaseBound):
    """Reference to existing audit evidence; never copies source payload or file."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source_event = models.ForeignKey("internal_ops.InternalAuditEvent", on_delete=models.SET_NULL,
                                     null=True, related_name="+")
    linked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=exactly_one_case(), name="iw13_evidence_one_case"),
            *[models.UniqueConstraint(fields=[field, "source_event"], name=f"iw13_ev_{i}_unique",
                                      condition=Q(**{f"{field}__isnull": False, "source_event__isnull": False}))
              for i, field in enumerate(CASE_FIELDS)],
        ]


class RemediationAction(CaseBound):
    """Review-only proposal. The existing ApprovalRequest owns the decision."""
    class Kind(models.TextChoices):
        ACCOUNT_REVIEW = "account_review", "Account containment review"
        MEDIA_REVIEW = "media_review", "Gallery access review"
        SAFETY_REVIEW = "safety_review", "Safety enforcement review"
        PRIVACY_REVIEW = "privacy_review", "Privacy fulfillment review"
        POLICY_REVIEW = "policy_review", "Policy exception review"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    case_revision = models.PositiveBigIntegerField()
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                     null=True, related_name="+")
    approval = models.OneToOneField("internal_ops.ApprovalRequest", on_delete=models.PROTECT,
                                    null=True, related_name="iw13_remediation")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=exactly_one_case(), name="iw13_remedy_one_case"),
            models.CheckConstraint(condition=(
                Q(security_incident__isnull=False, kind__in=("account_review", "media_review"))
                | Q(safety_case__isnull=False, kind="safety_review")
                | Q(privacy_request__isnull=False, kind="privacy_review")
                | Q(compliance_obligation__isnull=False, kind="policy_review")),
                name="iw13_remedy_kind_domain"),
            *[models.UniqueConstraint(fields=[field, "kind", "case_revision"], name=f"iw13_ra_{i}_unique",
                                      condition=Q(**{f"{field}__isnull": False}))
              for i, field in enumerate(CASE_FIELDS)],
        ]
