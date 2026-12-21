"""Positive audit event visibility and minimal display projection.

Raw evidence is retained, but only the trusted superuser maintenance surface
can inspect it. This is application authorization, not database immutability.
"""
from django.db.models import Q
from django.db.models.fields.json import KeyTextTransform
from uuid import UUID

from .access import Capability, can_enter_internal, has_capability, can_view_system
from .approval_permissions import scope_approval_audit, visible_approvals
from .record_permissions import scope_employee_system_audit
from .models import InternalAuditEvent
from .iw13_access import (AUDIT_ACTIONS, DOMAINS, audit_condition, domain_audit_actions, reserved_case_audit,
                          scope_remediation_audit)


# Exact action/category/target contracts. New writers require explicit review.
CONTRACTS = {
    "internal.dashboard.view": ("access", "internal_workspace", "Opened LumisPixel Internal"),
    "internal.customer.note.view": ("customer", "accounts.User", "Viewed internal customer notes"),
    "internal.customer.note.create": ("customer", "accounts.User", "Added internal customer note"),
    "internal.customer.lifecycle.request": ("security", "approval_request", "Created governed customer lifecycle request"),
    "internal.customer.lifecycle.execute": ("customer", "accounts.User", "Executed governed account status change"),
    "internal.photographer.view": ("customer", "photographer_profile", "Viewed photographer workspace"),
    "internal.customer.view": ("customer", "accounts.User", "Viewed customer account"),
    "organization.department.created": ("employee", "department", "Created department"),
    "organization.department.updated": ("employee", "department", "Updated department"),
    "organization.role.created": ("employee", "internal_role", "Created internal role"),
    "organization.role.updated": ("employee", "internal_role", "Updated internal role"),
    "employee.manager.updated": ("employee", "employee_profile", "Updated reporting relationship"),
    "employee.password_setup.completed": ("employee", "employee_profile", "Completed secure password setup"),
    "employee.onboarding.acknowledged": ("employee", "employee_profile", "Acknowledged employee onboarding"),
    "employee.access.requested": ("security", "approval_request", "Requested governed employee access change"),
    "employee.access.executed": ("employee", "employee_profile", "Executed governed employee access change"),
    "employee.created": ("employee", "employee_profile", "Created employee"),
    "employee.updated": ("employee", "employee_profile", "Updated employee"),
    "employee.invitation.queued": ("employee", "employee_profile", "Queued employee access email"),
    "approval.request.create": ("security", "approval_request", "Created approval request"),
    "approval.request.approved": ("security", "approval_request", "Approved request"),
    "approval.request.rejected": ("security", "approval_request", "Rejected request"),
    "approval.request.cancelled": ("security", "approval_request", "Cancelled request"),
    "approval.request.executed": ("security", "approval_request", "Executed approval request"),
    "internal.ai.credit_grant.execute": ("ai", "photographer_profile", "Granted purchased AI credits"),
    "internal.billing.plan_override.execute": ("billing", "photographer_profile", "Changed managed subscription plan"),
    "support.intake.created": ("support", "support_ticket", "Created support ticket"),
    "internal.ticket.view": ("support", "support_ticket", "Viewed support ticket"),
    "internal.ticket.update": ("support", "support_ticket", "Updated support ticket"),
    "internal.ticket.note": ("support", "support_ticket", "Added internal support note"),
    "internal.ticket.reply": ("support", "support_ticket", "Replied to support ticket"),
    "internal.ticket.safety_referral": ("support", "support_ticket", "Referred support concern"),
    "internal.ticket.escalate": ("support", "support_ticket", "Escalated support ticket"),
    "support.template.created": ("support", "support_reply_template", "Created shared support draft"),
    "support.template.updated": ("support", "support_reply_template", "Updated shared support draft"),
    "support.customer.reopened": ("support", "support_ticket", "Customer reopened support ticket"),
    "support.sla.warning": ("support", "support_ticket", "SLA warning threshold reached"),
    "support.sla.breach": ("support", "support_ticket", "SLA deadline breached"),
    "support.sla.policy.activated": ("support", "support_sla_policy", "Activated approved SLA policy"),
    "support.sla.policy.deactivated": ("support", "support_sla_policy", "Deactivated SLA policy"),
    "support.notification.retry": ("support", "support_ticket", "Authorized support notification retry"),
    "internal.system.incident.acknowledge": ("system", "system_incident", "Incident acknowledge operation"),
    "internal.system.incident.investigate": ("system", "system_incident", "Incident investigate operation"),
    "internal.system.incident.mitigate": ("system", "system_incident", "Incident mitigate operation"),
    "internal.system.incident.resolve": ("system", "system_incident", "Incident resolve operation"),
    "internal.system.incident.close": ("system", "system_incident", "Incident close operation"),
    "internal.system.incident.assign": ("system", "system_incident", "Incident assign operation"),
    "internal.system.maintenance.create": ("system", "system_maintenance", "Maintenance create operation"),
    "internal.system.maintenance.cancel": ("system", "system_maintenance", "Maintenance cancel operation"),
    "internal.system.checks.request": ("system", "system_monitor", "Requested background system monitoring checks"),
    "internal.system.checks.run": ("system", "system_monitor", "Ran system monitoring checks"),
    "internal.system.alert.acknowledge": ("system", "system_alert", "Acknowledged system alert"),
    "internal.system.alert.resolve": ("system", "system_alert", "Resolved system alert"),
    "internal.system.alert.reopen": ("system", "system_alert", "Reopened system alert"),
    "automation.retry": ("system", "automation_job", "Authorized automation retry"),
    "automation.email.resolve": ("system", "email_delivery", "Recorded email outcome"),
    "automation.email.provider_lookup": ("system", "email_delivery", "Requested provider evidence lookup"),
    "iw15.report.request": ("security", "iw15_report", "Admitted internal report request"),
    "iw15.report.cancel": ("security", "iw15_report", "Cancelled internal report request"),
    "iw14.strategy.propose": ("security", "iw14_strategy", "Recorded restricted strategy proposal"),
    "audit.export.csv": ("security", "internal_audit_event", "Exported audit trail"),
    **{f"iw13.{name}.{action}": ("security", domain.target, label)
       for name, domain in DOMAINS.items() for action, label in AUDIT_ACTIONS.items()
       if action in domain_audit_actions(name)},
}


