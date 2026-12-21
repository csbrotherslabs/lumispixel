"""Presentation only: explicit module access and fixed server-owned destinations.

The request decorator has already enforced workspace entry. Every destination
continues to enforce its own capability, record scope and mutation policy.
No ORM access, user-supplied route names, or authorization grants here.
"""
from dataclasses import dataclass

from django.urls import reverse


@dataclass(frozen=True)
class Module:
    key: str
    name: str
    icon: str
    route: str
    group: str
    routes: tuple = ()


MODULES = (
    Module("dashboard", "Command Center", "bi-grid-1x2", "dashboard", ""),
    Module("growth", "Growth Intelligence", "bi-graph-up-arrow", "growth", "",
           ("growth_strategy_detail",)),
    Module("reporting", "Reporting Center", "bi-file-earmark-bar-graph", "reporting", "",
           ("reporting_action", "report_download")),
    Module("customers", "Customers", "bi-people", "customer_command", "Operations",
           ("customers", "customer_cohort", "customer_detail", "photographer_list",
            "photographer_detail", "customer_segments", "customer_segment_detail",
            "customer_notes", "customer_note_create", "customer_lifecycle_request")),
    Module("tickets", "Tickets", "bi-ticket-perforated", "tickets", "Operations",
           ("ticket_detail", "support_command", "support_queues", "support_sla_policies",
            "support_intelligence", "support_reply_library", "support_bulk_assign",
            "support_assignee_options")),
    Module("employees", "Employees", "bi-person-badge", "employees", "Operations",
           ("employee_create", "employee_detail", "employee_edit", "employee_resend_invitation",
            "employee_command", "employee_onboarding", "employee_acknowledge", "employee_activity",
            "employee_access_request", "department_list", "department_create", "department_detail",
            "department_edit", "role_list", "role_create", "role_detail", "role_edit",
            "organization_chart", "employee_manager_edit")),
    Module("ai_operations", "AI Operations", "bi-stars", "ai_operations", "Intelligence",
           ("request_ai_credit_grant",)),
    Module("storage_operations", "Storage", "bi-hdd-stack", "storage_operations", "Intelligence"),
    Module("infrastructure_economics", "Infrastructure Economics", "bi-graph-up",
           "infrastructure_economics", "Intelligence"),
    Module("billing_operations", "Billing & Usage", "bi-credit-card", "billing_operations", "Intelligence",
           ("subscription_detail", "request_plan_override", "photographer_financial_operations",
            "photographer_intelligence", "subscription_intelligence")),
    Module("automation_center", "Automation Center", "bi-gear-wide-connected",
           "automation_center", "Intelligence",
           ("email_operations", "email_exceptions", "email_delivery_detail", "email_history",
            "email_reconcile_provider", "email_intent_cancel", "email_resolve", "automation_history",
            "automation_finding_action", "automation_exception_directory",
            "automation_exception_action", "automation_retry", "support_notification_retry")),
    Module("trust_safety", "Trust & Safety", "bi-shield-lock", "iw13_overview", "Governance",
           ("iw13_register", "iw13_detail", "iw13_evidence")),
    Module("approvals", "Approvals", "bi-check2-square", "approvals", "Governance",
           ("approval_create", "approval_detail", "approved_operation", "customer_lifecycle_execute",
            "employee_access_execute", "employee_access_withdraw")),
    Module("audit", "Audit", "bi-shield-check", "audit", "Governance",
           ("audit_detail", "audit_export")),
    Module("system", "System", "bi-activity", "system", "Governance",
           ("system_alert_action", "system_incidents", "system_incident_detail",
            "system_maintenance", "system_reliability")),
)


def visible_modules(access, route=None):
    return tuple({
        "key": module.key, "name": module.name, "icon": module.icon,
        "url_name": "internal_ops:" + module.route,
        "group": module.group or "Leadership",
        "active": route in (module.route, *module.routes),
    } for module in MODULES if access.get(module.key) is True)


def navigation_groups(modules):
    groups = []
    for module in modules:
        label = "" if module["group"] == "Leadership" else module["group"]
        if not groups or groups[-1]["label"] != label:
            groups.append({"label": label, "modules": []})
        groups[-1]["modules"].append(module)
    return groups


# Fixed source-module hints for authorized report previews, not record-level
# evidence links or filtered report drilldowns. Unknown definitions get no link.
REPORT_SOURCE_MODULE = {
    "EX01": "dashboard", "EX02": "dashboard", "EX03": "dashboard", "EX04": "dashboard",
    "GR01": "growth", "GR02": "growth", "GR03": "growth", "GR04": "growth",
    "GR05": "customers", "GR06": "growth",
    "FN01": "billing_operations", "FN02": "billing_operations", "FN03": "billing_operations",
    "FN04": "billing_operations", "FN05": "billing_operations",
    "IR01": "storage_operations", "IR02": "storage_operations",
    "IR03": "ai_operations", "IR04": "ai_operations", "IR05": "infrastructure_economics",
    "OP01": "system", "OP02": "system", "OP03": "system", "OP04": "automation_center",
    "OP05": "automation_center", "OP06": "tickets", "OP07": "automation_center",
    "TS01": "trust_safety", "TS02": "trust_safety", "TS03": "trust_safety",
    "TS04": "trust_safety", "TS05": "trust_safety",
}


def report_source_link(access, authorized_definition):
    key = REPORT_SOURCE_MODULE.get(authorized_definition.key)
    for module in visible_modules(access):
        if module["key"] == key:
            return {"name": module["name"], "url": reverse(module["url_name"])}
    return None
