"""Bounded, read-only operational handoffs; domains own every state transition."""
from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.db.models import BooleanField, Case, F, IntegerField, Q, Value, When
from django.urls import reverse
from django.utils import timezone

from apps.automation.exceptions import visible as visible_exceptions
from apps.automation.models import OperationalException
from .access import Capability, has_capability
from .approval_permissions import _visible_approvals_for_current, own_approval_condition
from .automation_overview import CODES, SOURCES, URGENT
from .incident_permissions import visible_incidents
from .intelligence_contracts import fresh_actor
from .iw13_access import DOMAINS, FINAL, permits, scoped_records
from .models import ApprovalRequest, SupportTicket, SystemAlert
from .monitoring_contracts import registry
from .record_permissions import visible_system_alerts
from .support_permissions import visible_tickets

LIMIT = 5
SCOPES = ("visible", "mine")
FINAL_OPERATIONAL = ("resolved", "closed")
GOVERNANCE_LABELS = {
    "security": "Security investigations", "safety": "Trust & Safety cases",
    "privacy": "Privacy requests", "compliance": "Compliance obligations",
}


def _url(route, args=(), **params):
    url = reverse("internal_ops:" + route, args=args)
    return url + ("?" + urlencode(params) if params else "")


def _rank(field, ordered):
    return Case(*(When(**{field: item}, then=Value(i)) for i, item in enumerate(ordered)),
                default=Value(len(ordered)), output_field=IntegerField())


def _assigned(owner, own):
    if owner is None:
        return "Unassigned"
    return "Assigned to you" if own is not None and owner == own else "Assigned"


def _choice(choices, value):
    return dict(choices).get(value, "Unclassified")


def _row(label, status, priority, ownership, url, *, due=None, observed=None,
         observed_label="Updated", overdue=False):
    # Never pass an ORM instance or raw payload to the presentation boundary.
    return dict(label=label, status=status, priority=priority, ownership=ownership,
                url=url, due=due, observed=observed, observed_label=observed_label, overdue=overdue)


def _group(groups, key, title, url, rows, project):
    # At most LIMIT+1 selected records per domain; never count the full scope.
    sample = list(rows[:LIMIT + 1])
    if sample:
        groups.append(dict(key=key, title=title, url=url, more=len(sample) > LIMIT,
                           rows=[project(row) for row in sample[:LIMIT]]))