def known_event_condition():
    condition = Q(pk__in=[])
    for action, (category, target, _) in CONTRACTS.items():
        condition |= Q(action=action, category=category, target_type=target)
    return condition


def visible_audit_events(user, events):
    profile = getattr(user, "employee_profile", None)
    if not can_enter_internal(user, profile):
        return events.none()
    iw13 = audit_condition(user)
    events = events.filter(~reserved_case_audit() | iw13)
    if user.is_superuser:
        return scope_remediation_audit(user, events)
    # Keep the earlier record scopes, then positively authorize known events.
    events = scope_employee_system_audit(user, scope_approval_audit(user, events))
    allowed = Q(category="access", actor_id=profile.pk) | iw13
    if has_capability(user, Capability.APPROVAL_READ_ALL, profile):
        allowed |= Q(category="access")
    allowed |= Q(category="security", target_type="approval_request")
    for cap, category in ((Capability.CUSTOMER_READ, "customer"),
                          (Capability.EMPLOYEE_MANAGE, "employee"),
                          (Capability.SUPPORT_MANAGE, "support"),
                          (Capability.AI_READ, "ai"), (Capability.BILLING_READ, "billing")):
        if has_capability(user, cap, profile):
            allowed |= Q(category=category)
    if can_view_system(user, profile):
        allowed |= Q(category="system", target_type__in=("system_alert", "system_monitor"))
    if has_capability(user, Capability.SYSTEM_INCIDENT_READ, profile):
        allowed |= Q(category="system", target_type__in=("system_incident", "system_maintenance"))
    if has_capability(user, Capability.AUDIT_EXPORT, profile):
        allowed |= Q(category="security", action="audit.export.csv")
    if not has_capability(user, Capability.PHOTOGRAPHER_READ, profile):
        events=events.exclude(action="internal.photographer.view")
    if not has_capability(user, Capability.CUSTOMER_NOTES_READ, profile):
        events=events.exclude(action__in=("internal.customer.note.create","internal.customer.note.view"))
    return events.filter(known_event_condition() & allowed)


