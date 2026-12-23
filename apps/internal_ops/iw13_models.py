"""IW13 foundation: typed case identities and references, not raw evidence.

No automatic enforcement or retention is enabled. Case writes belong to
IW13 services; observations are minimized, deduplicated intake evidence.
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

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        INVESTIGATING = "investigating", "Investigating"
        ESCALATED = "escalated", "Escalated"
        REVIEWED = "reviewed", "Remediation review approved"
        RESOLVED = "resolved", "Investigation resolved"
        CLOSED = "closed", "Post-incident review complete"

    class Severity(models.TextChoices):
        UNASSESSED = "unassessed", "Not assessed"
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class Disposition(models.TextChoices):
        NOT_SUBSTANTIATED = "not_substantiated", "Not substantiated"
        REFERRED = "referred", "Referred for authorized follow-up"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    severity = models.CharField(max_length=12, choices=Severity.choices, default=Severity.UNASSESSED)
    disposition = models.CharField(max_length=24, choices=Disposition.choices, blank=True, default="")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    reviewed_remediation = models.ForeignKey("RemediationAction", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta(CaseIdentity.Meta):
        indexes = [*CaseIdentity.Meta.indexes, models.Index(fields=["status", "severity", "-created_at"], name="iw13_sec_state_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=("account", "access", "media", "other")), name="iw13_sec_kind"),
            models.CheckConstraint(condition=Q(status__in=("open", "investigating", "escalated", "reviewed", "resolved", "closed")), name="iw13_sec_status"),
            models.CheckConstraint(condition=Q(severity__in=("unassessed", "low", "medium", "high", "critical")), name="iw13_sec_severity"),
            models.CheckConstraint(condition=(
                Q(status__in=("resolved", "closed"), disposition__in=("not_substantiated", "referred"), resolved_at__isnull=False)
                | Q(status__in=("open", "investigating", "escalated", "reviewed"), disposition="", resolved_at__isnull=True)
            ), name="iw13_sec_resolution"),
            models.CheckConstraint(condition=(Q(status="closed", closed_at__isnull=False) | (~Q(status="closed") & Q(closed_at__isnull=True))), name="iw13_sec_closed"),
        ]


class TrustSafetyCase(CaseIdentity):
    class Kind(models.TextChoices):
        ABUSE = "abuse", "Platform abuse"
        COPYRIGHT = "copyright", "Copyright concern"
        IMPERSONATION = "impersonation", "Impersonation concern"
        SPAM = "spam", "Spam"
        FRAUD = "fraud", "Suspected fraud"
        UNAUTHORIZED_SHARE = "unauthorized_share", "Unauthorized image sharing"
        CONTENT = "content", "Inappropriate content"
        MARKETPLACE = "marketplace", "Marketplace abuse"
        CUSTOMER_SAFETY = "customer_safety", "Customer safety"
        OTHER = "other", "Other safety concern"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        INVESTIGATING = "investigating", "Investigating"
        ESCALATED = "escalated", "Escalated"
        REVIEWED = "reviewed", "Policy review approved"
        RESOLVED = "resolved", "Investigation resolved"
        CLOSED = "closed", "Independent closure complete"

    Severity = SecurityIncident.Severity
    Disposition = SecurityIncident.Disposition

    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    severity = models.CharField(max_length=12, choices=Severity.choices, default=Severity.UNASSESSED)
    disposition = models.CharField(max_length=24, choices=Disposition.choices, blank=True, default="")
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    reviewed_remediation = models.ForeignKey("RemediationAction", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta(CaseIdentity.Meta):
        indexes = [*CaseIdentity.Meta.indexes, models.Index(fields=["status", "severity", "-created_at"], name="iw13_safe_state_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=("abuse", "copyright", "impersonation", "spam", "fraud", "unauthorized_share", "content", "marketplace", "customer_safety", "other")), name="iw13_safety_kind"),
            models.CheckConstraint(condition=Q(status__in=("open", "investigating", "escalated", "reviewed", "resolved", "closed")), name="iw13_safe_status"),
            models.CheckConstraint(condition=Q(severity__in=("unassessed", "low", "medium", "high", "critical")), name="iw13_safe_severity"),
            models.CheckConstraint(condition=(
                Q(status__in=("resolved", "closed"), disposition__in=("not_substantiated", "referred"), resolved_at__isnull=False)
                | Q(status__in=("open", "investigating", "escalated", "reviewed"), disposition="", resolved_at__isnull=True)
            ), name="iw13_safe_resolution"),
            models.CheckConstraint(condition=(Q(status="closed", closed_at__isnull=False) | (~Q(status="closed") & Q(closed_at__isnull=True))), name="iw13_safe_closed"),
            models.CheckConstraint(condition=(~Q(status="reviewed") & ~Q(disposition="referred")) | Q(reviewed_remediation__isnull=False), name="iw13_safe_review_required"),
        ]


class SafetyReferral(models.Model):
    """One minimized support handoff per source; never copies ticket content."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.OneToOneField("internal_ops.SupportTicket", on_delete=models.SET_NULL, null=True, related_name="+")
    case = models.OneToOneField(TrustSafetyCase, on_delete=models.PROTECT, null=True, blank=True, related_name="support_referral")
    kind = models.CharField(max_length=20, choices=TrustSafetyCase.Kind.choices)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["case", "-created_at", "-id"], name="iw13_safe_referral_queue")]
        constraints = [models.CheckConstraint(condition=Q(kind__in=TrustSafetyCase.Kind.values), name="iw13_safe_referral_kind")]


class GovernanceStatus(models.TextChoices):
    OPEN = "open", "Intake"
    REVIEW = "review", "In review"
    RESOLVED = "resolved", "Disposition recorded"
    CLOSED = "closed", "Independently closed"


