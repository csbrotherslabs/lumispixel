"""Positive, assigned-record scope for IW13; reuse existing capabilities."""
from dataclasses import dataclass
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models import CharField, Count, F, Q, Value
from django.utils import timezone
from django.db.models.functions import Cast, Replace

from .access import Capability, has_capability
from .iw13_models import (ComplianceObligation, PrivacyRequest, RemediationAction,
                          SecurityIncident, TrustSafetyCase)


@dataclass(frozen=True)
class Domain:
    model: type
    field: str
    read: Capability
    manage: Capability
    remedies: tuple[str, ...]

    @property
    def target(self):
        return "iw13_" + self.field


DOMAINS = {
    "security": Domain(SecurityIncident, "security_incident", Capability.IW13_SECURITY_READ,
                       Capability.IW13_SECURITY_MANAGE, ("account_review", "media_review")),
    "safety": Domain(TrustSafetyCase, "safety_case", Capability.IW13_SAFETY_READ,
                     Capability.IW13_SAFETY_MANAGE, ("safety_review",)),
    "privacy": Domain(PrivacyRequest, "privacy_request", Capability.IW13_PRIVACY_READ,
                      Capability.IW13_PRIVACY_MANAGE, ("privacy_review",)),
    "compliance": Domain(ComplianceObligation, "compliance_obligation", Capability.IW13_COMPLIANCE_READ,
                         Capability.IW13_COMPLIANCE_MANAGE, ("policy_review",)),
}
TARGETS = tuple(d.target for d in DOMAINS.values())
REMEDIATION_KIND = "iw13_remediation"
REMEDIATION_TARGET = "iw13_remediation"
AUDIT_ACTIONS = {
    "open": "Opened restricted case record",
    "assign": "Changed case assignment",
    "evidence_link": "Linked an authorized evidence reference",
    "evidence_read": "Read a restricted evidence reference",
    "remediation_request": "Requested independent remediation review",
    "observation_link": "Linked a minimized security observation",
    "transition": "Changed investigation state",
    "governance_intake": "Recorded authenticated request intake",
    "governance_config": "Configured governance review",
    "governance_hold": "Changed retention review hold",
    "governance_read": "Read minimized governance source status",
    "referral_link": "Linked a minimized support referral",
    "referral_read": "Read a restricted support referral",
}


def domain_audit_actions(name):
    domain_only = {"observation_link": ("security",), "transition": tuple(DOMAINS),
                   "governance_intake": ("privacy",), "governance_config": ("privacy", "compliance"),
                   "governance_hold": ("compliance",), "governance_read": ("privacy",),
                   "referral_link": ("safety",), "referral_read": ("safety",)}
    return tuple(action for action in AUDIT_ACTIONS if name in domain_only.get(action, DOMAINS))


def domain_for(name):
    if not isinstance(name, str) or name not in DOMAINS:
        raise PermissionDenied("Case operation unavailable.")
    return DOMAINS[name]


def active_identity(actor):
    """A stale role, suspended account or unverified identity never grants IW13."""
    if not getattr(actor, "is_authenticated", False) or not getattr(actor, "pk", None):
        return None
    current = get_user_model().objects.select_related(
        "employee_profile__role", "employee_profile__department").filter(pk=actor.pk).first()
    if (current is None or not current.can_login or current.account_status != current.AccountStatus.ACTIVE
            or not current.email_verified or current.required_password_reset):
        return None
    return current


def permits(current, *caps):
    return bool(current is not None and current.can_login and current.account_status == current.AccountStatus.ACTIVE
                and current.email_verified
                and not current.required_password_reset
                and all(has_capability(current, cap) for cap in caps))


def scoped_records(current, domain):
    """Internal helper for a freshly loaded identity. No caller-supplied scope."""
    records = domain.model.objects.all()
    if not permits(current, domain.read):
        return records.none()
    if current.is_superuser:
        return records
    return records.filter(assigned_to_id=current.employee_profile.pk)


def visible_cases(actor, name):
    domain = domain_for(name)
    return scoped_records(active_identity(actor), domain)


def case_hex(queryset):
    # SQLite stores UUIDField without hyphens; PostgreSQL renders canonical UUID.
    return queryset.order_by().annotate(_iw13_hex=Replace(
        Cast("pk", CharField()), Value("-"), Value(""))).values("_iw13_hex")


def case_for_reference(reference):
    found = [(name, d, getattr(reference, d.field + "_id")) for name, d in DOMAINS.items()
             if getattr(reference, d.field + "_id", None) is not None]
    if len(found) != 1:
        raise PermissionDenied("Case operation unavailable.")
    return found[0]