SAFE_NUMERIC_FIELDS = ("units", "transaction_id", "delivery_id", "comment_id", "event_id",
                       "attempt", "attempts", "check_count", "row_count", "row_limit")
SAFE_BOOLEAN_FIELDS = ("superuser", "attachment", "created_user_account", "truncated")


def project_event(event, *, include_metadata=True):
    contract = CONTRACTS.get(event.action)
    known = bool(contract and (event.category, event.target_type) == contract[:2])
    metadata = event.metadata if include_metadata and isinstance(event.metadata, dict) else {}
    safe = {}
    if known:
        for key in SAFE_NUMERIC_FIELDS:
            value = metadata.get(key)
            if type(value) is int and 0 <= value <= 2**63 - 1:
                safe[key] = value
        for key in SAFE_BOOLEAN_FIELDS:
            value = metadata.get(key)
            if type(value) is bool:
                safe[key] = value
        # Keep only the executor's recorded domain numeric evidence, not
        # arbitrary historical JSON, recipient identifiers, notes or hashes.
        evidence = metadata.get("execution")
        if event.action == "approval.request.executed" and isinstance(evidence, dict):
            safe["execution"] = {key: value for key, value in evidence.items()
                if key in ("ai_transaction_id", "subscription_id", "units")
                and type(value) is int and 0 <= value <= 2**63 - 1}
    category = event.category if event.category in InternalAuditEvent.Category.values else "unknown"
    return {"pk": event.pk, "category": category,
            "category_label": dict(InternalAuditEvent.Category.choices).get(category, "Unclassified"),
            "action": event.action if known else "unclassified",
            "summary": contract[2] if known else "Unclassified audit event",
            "target_type": event.target_type if known else "",
            "target_id": event.target_id if known else "",
            "actor_label": f"Employee record {event.actor_id}" if event.actor_id else "System / administrator",
            "actor_id": event.actor_id, "created_at": event.created_at, "metadata": safe}


def project_events(events, *, include_metadata=True):
    return [project_event(event, include_metadata=include_metadata) for event in events]


def summary_rows(events):
    """List projection avoids transferring large historical reasons and summaries."""
    return events.select_related(None).only("pk", "category", "action", "target_type", "target_id", "actor_id", "created_at")


def csv_cell(value):
    """Neutralize spreadsheet formulas, including leading whitespace/control chars."""
    value = "" if value is None else str(value)
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value

def customer_view_events(user, user_id):
    """Exact customer-view scope for a previously authorized target.
    
    The exact known tuple cannot be an employee/system/approval-target event.
    Approval references in metadata still require the existing record scope.
    The caller must resolve a qualifying customer before using this helper.
    """
    return _customer_view_events(user, user_id, scope_remediation_audit, visible_approvals)


def _customer_view_events_for_current(current, user_id):
    """Private projection after the outer customer read refreshed its actor."""
    from .iw13_access import _scope_remediation_audit_for_current
    from .approval_permissions import _visible_approvals_for_current
    return _customer_view_events(current, user_id, _scope_remediation_audit_for_current,
                                 _visible_approvals_for_current)


def _customer_view_events(user, user_id, remediation_scope, approval_scope):
    events = InternalAuditEvent.objects.all()
    if not isinstance(user_id, UUID) or not has_capability(user, Capability.CUSTOMER_READ):
        return events.none()
    events = events.filter(category="customer", action="internal.customer.view",
                           target_type="accounts.User", target_id=str(user_id))
    events = remediation_scope(user, events)
    if not has_capability(user, Capability.APPROVAL_READ_ALL):
        refs = approval_scope(user).order_by().values("reference")
        events = events.alias(_customer_approval_ref=KeyTextTransform("approval_reference", "metadata")).filter(
            ~Q(metadata__has_key="approval_reference") | Q(_customer_approval_ref__in=refs))
    return events.order_by("-created_at", "-pk")