class PrivacyRequest(CaseIdentity):
    class Kind(models.TextChoices):
        ACCESS = "access", "Access"
        CORRECTION = "correction", "Correction"
        ERASURE = "erasure", "Erasure"
        ACCOUNT_ERASURE = "account_erasure", "Account erasure"
        RESTRICTION = "restriction", "Restriction"
        PORTABILITY = "portability", "Portability"
        OTHER = "other", "Other privacy request"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=GovernanceStatus.choices, default=GovernanceStatus.OPEN)
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    source_ticket = models.OneToOneField("internal_ops.SupportTicket", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    biometric_request = models.OneToOneField("visual_search.ClientBiometricDeletionRequest", on_delete=models.SET_NULL,
                                            null=True, blank=True, related_name="+")
    identity_verified_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    disposition = models.CharField(max_length=24, blank=True, default="")
    reviewed_remediation = models.ForeignKey("RemediationAction", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(CaseIdentity.Meta):
        indexes = [*CaseIdentity.Meta.indexes, models.Index(fields=["status", "due_at"], name="iw13_priv_due_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=("access", "correction", "erasure", "account_erasure", "restriction", "portability", "other")), name="iw13_priv_kind"),
            models.CheckConstraint(condition=Q(status__in=GovernanceStatus.values), name="iw13_priv_status"),
            models.CheckConstraint(condition=Q(source_ticket__isnull=True) | Q(biometric_request__isnull=True), name="iw13_priv_single_source"),
            models.CheckConstraint(condition=Q(biometric_request__isnull=True) | Q(kind="erasure"), name="iw13_priv_bio_kind"),
            models.CheckConstraint(condition=Q(status__in=("open", "review"), disposition="", reviewed_remediation__isnull=True, closed_at__isnull=True)
                | Q(status="resolved", disposition__in=("referred", "verified_scope"), reviewed_remediation__isnull=False, closed_at__isnull=True)
                | Q(status="closed", disposition__in=("referred", "verified_scope"), reviewed_remediation__isnull=False, closed_at__isnull=False), name="iw13_priv_state"),
        ]


class ComplianceObligation(CaseIdentity):
    class Kind(models.TextChoices):
        RETENTION = "retention", "Retention review"
        POLICY = "policy", "Policy review"
        REMEDIATION = "remediation", "Remediation review"

    class DataClass(models.TextChoices):
        ACCOUNT = "account", "Account records"
        GALLERY = "gallery", "Gallery content"
        BIOMETRIC = "biometric", "Biometric records"
        AUDIT = "audit", "Audit records"
        AUTOMATION = "automation", "Automation history"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=GovernanceStatus.choices, default=GovernanceStatus.OPEN)
    due_at = models.DateTimeField(null=True, blank=True)
    data_class = models.CharField(max_length=16, choices=DataClass.choices, blank=True, default="")
    retention_days = models.PositiveIntegerField(null=True, blank=True)
    policy_version = models.PositiveIntegerField(null=True, blank=True)
    hold_active = models.BooleanField(default=False)
    reviewed_remediation = models.ForeignKey("RemediationAction", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(CaseIdentity.Meta):
        indexes = [*CaseIdentity.Meta.indexes, models.Index(fields=["status", "due_at"], name="iw13_comp_due_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=("retention", "policy", "remediation")), name="iw13_comp_kind"),
            models.CheckConstraint(condition=Q(status__in=GovernanceStatus.values), name="iw13_comp_status"),
            models.CheckConstraint(condition=Q(data_class="", retention_days__isnull=True, policy_version__isnull=True)
                | Q(kind="retention", data_class__in=("account", "gallery", "biometric", "audit", "automation"), retention_days__gte=1, retention_days__isnull=False, policy_version__gte=1, policy_version__isnull=False), name="iw13_comp_retention"),
            models.UniqueConstraint(fields=["data_class", "policy_version"], condition=Q(policy_version__isnull=False), name="iw13_comp_version"),
            models.CheckConstraint(condition=Q(status__in=("open", "review"), reviewed_remediation__isnull=True, closed_at__isnull=True)
                | Q(status="resolved", reviewed_remediation__isnull=False, closed_at__isnull=True)
                | Q(status="closed", reviewed_remediation__isnull=False, closed_at__isnull=False), name="iw13_comp_state"),
        ]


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


class SecurityObservation(models.Model):
    """An observed minute, NOT an attempt count or verified compromise.

    All categories are server-owned; no user, address, token or payload fields.
    A bucket can only be promoted into one incident, preserving provenance.
    """
    class Kind(models.TextChoices):
        LOGIN_REJECTED = "login_rejected", "Login rejected"
        LOGIN_THROTTLED = "login_throttled", "Login throttled"
        RECOVERY_THROTTLED = "recovery_throttled", "Recovery throttled"
        VERIFY_REQUIRED = "verify_required", "Verification required"
        PRIVILEGED_LOGIN = "privileged_login", "Privileged sign-in"
        MEDIA_DENIED = "media_denied", "Gallery access denied"
        MEDIA_RECIPIENT = "media_recipient", "Gallery recipient mismatch"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    minute = models.DateTimeField()
    observed_at = models.DateTimeField(auto_now_add=True)
    incident = models.ForeignKey(SecurityIncident, on_delete=models.PROTECT, null=True, blank=True, related_name="observations")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["kind", "minute"], name="iw13_observation_bucket"),
            models.CheckConstraint(condition=Q(kind__in=("login_rejected", "login_throttled", "recovery_throttled", "verify_required", "privileged_login", "media_denied", "media_recipient")), name="iw13_observation_kind"),
        ]
        indexes = [models.Index(fields=["incident", "-minute", "-id"], name="iw13_obs_incident_idx")]