def operational_priorities(user, scope="visible"):
    if scope not in SCOPES:
        raise ValidationError("Unknown operational scope.")
    current = fresh_actor(user)
    profile = getattr(current, "employee_profile", None)
    employee_id = profile.pk if profile else None
    department_id = profile.department_id if profile else None
    mine = scope == "mine"
    now = timezone.now()
    groups = []

    # Pending only: being able to see a request is not independent review authority.
    own = own_approval_condition(current, profile)
    approvals = _visible_approvals_for_current(current).filter(status=ApprovalRequest.Status.PENDING)
    if mine:
        approvals = approvals.filter(own)
    approvals = approvals.annotate(
        priority_rank=_rank("risk_level", ("critical", "high", "medium", "low")),
        own_request=Case(When(own, then=Value(True)), default=Value(False), output_field=BooleanField()),
    ).order_by("priority_rank", "created_at", "pk").values(
        "reference", "kind", "risk_level", "created_at", "own_request", "approver_department_id")
    _group(groups, "approvals", "Pending approvals",
           _url("approvals", status="pending", **({"mine": 1} if mine else {})), approvals,
           lambda r: _row(
               _choice(ApprovalRequest.Kind.choices, r["kind"]) + " · " + r["reference"],
               "Pending review", _choice(ApprovalRequest.Risk.choices, r["risk_level"]),
               "Requested by you" if r["own_request"] else (
                   "Your department" if department_id is not None and r["approver_department_id"] == department_id
                   else "Department routed" if r["approver_department_id"] is not None else "No department"),
               _url("approval_detail", (r["reference"],)), observed=r["created_at"], observed_label="Requested"))

    tickets = visible_tickets(current).exclude(status__in=FINAL_OPERATIONAL)
    if mine:
        tickets = tickets.filter(assignee_id=employee_id) if employee_id is not None else tickets.none()
    else:
        priority = (Q(priority__in=("urgent", "high")) | Q(due_at__lt=now) |
                    Q(escalated_at__isnull=False))
        if employee_id is not None:
            priority |= Q(assignee_id=employee_id)
        tickets = tickets.filter(priority)
    tickets = tickets.annotate(priority_rank=_rank("priority", ("urgent", "high", "normal", "low")),
                              escalation_rank=Case(When(escalated_at__isnull=False, then=Value(0)),
                                                   default=Value(1), output_field=IntegerField())
                              ).order_by("escalation_rank", "priority_rank",
                                         F("due_at").asc(nulls_last=True), "pk").values(
        "reference", "category", "status", "priority", "due_at", "escalated_at",
        "assignee_id", "queue_id", "updated_at")
    def ticket_row(r):
        overdue = r["due_at"] is not None and r["due_at"] < now
        label = _choice(SupportTicket.Category.choices, r["category"]) + " · " + r["reference"]
        priority = _choice(SupportTicket.Priority.choices, r["priority"])
        if r["escalated_at"] is not None:
            priority += " · Escalated"
        ownership = _assigned(r["assignee_id"], employee_id)
        if department_id is not None and r["queue_id"] == department_id:
            ownership += " · Your department"
        return _row(label, _choice(SupportTicket.Status.choices, r["status"]), priority,
                    ownership, _url("ticket_detail", (r["reference"],)), due=r["due_at"],
                    observed=r["updated_at"], overdue=overdue)
    _group(groups, "support", "Priority support tickets",
           _url("tickets", mine=1, active=1) if mine else _url("support_queues"), tickets, ticket_row)

    # Use exactly the incident visibility policy, not the alert namespace alone.
    incidents = visible_incidents(current, profile).exclude(status__in=FINAL_OPERATIONAL)
    if mine:
        incident_rows = incidents.filter(assignee_id=employee_id) if employee_id is not None else incidents.none()
    else:
        incident_rows = incidents
    labels = {contract.key: contract.label for contract in registry()}
    incident_rows = incident_rows.order_by("severity", "detected_at", "pk").values(
        "pk", "dependency", "status", "severity", "assignee_id", "detected_at", "escalated_at")
    _group(groups, "incidents", "Active system incidents", _url("system_incidents", status="active"),
           incident_rows, lambda r: _row(
               labels.get(r["dependency"], "Infrastructure condition"),
               r["status"].replace("_", " ").capitalize(),
               r["severity"].upper() + (" · Escalated" if r["escalated_at"] else ""),
               _assigned(r["assignee_id"], employee_id),
               _url("system_incident_detail", (r["pk"],)), observed=r["detected_at"], observed_label="Detected"))

    if not mine:
        # Do not show the same alert and its visible active incident twice. An
        # inaccessible incident never suppresses a separately visible alert.
        # Alerts have no task assignee or safe record-detail GET route.
        alerts = visible_system_alerts(current, profile).exclude(status="resolved").exclude(
            pk__in=incidents.order_by().values("alert_id"))
        alerts = alerts.annotate(priority_rank=_rank("severity", ("critical", "warning", "info"))
                                 ).order_by("priority_rank", "-last_seen_at", "-pk").values(
            "severity", "status", "last_seen_at")
        _group(groups, "alerts", "Other active system alerts", _url("system", section="alerts"),
               alerts, lambda r: _row(
                   _choice(SystemAlert.Severity.choices, r["severity"]) + " system alert",
                   _choice(SystemAlert.Status.choices, r["status"]),
                   "", "", "", observed=r["last_seen_at"], observed_label="Last seen"))

    # Preserve the existing superuser-only findings boundary. A finding is
    # evidence for follow-up, not proof of failed business delivery or recovery.
    if has_capability(current, Capability.AUTOMATION_READ, profile) and current.is_superuser:
        findings = visible_exceptions(current).exclude(status="resolved")
        if mine:
            findings = findings.filter(assigned_to_id=current.pk)
        findings = findings.annotate(
            urgent_rank=Case(When(code__in=URGENT, then=Value(0)), default=Value(1),
                             output_field=IntegerField())
        ).order_by("urgent_rank", "first_seen_at", "pk").values(
            "pk", "source", "code", "status", "assigned_to_id", "last_checked_at")
        _group(groups, "automation", "Automation findings", _url("automation_center", section="findings"),
               findings, lambda r: _row(
                   SOURCES.get(r["source"], "Operational finding"),
                   _choice(OperationalException.Status.choices, r["status"]),
                   CODES.get(r["code"], "Review finding"),
                   _assigned(r["assigned_to_id"], current.pk),
                   _url("automation_center", section="findings", finding=r["pk"], status="active"),
                   observed=r["last_checked_at"], observed_label="Last checked"))

    # Only scopes explicitly granted by IW13. No case subject, evidence,
    # customer identity, source ticket, approval payload or raw case notes.
    for name, domain in DOMAINS.items():
        if not permits(current, domain.read):
            continue
        rows = scoped_records(current, domain).exclude(status__in=FINAL)
        if mine:
            rows = rows.filter(assigned_to_id=employee_id) if employee_id is not None else rows.none()
        fields = ["pk", "kind", "status", "assigned_to_id", "updated_at"]
        timed = name in ("privacy", "compliance")
        if timed:
            fields.append("due_at")
            rows = rows.order_by(F("due_at").asc(nulls_last=True), "created_at", "pk")
        else:
            fields.append("severity")
            rows = rows.annotate(priority_rank=_rank("severity", ("critical", "high", "medium", "low", "unassessed"))
                                 ).order_by("priority_rank", "created_at", "pk")
        def case_row(r):
            due = r.get("due_at")
            severity = _choice(domain.model.Severity.choices, r["severity"]) if not timed else ""
            return _row(_choice(domain.model.Kind.choices, r["kind"]),
                        _choice(domain.model._meta.get_field("status").choices, r["status"]),
                        severity, _assigned(r["assigned_to_id"], employee_id),
                        _url("iw13_detail", (name, r["pk"])), due=due,
                        observed=r["updated_at"], overdue=bool(due and due < now))
        _group(groups, name, GOVERNANCE_LABELS[name], _url("iw13_register", (name,), status="active"),
               rows.values(*fields), case_row)

    # Domain-specific ordering, never a cross-domain risk score or total.
    order = ("incidents", "alerts", "approvals", "support", "automation",
             "security", "safety", "privacy", "compliance")
    groups.sort(key=lambda group: order.index(group["key"]))
    return groups
