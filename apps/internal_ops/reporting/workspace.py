"""Reporting workspace: presentation only; all mutations use Batch E services."""
from datetime import date, datetime, time, timedelta, timezone as utc
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR
from urllib.parse import urlencode
from uuid import UUID, uuid4

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from ..access import Capability, has_capability
from ..decorators import internal_capability_required
from ..navigation import report_source_link
from ..intelligence_contracts import Period
from .business import default_period
from .distribution import _isolated_email, queue_report_email
from .execution import LEASE, MAX_ATTEMPTS, RETRYABLE, RETRY_DELAY, request_retry
from .library import attempt_history, library
from .permissions import _identity, authorize_report, catalog
from .periods import window
from .preview import preview
from .rendering import snapshot
from .scheduling import create_schedule, list_schedules, pause_schedule, resume_schedule
from .services import cancel_request, request_report

TABS = (
    ("overview", "Executive Overview", "bi-grid"),
    ("catalog", "Report Catalog", "bi-file-earmark-bar-graph"),
    ("library", "Report Library", "bi-folder2-open"),
    ("schedules", "Scheduled Reports", "bi-calendar3"),
    ("activity", "Report Activity", "bi-clock-history"),
)
DOMAINS = (
    ("executive", "Executive"), ("growth", "Growth & Customer"),
    ("financial", "Financial"), ("infrastructure", "Infrastructure & Resources"),
    ("operations", "Operations"), ("governance", "Trust, Safety & Compliance"),
)
DOMAIN_ICONS = {"executive": "bi-graph-up-arrow", "growth": "bi-people",
    "financial": "bi-wallet2", "infrastructure": "bi-server", "operations": "bi-gear",
    "governance": "bi-shield-check"}
STATES = {"measured": "success", "stale": "warning", "unavailable": "neutral", "suppressed": "neutral"}
NOTICES = {
    "requested": "Report request recorded. Processing is asynchronous.",
    "scheduled": "Schedule recorded. No external delivery has been activated.",
    "paused": "Schedule paused.", "resumed": "Schedule resumed.",
    "cancelled": "Cancellation processed.", "retry": "Recovery request processed.",
    "email": "Test email notice requested.",
    "invalid": "The action could not be completed. Check the parameters or current report status.",
}


def _url(**params):
    return reverse("internal_ops:reporting") + "?" + urlencode(params)


def _enabled():
    return bool(getattr(settings, "LUMISPIXEL_ISOLATED_TEST_SETTINGS", False))


def _date(value):
    if len(value) != 10 or date.fromisoformat(value).isoformat() != value:
        raise ValueError
    return datetime.combine(date.fromisoformat(value), time.min, tzinfo=utc.utc)


def _period(params, key):
    if "start" in params or "end" in params:
        return window(Period(_date(params.get("start", "")), _date(params.get("end", "")) + timedelta(days=1)))
    return default_period("EX02" if key == "IR05" else key)


