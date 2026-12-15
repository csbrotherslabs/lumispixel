"""IW8 scoped, read-only support operations selectors."""
from datetime import timedelta
from urllib.parse import urlencode

from django.db.models import Count, Q, F
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .intelligence_contracts import Period
from .intelligence_people import FINAL, _support_readings, response_observations, resolution_observations
from .models import Department, SupportTicket
from .pagination import window
from .support_permissions import visible_tickets
from .support_sla import summary as sla_summary, scoped_clocks

SORTS = {"recent": ("-updated_at", "-pk"), "oldest": ("updated_at", "pk"),
         "newest": ("-created_at", "-pk"), "created_oldest": ("created_at", "pk")}
SORT_CHOICES = (("recent", "Recent activity"), ("oldest", "Oldest activity"),
                ("newest", "Newest created"), ("created_oldest", "Oldest created"))


def reporting_period(params, now):
    days = params.get("days", "30")
    days = int(days) if days in ("7", "30", "90") else 30
    end = now
    try:
        supplied = parse_datetime(params.get("as_of", "")[:64])
        if supplied and timezone.is_aware(supplied) and now-timedelta(days=90) <= supplied <= now:
            end = supplied
    except (ValueError, OverflowError):
        pass
    return Period(end-timedelta(days=days), end), days


def directory_url(**filters):
    return reverse("internal_ops:tickets") + ("?" + urlencode(filters) if filters else "")


def command_context(actor, params):
    now = timezone.now()
    period, days = reporting_period(params, now)
    scope = visible_tickets(actor).order_by()
    readings = {r.key.removeprefix("support."): r.value for r in _support_readings(scope, period)}
    active = scope.exclude(status__in=FINAL)
    additional = scope.aggregate(resolved=Count("pk", filter=Q(status="resolved")),
                                 closed=Count("pk", filter=Q(status="closed")),
                                 high_urgent=Count("pk", filter=~Q(status__in=FINAL) & Q(priority__in=("urgent","high"))))
    cohort = {"days": days, "as_of": period.end.isoformat()}
    cards = []
    def card(label, value, hint, icon, **filters):
        cards.append(dict(label=label, value=value, hint=hint, icon=icon, url=directory_url(**filters)))
    card("Active backlog", readings["backlog"], "All non-final tickets · live", "bi-inbox", active=1)
    card("Unassigned", readings["unassigned"], "Active without an owner · live", "bi-person", unassigned=1)
    card("Overdue", readings["overdue"], "Past recorded due date · live", "bi-clock", overdue=1)
    card("Urgent & high", additional["high_urgent"], "Active priority work · live", "bi-flag", priority="high_urgent", active=1)
    card("New requests", readings["created"], f"Created in last {days} days", "bi-ticket", cohort="created", **cohort)
    card("Awaiting staff action", readings["open"]+readings["in_progress"], "Open or in progress · live", "bi-chat-dots", status="staff_action")
    card("Awaiting customer", readings["waiting_customer"], "Waiting on customer · live", "bi-hourglass-split", status="waiting_customer")
    card("Resolved", additional["resolved"], "Currently resolved · live", "bi-check-circle", status="resolved")
    for key, label, hint, icon, mode in (
        ("response", "Avg. first response", "Creation cohort; first public staff reply", "bi-stopwatch", "response"),
        ("resolution", "Avg. resolution", "Final tickets with recorded resolution in period", "bi-check2-all", "resolution"),
    ):
        value = readings[key+"_seconds"]
        display = f"{value / 3600:.1f} h" if value is not None else "Unavailable"
        card(label, display, f"{hint} · {readings[key+'_count']} observations", icon, cohort=mode, **cohort)
    department_rows = list(active.values("queue__code", "queue__name").annotate(total=Count("pk")).order_by("-total", "queue__code")[:8])
    employee_rows = list(active.values("assignee__employee_id", "assignee__user__first_name", "assignee__user__last_name")
                         .annotate(total=Count("pk")).order_by("-total", "assignee__employee_id")[:8])
    departments = [dict(label=row["queue__name"] or "No department", total=row["total"],
                        url=directory_url(active=1, department=row["queue__code"] or "unassigned")) for row in department_rows]
    employees = [dict(label=(" ".join(filter(None, (row["assignee__user__first_name"], row["assignee__user__last_name"]))) or row["assignee__employee_id"]) if row["assignee__employee_id"] else "Unassigned",
                      total=row["total"], url=directory_url(active=1, owner=row["assignee__employee_id"] or "unassigned")) for row in employee_rows]
    attention = [dict(label="Overdue requests", total=readings["overdue"], url=directory_url(overdue=1)),
                 dict(label="Urgent unassigned", total=readings["urgent_unassigned"], url=directory_url(priority="urgent",unassigned=1)),
                 dict(label="Open requests", total=readings["open"], url=directory_url(status="open"))]
    return dict(cards=cards, departments=departments, employees=employees, attention=attention,
                days=days, period=period, readings=readings, additional=additional, sla=sla_summary(scope,now))