def audit_condition(actor):
    """Exact action/target combinations plus current case record reachability."""
    current = active_identity(actor) if any(has_capability(actor, d.read) for d in DOMAINS.values()) else None
    allowed = Q(pk__in=[])
    for name, domain in DOMAINS.items():
        if permits(current, domain.read):
            actions = tuple(f"iw13.{name}.{suffix}" for suffix in domain_audit_actions(name))
            allowed |= Q(category="security", target_type=domain.target, action__in=actions,
                         target_id__in=case_hex(scoped_records(current, domain)))
    return allowed


def reserved_case_audit():
    return Q(target_type__in=TARGETS) | Q(action__startswith="iw13.")


def reserved_approvals():
    return Q(kind=REMEDIATION_KIND) | Q(target_type__startswith="iw13_")


def visible_remediation_approvals(actor):
    """Only bound approvals. Review authority does not grant evidence access."""
    from .models import ApprovalRequest

    approvals = ApprovalRequest.objects.filter(kind=REMEDIATION_KIND, target_type=REMEDIATION_TARGET)
    if not (has_capability(actor, Capability.IW13_REMEDIATION_REVIEW)
            or has_capability(actor, Capability.IW13_REMEDIATION_REQUEST)):
        return approvals.none()
    return _visible_remediation_approvals_for_current(active_identity(actor))


def _visible_remediation_approvals_for_current(current):
    """Private read selector for an identity freshly loaded by this operation.

    Do not pass a session user or reuse this snapshot across requests. The same
    strict IW13 identity and capability checks apply, without a second reload.
    """
    from .models import ApprovalRequest

    approvals = ApprovalRequest.objects.filter(kind=REMEDIATION_KIND, target_type=REMEDIATION_TARGET)
    if not (permits(current, Capability.IW13_REMEDIATION_REVIEW)
            or permits(current, Capability.IW13_REMEDIATION_REQUEST)):
        return approvals.none()
    links = RemediationAction.objects.filter(approval_id__isnull=False, requested_by_id__isnull=False)
    if not permits(current, Capability.IW13_REMEDIATION_REVIEW):
        if not permits(current, Capability.IW13_REMEDIATION_REQUEST):
            return approvals.none()
        allowed = Q(pk__in=[])
        for domain in DOMAINS.values():
            allowed |= Q(**{f"{domain.field}_id__in": scoped_records(current, domain).order_by().values("pk")})
        links = links.filter(allowed, requested_by_id=current.pk)
    # These comparisons are structural; review itself revalidates the whole proposal.
    links = links.annotate(_iw13_hex=Replace(Cast("pk", CharField()), Value("-"), Value(""))).filter(
        approval__target_id=F("_iw13_hex"), approval__requester_user_id=F("requested_by_id"))
    return approvals.filter(pk__in=links.order_by().values("approval_id"))


def scope_remediation_audit(actor, events):
    """Also restrict generic approval audit rows for broadly privileged readers."""
    return _scope_remediation_audit(events, visible_remediation_approvals(actor))


def _scope_remediation_audit_for_current(current, events):
    """Use the current operation's trusted identity; retain all record predicates."""
    return _scope_remediation_audit(events, _visible_remediation_approvals_for_current(current))


def _scope_remediation_audit(events, approvals):
    from django.db.models.fields.json import KeyTextTransform
    from .models import ApprovalRequest
    reserved = ApprovalRequest.objects.filter(reserved_approvals()).order_by().values("reference")
    visible = approvals.order_by().values("reference")
    events = events.alias(_iw13_approval_ref=KeyTextTransform("approval_reference", "metadata"))
    direct = Q(target_type="approval_request", target_id__in=reserved)
    linked = Q(metadata__has_key="approval_reference", _iw13_approval_ref__isnull=False, _iw13_approval_ref__in=reserved)
    return events.filter((~direct | Q(target_id__in=visible)) &
                         (~linked | Q(_iw13_approval_ref__in=visible)))



FINAL = ("resolved", "closed")

def case_stats(records, name, *, include_retention=False):
    # A single aggregate on the authorized queryset. No customer identities, raw payloads or global totals.
    filters = {"active": Count("pk", filter=~Q(status__in=FINAL)),
               "unassigned": Count("pk", filter=~Q(status__in=FINAL) & Q(assigned_to__isnull=True)),
               "closed": Count("pk", filter=Q(status="closed"))}
    if name in ("privacy", "compliance"):
        filters["attention"] = Count("pk", filter=~Q(status__in=FINAL) & Q(due_at__lt=timezone.now()))
    else:
        filters["attention"] = Count("pk", filter=~Q(status__in=FINAL) & Q(severity__in=("high", "critical")))
    if name == "compliance" and include_retention:
        # Only flags on visible records, never the effective class-wide hold
        # predicate (which can depend on another actor's inaccessible case).
        filters["retention_reviews"] = Count("pk", filter=Q(kind="retention") & ~Q(status__in=FINAL))
        filters["recorded_hold_flags"] = Count("pk", filter=Q(kind="retention", hold_active=True))
    return records.aggregate(**filters)

