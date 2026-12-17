"""Approval visibility is independent from review and execution authority."""
from django.db.models import Q
from django.db.models.fields.json import KeyTextTransform

from .access import Capability, can_enter_internal, has_capability
from .models import ApprovalRequest


def own_approval_condition(user, profile):
    condition = Q(requester_user_id=user.pk)
    if profile is not None:
        # Legacy records may have only an employee FK. Do not override a
        # populated, conflicting authoritative requester_user identity.
        condition |= Q(requester_user__isnull=True, requester_id=profile.pk)
    return condition


def visible_approvals(user):
    from .iw13_access import visible_remediation_approvals
    return _visible_approvals(user, visible_remediation_approvals)


def _visible_approvals_for_current(current):
    """For immediate reads within an operation that reloaded its own actor."""
    from .iw13_access import _visible_remediation_approvals_for_current
    return _visible_approvals(current, _visible_remediation_approvals_for_current)


def _visible_approvals(user, remediation_scope):
    approvals = ApprovalRequest.objects.all()
    profile = getattr(user, "employee_profile", None) if user.is_authenticated else None
    if not can_enter_internal(user, profile):
        return approvals.none()
    # Dedicated IW13 reviews have their own bound-record scope, including for
    # existing broad Executive approval readers.
    from .iw13_access import reserved_approvals
    iw13 = remediation_scope(user).order_by().values("pk")
    ordinary = ~reserved_approvals()
    if has_capability(user, Capability.APPROVAL_READ_ALL, profile):
        return approvals.filter(ordinary | Q(pk__in=iw13))

    condition = own_approval_condition(user, profile)
    condition |= Q(approver_department_id=profile.department_id)
    # Match the existing operational departments for typed resource workflows.
    # This grants visibility, not review/execute authority.
    domain_kinds = []
    if profile.department.code in {"finance", "ai-operations"}:
        domain_kinds.append(ApprovalRequest.Kind.AI_CREDITS)
    if profile.department.code == "finance":
        domain_kinds.append(ApprovalRequest.Kind.PLAN_OVERRIDE)
    if domain_kinds:
        condition |= Q(kind__in=domain_kinds, target_type="photographer_profile")
    return approvals.filter((ordinary & condition) | Q(pk__in=iw13))


def scope_approval_audit(user, events):
    """Protect approval-linked audit records on every existing audit surface."""
    profile = getattr(user, "employee_profile", None) if user.is_authenticated else None
    if not can_enter_internal(user, profile):
        return events.none()
    if has_capability(user, Capability.APPROVAL_READ_ALL, profile):
        from .iw13_access import scope_remediation_audit
        return scope_remediation_audit(user, events)

    references = visible_approvals(user).order_by().values("reference")
    approval_event = Q(target_type="approval_request") | Q(action__startswith="approval.request.")
    domain_event = Q(action__in=("internal.ai.credit_grant.execute",
                                "internal.billing.plan_override.execute")) | Q(metadata__has_key="approval_reference")
    return events.alias(_linked_approval_ref=KeyTextTransform("approval_reference", "metadata")).filter(
        (~approval_event | Q(target_type="approval_request", target_id__in=references))
        & (~domain_event | Q(_linked_approval_ref__in=references))
    )


def can_open_resource_control(user, approval, profile=None):
    if approval.kind == ApprovalRequest.Kind.AI_CREDITS:
        capability = Capability.AI_READ
    elif approval.kind == ApprovalRequest.Kind.PLAN_OVERRIDE:
        capability = Capability.BILLING_READ
    else:
        return False
    return has_capability(user, capability, profile)



def can_execute_resource(user, employee, approval):
    """Visibility is not execution authority. Preserve two-person control."""
    if not can_enter_internal(user, employee):
        return False
    if approval.status != ApprovalRequest.Status.APPROVED:
        return False
    if not approval.requester_user_id or not approval.reviewed_by_user_id or not approval.reviewed_at:
        return False
    if approval.requester_user_id == approval.reviewed_by_user_id:
        return False
    if approval.requester_user_id == user.pk or (employee and approval.requester_id == employee.pk):
        return False
    if approval.target_type != "photographer_profile":
        return False
    if not approval.approver_department_id or not approval.approver_department.is_active or approval.approver_department.code != "finance":
        return False
    if not can_open_resource_control(user, approval, employee):
        return False
    if user.is_superuser:
        return True
    allowed = {"finance", "executive"}
    if approval.kind == ApprovalRequest.Kind.AI_CREDITS:
        allowed.add("ai-operations")
    return employee.department.code in allowed