def directory_context(request, actor):
    scope = visible_tickets(actor)
    params = request.GET
    q = params.get("q", "").strip()[:200]
    status = params.get("status", "all")
    priority = params.get("priority", "all")
    category = params.get("category", "all")
    department = params.get("department", "all").strip()[:64]
    owner = params.get("owner", "").strip()[:32]
    sort = params.get("sort", "recent")
    if sort not in SORTS:
        sort = "recent"
    flags = {key: params.get(key) == "1" for key in ("mine", "overdue", "unassigned", "active", "escalated")}
    tickets = scope.select_related("requester", "assignee__user", "queue").defer("description")
    if q:
        tickets = tickets.filter(Q(reference__icontains=q) | Q(subject__icontains=q) | Q(requester__email__icontains=q) | Q(requester__first_name__icontains=q) | Q(requester__last_name__icontains=q))
    if status in SupportTicket.Status.values:
        tickets = tickets.filter(status=status)
    elif status == "staff_action":
        tickets = tickets.filter(status__in=("open","in_progress"))
    else:
        status = "all"
    if priority in SupportTicket.Priority.values:
        tickets = tickets.filter(priority=priority)
    elif priority == "high_urgent":
        tickets = tickets.filter(priority__in=("high","urgent"))
    else:
        priority = "all"
    if category in SupportTicket.Category.values:
        tickets = tickets.filter(category=category)
    else:
        category = "all"
    if department == "unassigned":
        tickets = tickets.filter(queue__isnull=True)
    elif department != "all":
        tickets = tickets.filter(queue__code=department)
    if owner == "unassigned":
        tickets = tickets.filter(assignee__isnull=True)
    elif owner:
        tickets = tickets.filter(assignee__employee_id__iexact=owner)
    customer_id=params.get("customer_id","")
    if customer_id:
        try:
            if len(customer_id)>80:
                raise ValidationError("Invalid customer filter.")
            customer_pk=SupportTicket._meta.get_field("requester").target_field.to_python(customer_id)
            tickets=tickets.filter(requester_id=customer_pk)
        except (ValidationError,ValueError,TypeError,OverflowError):
            tickets=tickets.none()
    if flags["mine"]:
        profile = getattr(actor, "employee_profile", None)
        tickets = tickets.filter(assignee=profile) if profile else tickets.none()
    now = timezone.now()
    if flags["active"] or flags["overdue"] or flags["unassigned"] or flags["escalated"]:
        tickets = tickets.exclude(status__in=FINAL)
    age=params.get("age","")
    ranges={"under1":(0,1),"1to7":(1,7),"7to30":(7,30),"30plus":(30,None)}
    if age in ranges:
        lower,upper=ranges[age]
        tickets=tickets.exclude(status__in=FINAL).filter(created_at__lte=now-timedelta(days=lower))
        if upper is not None:
            tickets=tickets.filter(created_at__gt=now-timedelta(days=upper))
    else:
        age=""
    if flags["overdue"]:
        tickets = tickets.filter(due_at__lt=now)
    if flags["unassigned"]:
        tickets = tickets.filter(assignee__isnull=True)
    if flags["escalated"]:
        tickets = tickets.filter(escalated_at__isnull=False)
    sla_filter = params.get("sla","")
    clocks = scoped_clocks(scope.exclude(status__in=FINAL)).filter(completed_at__isnull=True,cancelled_at__isnull=True)
    if sla_filter == "breached":
        tickets = tickets.filter(pk__in=clocks.filter(deadline__lte=now).order_by().values("ticket_id"))
    elif sla_filter == "approaching":
        tickets = tickets.filter(pk__in=clocks.filter(warning_at__lte=now,deadline__gt=now).order_by().values("ticket_id"))
    else:
        sla_filter = ""
    period, days = reporting_period(params, now)
    cohort = params.get("cohort", "")
    if cohort == "created":
        tickets = tickets.filter(created_at__gte=period.start, created_at__lt=period.end)
    elif cohort == "response":
        tickets = response_observations(tickets, period, now)
    elif cohort == "resolution":
        tickets = resolution_observations(tickets, period)
    else:
        cohort = ""
    rows, nav = window(request, tickets, SORTS[sort], size=50)
    # Only expose departments represented in the caller's authorized tickets.
    departments = Department.objects.filter(pk__in=scope.order_by().values("queue_id")).order_by("name","pk")[:100]
    return dict(tickets=rows, nav=nav, query=q, selected_status=status, selected_priority=priority,
                selected_category=category, selected_department=department, selected_owner=owner,
                selected_sort=sort, cohort=cohort, days=days, as_of=period.end.isoformat(), selected_sla=sla_filter, selected_age=age, customer_id=customer_id if len(customer_id)<=80 else 'invalid-filter',
                status_choices=SupportTicket.Status.choices, priority_choices=SupportTicket.Priority.choices,
                category_choices=SupportTicket.Category.choices, departments=departments, sort_choices=SORT_CHOICES,
                advanced=bool(cohort or sla_filter or age or customer_id or category!="all" or department!="all" or owner or sort!="recent" or any(flags.values())), **flags)
