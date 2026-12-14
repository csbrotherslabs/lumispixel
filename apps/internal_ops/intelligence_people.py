"""IW5.6 personnel and support. Global history requires global capability."""
from decimal import Decimal
from django.db.models import Count, Q, F, Sum, OuterRef, Subquery, DurationField, ExpressionWrapper
from django.utils import timezone
from .access import Capability, can_enter_internal
from .intelligence_contracts import Reading, authorize, require_elapsed_period, fresh_actor
from .models import Department, EmployeeProfile, SupportTicket, SupportTicketComment
from .record_permissions import directory_eligibility
from .support_permissions import visible_tickets

FINAL = (SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED)


def seconds(duration):
    return Decimal(duration.days * 86400 + duration.seconds) + Decimal(duration.microseconds) / 1000000


def duration_readings(prefix, total, count):
    return [Reading(prefix + "_count", count),
            Reading(prefix + "_total_seconds", seconds(total) if total is not None else 0),
            Reading(prefix + "_seconds", (seconds(total) / count).quantize(Decimal("0.000001"))
                    if count and total is not None else None, status="measured" if count and total is not None else "unavailable")]


def _employee_readings():
    eligible = directory_eligibility()
    rows = EmployeeProfile.objects.order_by()
    data = rows.aggregate(active=Count("pk", filter=Q(status=EmployeeProfile.Status.ACTIVE)),
                          eligible=Count("pk", filter=eligible))
    # Subtraction avoids SQL NULL semantics in negated joined predicates.
    result = [Reading("employee." + k, v) for k, v in data.items()]
    result.extend([Reading("employee.departments", Department.objects.filter(is_active=True).count()),
                   Reading("employee.assignment_exceptions", data["active"] - data["eligible"])])
    groups = [Reading("employee.by_department", r["n"], "department:" + str(r["department_id"]))
              for r in rows.filter(eligible).values("department_id").annotate(n=Count("pk"))]
    if sum(r.value for r in groups) != data["eligible"]:
        result.append(Reading("employee.by_department", None, status="unavailable"))
    else:
        result.extend(groups or [Reading("employee.by_department", 0)])
    return tuple(result)


def employee_readings(user):
    authorize(user, "employee.active")
    return _employee_readings()


def first_public_staff_reply():
    """Canonical attributable reply selector, shared by reports and drill-downs."""
    return Subquery(SupportTicketComment.objects.filter(ticket_id=OuterRef("pk"), is_internal=False).filter(
        Q(author_employee__isnull=False) | (Q(author_user__isnull=False) & ~Q(author_user_id=OuterRef("requester_id")))
    ).order_by("created_at", "pk").values("created_at")[:1])


def response_observations(scope, period, now):
    return scope.filter(created_at__gte=period.start, created_at__lt=period.end).annotate(
        first_reply=first_public_staff_reply()).filter(first_reply__gte=F("created_at"), first_reply__lte=now)


def resolution_observations(scope, period):
    return scope.filter(status__in=FINAL, resolved_at__gte=period.start,
                        resolved_at__lt=period.end).filter(resolved_at__gte=F("created_at"))


def _support_readings(scope, period):
    now = timezone.now()
    scope = scope.order_by()
    active = ~Q(status__in=FINAL)
    urgent = Q(priority=SupportTicket.Priority.URGENT)
    unassigned = Q(assignee__isnull=True)
    data = scope.aggregate(
        open=Count("pk", filter=Q(status=SupportTicket.Status.OPEN)),
        in_progress=Count("pk", filter=Q(status=SupportTicket.Status.IN_PROGRESS)),
        waiting_customer=Count("pk", filter=Q(status=SupportTicket.Status.WAITING_CUSTOMER)),
        backlog=Count("pk", filter=active),
        overdue=Count("pk", filter=active & Q(due_at__lt=now)),
        urgent=Count("pk", filter=active & urgent),
        unassigned=Count("pk", filter=active & unassigned),
        urgent_unassigned=Count("pk", filter=active & urgent & unassigned),
        created=Count("pk", filter=Q(created_at__gte=period.start, created_at__lt=period.end)))
    result = [Reading("support." + k, v) for k, v in data.items()]
    responses = response_observations(scope, period, now)
    resolution = resolution_observations(scope, period)
    for name, rows, field in (("response", responses, "first_reply"), ("resolution", resolution, "resolved_at")):
        totals = rows.aggregate(n=Count("pk"), total=Sum(ExpressionWrapper(
            F(field)-F("created_at"), output_field=DurationField())))
        result.extend(duration_readings("support."+name, totals["total"], totals["n"]))
    result.append(Reading("support.sla_compliance", None, status="unavailable"))
    return tuple(result)


def support_readings(user, period):
    """Live scope only; limited staff never read global support snapshots."""
    actor = fresh_actor(user)
    return _support_readings(visible_tickets(actor), require_elapsed_period(period))
