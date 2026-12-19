"""Bounded reads for the internal automation workspace."""
from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from apps.automation.exceptions import transition, visible
from apps.automation.models import AutomationJob, OperationalException
from apps.automation.monitoring import snapshot
from apps.automation.reconciliation_health import latest
from .access import Capability
from .automation_intelligence import history, PERIODS
from .decorators import internal_capability_required
from .pagination import window

SECTIONS = {
    "automation": (("overview", "Overview"), ("jobs", "Platform jobs"), ("workflows", "Workflows"), ("findings", "Findings"),
                   ("support", "Support"), ("finance", "Financial"), ("trends", "Trends")),
    "email": (("activity", "Delivery activity"), ("evidence", "Reconciliation"), ("trends", "Trends")),
}


def workspace(request, area):
    tabs = SECTIONS.get(area, ())
    selected = request.GET.get("section")
    if area == "automation" and selected is None and any(k in request.GET for k in ("status", "q", "cursor", "page")):
        selected = "jobs"  # Preserve earlier bookmarked job filters.
    if selected not in dict(tabs):
        selected = tabs[0][0] if tabs else ""
    return {"area": area, "tabs": tabs, "section": selected,
            "employee": request.employee_profile, "is_internal_superuser": request.user.is_superuser}


def execution_context(request, section):
    if section == "overview":
        from .automation_overview import overview
        return {"overview": overview(request)}
    if section == "trends":
        return trends(request, "automation")
    if section == "finance":
        from apps.dashboard.financial_automation import financial_metrics
        metrics = financial_metrics()
        labels = {k: k.replace("_", " ").capitalize() for k in metrics}
        return {"financial_metrics": {labels[k]: v for k, v in metrics.items()},
                "financial_groups": [
                    {"label": "Invoices & payments", "metrics": [(labels[k], metrics[k]) for k in
                        ("upcoming_payments", "late_payments", "invoices_issued", "payments_processed")]},
                    {"label": "Email submissions", "metrics": [(labels[k], metrics[k]) for k in
                        ("invoices_sent", "receipts_sent", "failed_financial_emails")]},
                ]}
    if section == "support":
        from .models import SupportNotificationEvent
        from .support_notification_events import snapshot as support_snapshot
        rows, nav = window(request, SupportNotificationEvent.objects.filter(status="failed").select_related("ticket"),
                           ("-created_at", "-pk"))
        return {"support_metrics": support_snapshot(), "support_failures": rows, "navigation": nav}
    status = request.GET.get("status", "")
    if section == "findings":
        statuses = (("active", "Active"), ("all", "All statuses"), *OperationalException.Status.choices)
        finding = request.GET.get("finding", "")
        status = status if status in dict(statuses) else ("all" if finding else "active")
        qs = visible(request.user)
        if status == "active":
            qs = qs.exclude(status="resolved")
        elif status != "all":
            qs = qs.filter(status=status)
        if finding:
            qs = qs.filter(pk=int(finding)) if finding.isascii() and finding.isdecimal() and len(finding) <= 18 else qs.none()
        rows, nav = window(request, qs, ("-first_seen_at", "-pk"))
        for row in rows:
            if row.source == "email_delivery" and row.source_id.isascii() and row.source_id.isdecimal() and len(row.source_id)<=19:
                row.delivery_pk = int(row.source_id) if int(row.source_id) < 2**63 else None
            row.display_code = row.code.replace("_", " ").capitalize()
        return {"findings": rows, "navigation": nav, "statuses": statuses,
                "selected_status": status, "finding_filter": finding, "heartbeat": latest("exceptions")}
    workflow = section == "workflows"
    if workflow:
        from apps.workflows.models import AutomationExecution
        model, stamp = AutomationExecution, "queued_at"
        qs = model.objects.only("trigger", "status", "queued_at", "attempts", "max_attempts",
                                "photographer_id", "available_at").annotate(
            ambiguous=Q(status="failed", error="LegacyExecutionOutcomeUnknown"))
    else:
        model, stamp = AutomationJob, "created_at"
        qs = model.objects.annotate(ambiguous=Q(status="failed", error_code="LegacyExecutionOutcomeUnknown"))
    if status in model.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    query = request.GET.get("q", "").strip()[:80]
    if query:
        qs = qs.filter(pk=int(query)) if query.isascii() and query.isdecimal() and len(query)<=18 else qs.none()
    rows, nav = window(request, qs, ("-"+stamp, "-pk"))
    data = {"jobs": rows, "navigation": nav, "statuses": model.Status.choices,
            "selected_status": status, "query": query}
    if not workflow:
        data.update(metrics=snapshot(), heartbeat=latest("exceptions"))
    return data


def evidence_context(request, days, now):
    from apps.notifications.business_reconciliation import snapshot as business_snapshot
    from apps.notifications.intents import missing_intents
    from apps.notifications.models import BrevoEmailEvent, EmailRecipientSuppression
    events = BrevoEmailEvent.objects.filter(received_at__gte=now-timedelta(days=days), received_at__lte=now)
    intents = missing_intents(now)
    rows, nav = window(request, intents, ("created_at", "pk"), size=25)
    return {"missing_intents": rows, "navigation": nav, "missing_intent_count": intents.count(),
            "business_missing": business_snapshot(),
            "suppressions": EmailRecipientSuppression.objects.filter(active=True).count(),
            "events": events.aggregate(total=Count("pk"), unmatched=Count("pk", filter=Q(delivery_id__isnull=True))),
            "event_types": events.values("event").annotate(total=Count("pk")).order_by("event"),
            "recent_events": events.order_by("-received_at", "-pk").only("received_at", "event", "delivery_id")[:25]}


def trends(request, domain):
    raw = request.GET.get("days")
    days = int(raw) if raw in ("7", "30", "90") else 7
    report = history(request.user, domain, days)
    choices = {key: metric["label"] for key, metric in report["metrics"].items()}
    default = "automation.platform_attempt_ends" if domain == "automation" else "email.delivery_rate"
    key = request.GET.get("metric", default)
    if key not in choices:
        key = default
    metric = report["metrics"][key]
    points = metric["series"]
    known = [p["value"] for p in points if p["value"] is not None]
    peak = 100 if metric["unit"] == "percent" else max(known, default=0)
    for point in points:
        point["height"] = min(100, max(1, round(100*point["value"]/peak))) if peak and point["value"] else 0
    return {"days": days, "periods": PERIODS, "choices": choices, "metric_key": key,
            "metric": metric, "last_day": points[-1]["start"], "coverage": len(known), "start": report["start"], "end": report["end"]}


@internal_capability_required(Capability.AUTOMATION_RETRY)
@require_POST
def finding_action(request, exception_id):
    # Keep the existing JSON API unchanged. Browser forms can assign only to self.
    action = request.POST.get("action")
    try:
        row = transition(exception_id=exception_id, user=request.user, action=action,
                         reason=request.POST.get("reason"), assignee_id=str(request.user.pk))
    except (OperationalException.DoesNotExist, ValidationError, ValueError, OverflowError):
        messages.error(request, "Action unavailable. Check the current finding and your reason.")
    else:
        messages.success(request, f"Finding #{row.pk} updated. {row.get_status_display()}.")
    from django.urls import reverse
    return redirect(reverse("internal_ops:automation_center")+"?section=findings")
