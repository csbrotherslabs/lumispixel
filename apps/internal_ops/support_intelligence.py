"""Live, scoped operational intelligence; no invented historical stock values."""
from datetime import timedelta, timezone as dt_timezone

from django.db.models import Count, F, Q
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .decorators import internal_employee_required
from .intelligence_contracts import fresh_actor
from .intelligence_people import FINAL, _support_readings, resolution_observations
from .models import SupportTicket, SupportSLAClock, InternalAuditEvent
from .support_operations import reporting_period, directory_url
from .support_permissions import visible_tickets, manages_support
from .support_sla import scoped_clocks, summary


def period_sla(scope, period):
    clocks=scoped_clocks(scope)
    completed=clocks.filter(completed_at__gte=period.start,completed_at__lt=period.end)
    result=[]
    for kind,label in SupportSLAClock.Kind.choices:
        values=completed.filter(kind=kind).aggregate(total=Count("pk"),met=Count("pk",filter=Q(completed_at__lte=F("deadline"))))
        cancelled=clocks.filter(kind=kind,cancelled_at__gte=period.start,cancelled_at__lt=period.end).count()
        result.append(dict(label=label,total=values["total"],met=values["met"],missed=values["total"]-values["met"],
                           cancelled=cancelled,compliance=round(100*values["met"]/values["total"],1) if values["total"] else None))
    return result


def daily(rows, field):
    return {row["day"]:row["total"] for row in rows.order_by().annotate(day=TruncDate(field,tzinfo=dt_timezone.utc))
            .values("day").annotate(total=Count("pk")).order_by("day")}


def breakdown(rows,field,choices,filters,base_filters=None):
    counts={row[field]:row["total"] for row in rows.order_by().values(field).annotate(total=Count("pk"))}
    return [dict(label=label,total=counts.get(key,0),url=directory_url(**{**(base_filters or {}),filters:key})) for key,label in choices]


def intelligence_context(actor, params):
    now=timezone.now()
    period,days=reporting_period(params,now)
    scope=visible_tickets(actor).order_by()
    active=scope.exclude(status__in=FINAL)
    created=scope.filter(created_at__gte=period.start,created_at__lt=period.end)
    resolved=resolution_observations(scope,period)
    readings={r.key.removeprefix("support."):r.value for r in _support_readings(scope,period)}
    created_daily=daily(created,"created_at")
    resolved_daily=daily(resolved,"resolved_at")
    # A rolling window can have two partial UTC dates at its endpoints.
    start=period.start.astimezone(dt_timezone.utc).date()
    end=(period.end-timedelta(microseconds=1)).astimezone(dt_timezone.utc).date()
    series=[dict(day=start+timedelta(days=i),created=created_daily.get(start+timedelta(days=i),0),
                 resolved=resolved_daily.get(start+timedelta(days=i),0)) for i in range((end-start).days+1)]
    peak=max([1]+[max(row["created"],row["resolved"]) for row in series])
    for row in series:
        row.update(created_pct=round(100*row["created"]/peak,2),resolved_pct=round(100*row["resolved"]/peak,2))
    cohort=dict(days=days,as_of=period.end.isoformat())
    cards=[dict(label="New requests",value=readings["created"],url=directory_url(cohort="created",**cohort)),
           dict(label="Recorded resolutions",value=readings["resolution_count"],url=directory_url(cohort="resolution",**cohort)),
           dict(label="Active backlog · live",value=readings["backlog"],url=directory_url(active=1)),
           dict(label="Overdue · live",value=readings["overdue"],url=directory_url(overdue=1))]
    for key,label in (("response","Average first response"),("resolution","Average resolution")):
        value=readings[key+"_seconds"]
        cards.append(dict(label=label,value=f"{value/3600:.1f} h" if value is not None else "Unavailable",
            hint=f'{readings[key+"_count"]} observations',url=directory_url(cohort=key,**cohort)))
    categories=breakdown(created,"category",SupportTicket.Category.choices,"category",dict(cohort="created",**cohort))
    priorities=breakdown(active,"priority",SupportTicket.Priority.choices,"priority",dict(active=1))
    owners=active.values("assignee__employee_id","assignee__user__first_name","assignee__user__last_name").annotate(
        total=Count("pk"),overdue=Count("pk",filter=Q(due_at__lt=now))).order_by("-total","assignee__employee_id")[:20]
    workload=[dict(label=(" ".join(filter(None,(o["assignee__user__first_name"],o["assignee__user__last_name"]))) or o["assignee__employee_id"] or "Unassigned"),
        total=o["total"],overdue=o["overdue"],url=directory_url(active=1,owner=o["assignee__employee_id"] or "unassigned")) for o in owners]
    ranges=(("Under 24 hours",0,1,"under1"),("1–6 days",1,7,"1to7"),("7–29 days",7,30,"7to30"),("30 days or older",30,None,"30plus"))
    predicates={}
    for label,lower,upper,key in ranges:
        predicates[key]=Q(created_at__lte=now-timedelta(days=lower))
        if upper is not None:
            predicates[key]&=Q(created_at__gt=now-timedelta(days=upper))
    counts=active.aggregate(**{key:Count("pk",filter=value) for key,value in predicates.items()})
    ages=[dict(label=label,total=counts[key],url=directory_url(active=1,age=key)) for label,_,_,key in ranges]
    # Customer reopening event counts are events, not unique tickets or rates.
    reopenings=InternalAuditEvent.objects.filter(category="support",target_type="support_ticket",action="support.customer.reopened",
        target_id__in=scope.values("reference"),created_at__gte=period.start,created_at__lt=period.end).count()
    return dict(days=days,period=period,cards=cards,series=series,chart_peak=peak,categories=categories,priorities=priorities,
                workload=workload,ages=ages,reopenings=reopenings,sla_period=period_sla(scope,period),
                sla_live=summary(scope,now),readings=readings)


@internal_employee_required
@never_cache
@require_GET
def support_intelligence(request):
    actor=fresh_actor(request.user)
    return render(request,"internal_ops/tickets/intelligence.html",dict(employee=getattr(actor,"employee_profile",None),
        is_internal_superuser=actor.is_superuser,can_manage_library=manages_support(actor),active_nav="tickets",support_tab="intelligence",
        **intelligence_context(actor,request.GET)))