def _number_text(value):
    """Presentation only: group digits and trim insignificant zeroes without rounding."""
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    if not number.is_finite():
        return value
    text = format(number, ",f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _display(row):
    # Batch E's minimized projection already removes suppressed coverage, values and IDs.
    value, state, unit, currency = row[5:9]
    if state in ("suppressed", "unavailable") or value == "":
        return "—"
    value = _number_text(value)
    if currency:
        # Keep cents visible without rounding higher precision evidence.
        whole, dot, fraction = value.partition(".")
        value = whole + "." + fraction.ljust(2, "0")
        return f"{currency} {value}"
    if unit == "percent":
        return f"{value}%"
    return f"{value} {unit}" if unit not in ("", "count") else value


def _observation(row):
    return {"display": _display(row), "state": row[6], "variant": STATES[row[6]],
            "coverage": f"{row[10]}/{row[11]}" if row[10] and row[11] else "",
            "observed": row[9], "source": row[13], "version": row[14], "method": row[15]}


def _chart_plot(points):
    """Scale only measured values. Zero is a real baseline; gaps have no height.
    
    The plot contains normalized positions and axis labels only, not raw source
    evidence or suppressed observations. Exact displayed values stay in the table.
    """
    values = [p["number"] for p in points if p["number"] is not None]
    if not values:
        return None
    low, high = min(0, min(values)), max(0, max(values))
    span = high - low
    # Four to six readable grid lines; an all-zero series still has a scale.
    target = Decimal(span) / 4 if span else Decimal(1)
    magnitude = Decimal(1).scaleb(target.adjusted())
    step = next(magnitude * n for n in (1, 2, 5, 10) if magnitude * n >= target)
    bottom = (Decimal(low) / step).to_integral_value(rounding=ROUND_FLOOR) * step
    top = (Decimal(high) / step).to_integral_value(rounding=ROUND_CEILING) * step
    if bottom == top:
        top = bottom + step
    extent = top - bottom

    def ratio(number):
        return float((number - bottom) / extent)

    ticks = [{"position": ratio(bottom + i * step), "label": _number_text(str(bottom + i * step))}
             for i in range(int(extent / step) + 1)]
    return {"ticks": ticks, "zero": ratio(Decimal(0)),
            "points": [ratio(p["number"]) if p["number"] is not None else None for p in points],
            "zeros": [p["number"] == 0 for p in points],
            "start": points[0]["date"], "end": points[-1]["date"]}


def _presentation(report, metric_key):
    doc = snapshot(report)
    metrics, daily, supplemental = {}, {}, []
    for row in doc["rows"]:
        key, label, kind = row[:3]
        if kind == "current":
            metrics[key] = {"key": key, "label": label, "definition": row[16], "current": _observation(row),
                            "unit": row[8] or row[7]}
        elif kind == "previous":
            metrics[key]["previous"] = _observation(row)
        elif kind in ("absolute change", "relative change"):
            metrics[key]["change" if kind == "absolute change" else "relative"] = _display(row)
        elif kind == "daily":
            # Keep the validated minimized daily rows until we know which
            # chart the user will actually see. All choices remain available.
            daily.setdefault(key, []).append(row)
        else:
            supplemental.append({"label": label, "kind": kind, "definition": row[16], **_observation(row)})
    chart = None
    choices = [{"key": k, "label": metrics[k]["label"]} for k in daily]
    if daily:
        selected = metric_key if metric_key in daily else next((key for key, points in daily.items()
            if any(row[5] and row[6] == "measured" for row in points)), next(iter(daily)))
        points = [{"date": row[3][:10], **_observation(row),
                   "number": Decimal(row[5]) if row[5] and row[6] == "measured" else None}
                  for row in daily[selected]]
        values = [p["number"] for p in points if p["number"] is not None]
        plot = _chart_plot(points)
        chart = {"key": selected, "label": metrics[selected]["label"], "points": points,
                 "visual": plot is not None, "plot": plot, "choices": choices,
                 "unit": metrics[selected]["unit"], "measured": len(values)}
    return {"metrics": list(metrics.values()), "headline": list(metrics.values())[:4],
            "supplemental": supplemental, "chart": chart, "scope": doc["scope"],
            "prior_start": doc["previous_start"][:10], "prior_end": doc["previous_end"][:10],
            "prior_end_inclusive": (date.fromisoformat(doc["previous_end"][:10]) - timedelta(days=1)).isoformat()
                         if doc["previous_end"] else ""}


def _groups(definitions, domain="", query=""):
    return [{"key": key, "label": label, "icon": DOMAIN_ICONS[key], "reports": rows} for key, label in DOMAINS
            if (not domain or domain == key) and (rows := [
                d for d in definitions if d.domain == key and
                (not query or query.casefold() in (d.key + " " + d.title).casefold())])]


def _records(actor, definitions, *, cursor=None):
    rows = library(actor, limit=21, before=cursor)
    titles = {d.key: d.title for d in definitions}
    now = timezone.now()
    for row in rows:
        row["title"] = titles[row["report_key"]]
        row["ready"] = (row["attempt_state"] == "succeeded" and row["artifact__expires_at"] is not None
                        and row["artifact__expires_at"] > now and row["artifact__purged_at"] is None)
        row["state"] = ("cancelled" if row["status"] == "cancelled" else
                        ("ready" if row["ready"] else "expired") if row["attempt_state"] == "succeeded"
                        else row["attempt_state"] or "queued")
        row["variant"] = {"ready":"success","failed":"danger","running":"warning","queued":"info"}.get(row["state"],"neutral")
        row["can_cancel"] = row["state"] == "queued" and has_capability(actor, Capability.REPORTING_GENERATE)
        row["failure"] = {"render_failed":"Generation failed", "lease_expired":"Worker lease expired",
                          "access_denied":"Access or evidence no longer eligible"}.get(row["error_code"],"")
        expired_lease = row["state"] == "running" and row["attempt_started"] <= now-LEASE
        retryable_failure = (row["state"] == "failed" and row["error_code"] in RETRYABLE
                             and row["attempt_number"] < MAX_ATTEMPTS and row["attempt_finished"] is not None
                             and row["attempt_finished"] <= now-RETRY_DELAY)
        row["can_retry"] = (expired_lease or retryable_failure) and has_capability(actor, Capability.REPORTING_RECOVERY_MANAGE)
        if expired_lease:
            row["failure"] = "Worker lease expired"
    return rows


@internal_capability_required(Capability.REPORTING_READ)
@require_GET
def workspace(request):
    actor = _identity(request.user, Capability.REPORTING_READ)
    definitions = catalog(actor)
    allowed = {d.key: d for d in definitions}
    tab = request.GET.get("tab", "overview")
    if tab not in dict((k, label) for k, label, _ in TABS):
        raise Http404
    enabled = _enabled()
    can_export = has_capability(actor, Capability.REPORTING_EXPORT)
    can_generate = enabled and can_export and has_capability(actor, Capability.REPORTING_GENERATE)
    can_schedule = enabled and has_capability(actor, Capability.REPORTING_SCHEDULE_MANAGE)
    ctx = {"active_nav": "reporting", "tab": tab, "tabs": TABS, "enabled": enabled,
           "can_export": can_export, "can_schedule": can_schedule,
           "can_email": enabled and can_export and _isolated_email() and has_capability(actor, Capability.REPORTING_DISTRIBUTION_MANAGE),
           "groups": _groups(definitions), "domains": DOMAINS}
    status = 200
    if tab in ("overview", "catalog"):
        key = request.GET.get("report", "")
        if tab == "overview":
            key = key or ("EX01" if "EX01" in allowed else next((d.key for d in definitions if d.domain == "executive"), ""))
        if key:
            if key not in allowed or (tab == "overview" and allowed[key].domain != "executive"):
                raise Http404
            definition = allowed[key]
            currency = request.GET.get("currency", "USD" if definition.currency_required else "")
            fallback = _period({}, key)
            ctx.update(definition=definition, currency=currency, currencies=sorted(SUPPORTED_CURRENCIES),
                       form_start=fallback.start.date().isoformat(),
                       form_end=(fallback.end-timedelta(days=1)).date().isoformat())
            try:
                period = _period(request.GET, key)
                report = preview(actor, key, period, currency=currency)
                ctx.update(_presentation(report, request.GET.get("metric")),
                           source_module=report_source_link(request.internal_module_access, definition),
                           form_start=period.start.date().isoformat(),
                           form_end=(period.end-timedelta(days=1)).date().isoformat(),
                           show_generation=can_generate and bool(definition.formats), show_schedule=can_generate and can_schedule and bool(definition.formats),
                           generation_token=uuid4(), schedule_token=uuid4(), preview_ready=True)
            except (ValidationError, ValueError, OverflowError):
                ctx["error"] = "Choose a valid completed UTC period of up to 92 days and an authorized currency."
                status = 400
        else:
            query, domain = request.GET.get("q", "")[:100], request.GET.get("domain", "")
            ctx.update(groups=_groups(definitions,domain,query), query=query, domain=domain)
    elif enabled and tab == "library":
        cursor = None
        if "before" in request.GET:
            try:
                stamp, pk = request.GET["before"].split("|", 1)
                cursor = (datetime.fromisoformat(stamp), UUID(pk))
                if not timezone.is_aware(cursor[0]):
                    raise ValueError
            except (ValueError, OverflowError):
                raise Http404 from None
        rows = _records(actor, definitions, cursor=cursor)
        ctx["records"] = rows[:20]
        if len(rows) > 20:
            last = rows[19]
            ctx["next_url"] = _url(tab=tab,before=f'{last["created_at"].isoformat()}|{last["pk"]}')
    elif enabled and tab == "activity":
        titles = {d.key:d.title for d in definitions}
        rows = attempt_history(actor)
        for row in rows:
            row["title"] = titles[row["request__report_key"]]
            row["failure"] = {"render_failed":"Generation failed", "lease_expired":"Worker lease expired",
                              "access_denied":"Access or evidence no longer eligible"}.get(row["error_code"],"")
        ctx["attempts"] = rows
    elif enabled and tab == "schedules" and can_schedule:
        titles = {d.key:d.title for d in definitions}
        rows = list_schedules(actor,limit=50)
        for row in rows:
            row["title"] = titles[row["report_key"]]
        ctx["schedules"] = rows
    return render(request, "internal_ops/reporting/workspace.html", ctx, status=status)


@internal_capability_required(Capability.REPORTING_READ)
@require_POST
def action(request):
    if not _enabled():
        raise PermissionDenied
    actor = _identity(request.user, Capability.REPORTING_READ)
    p = request.POST
    name = p.get("action")
    tab = "schedules" if name in ("schedule","pause","resume") else "library"
    try:
        if name in ("generate", "schedule"):
            key = p.get("report", "")
            authorize_report(actor,key,Capability.REPORTING_EXPORT)
            authorize_report(actor,key,Capability.REPORTING_GENERATE)
            params = {"token":UUID(p.get("token","")), "format":p.get("format",""), "currency":p.get("currency","")}
            if name == "generate":
                if "start" not in p or "end" not in p:
                    raise ValidationError("Missing period.")
                request_report(actor,key,_period(p,key),**params)
                notice = "requested"
            else:
                create_schedule(actor,key,cadence=p.get("cadence",""),**params)
                notice = "scheduled"
        elif name in ("pause","resume","retry","cancel","email"):
            pk = UUID(p.get("id",""))
            handlers = {"pause":(pause_schedule,"paused"),"resume":(resume_schedule,"resumed"),
                        "retry":(request_retry,"retry"),"cancel":(cancel_request,"cancelled"),
                        "email":(queue_report_email,"email")}
            handler, notice = handlers[name]
            handler(actor,pk)
        else:
            raise Http404
    except (ValidationError, ValueError, OverflowError):
        notice = "invalid"
    messages.add_message(request, messages.ERROR if notice == "invalid" else messages.SUCCESS, NOTICES[notice])
    return redirect(_url(tab=tab))
