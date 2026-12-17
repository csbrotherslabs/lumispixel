"""Operational landing page: live stock and closed UTC flow stay separate."""
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from apps.automation.exceptions import visible
from apps.automation.models import AutomationAttempt, ExceptionScanCursor
from apps.automation.obligations import sources
from apps.automation.operational_intelligence import automation_stock, email_stock
from apps.automation.reconciliation_health import latest
from apps.workflows.models import WorkflowAttempt
from .access import Capability, has_capability
from .intelligence_contracts import Period
from .intelligence_history import load_bounded_history
from .intelligence_snapshots import _current_day
from .models import InternalAuditEvent

SOURCES = {
    "platform": "Platform jobs", "workflow": "Photographer workflows",
    "support": "Support notifications", "email_intent": "Email obligations",
    "email_delivery": "Email delivery", "business.invoice_issue": "Invoice email",
    "business.contract_signed": "Contract signatures", "business.contract_review": "Contract review",
    "business.account_verification": "Account verification",
    "business.booking_acknowledgment": "Booking acknowledgement",
    "business.studio_invitation": "Studio invitation",
    "business.professional_assignment": "Professional assignment",
}
CODES = {
    "execution_failed": "Execution failed", "execution_uncertain": "Execution outcome unknown",
    "execution_budget_exhausted": "Retry budget exhausted", "execution_overdue": "Execution overdue",
    "submission_uncertain": "Email submission uncertain", "submission_failed": "Email submission failed",
    "submission_blocked": "Email submission blocked", "submission_overdue": "Email submission overdue",
    "recipient_suppressed": "Recipient suppression", "missing_business_email": "Required email missing",
    "missing_email_intent_delivery": "Required delivery missing",
}
URGENT = ("execution_failed", "execution_uncertain", "execution_budget_exhausted",
          "submission_uncertain", "submission_failed", "submission_blocked")
RECOVERY_ACTIONS = {
    "automation.retry": "Platform retry requested",
    "automation.workflow.retry": "Workflow retry requested",
    "support.notification.retry": "Support retry requested",
    "automation.exception.retry": "Finding recovery requested",
    "automation.exception.resolve": "Finding resolution recorded",
    "automation.exception.assign": "Finding assigned",
    "automation.exception.acknowledge": "Finding acknowledged",
    "automation.email.resolve": "Email outcome recorded",
    "automation.email.intent.cancel": "Email intent cancelled",
}
HISTORY_KEYS = tuple("automation." + prefix + "_attempt_" + suffix
                     for prefix in ("platform", "workflow") for suffix in ("ends", "succeeded", "failed"))


def center_url(**params):
    return reverse("internal_ops:automation_center") + "?" + urlencode(params)


def execution_trend(user, now):
    today = _current_day(now).start
    buckets = tuple(Period(today - timedelta(days=i), today - timedelta(days=i-1))
                    for i in range(7, 0, -1))
    rows = load_bounded_history(user, HISTORY_KEYS, buckets)
    points = []
    for bucket in buckets:
        values = [rows.get((key, bucket.start, "")) for key in HISTORY_KEYS]
        point = {"day": bucket.start, "known": False, "state": "unavailable",
                 "success": None, "failed": None, "ends": None}
        if (all(row and row["value"] is not None for row in values)
                and len({row["run_id"] for row in values}) == 1
                and all(0 <= values[i+1]["value"] + values[i+2]["value"] <= values[i]["value"]
                        and values[i+1]["value"] >= 0 and values[i+2]["value"] >= 0 for i in (0, 3))):
            ends, succeeded, failed = (values[i]["value"] + values[i+3]["value"] for i in (0, 1, 2))
            point.update(known=True, ends=int(ends), success=int(succeeded), failed=int(failed),
                         state="stale" if any(row["status"] == "stale" for row in values) else "measured")
        points.append(point)
    known = [p for p in points if p["known"]]
    peak = max([1] + [max(p["success"], p["failed"]) for p in known])
    denominator = sum(p["ends"] for p in known)
    rate = (Decimal(100) * sum(p["success"] for p in known) / denominator
            if len(known) == len(points) and denominator else None)
    return {"points": points, "peak": peak, "coverage": len(known), "rate": rate,
            "stale": any(p["state"] == "stale" for p in points), "ends": denominator}


def health_state(critical, degraded, fresh):
    if critical:
        return "Critical"
    if degraded:
        return "Degraded"
    return "Healthy" if fresh else "Unavailable"


def _domain(label, icon, url, critical, degraded, fresh, active, failed, overdue, signals=(), note=""):
    return {"label": label, "icon": icon, "url": url, "state": health_state(critical, degraded, fresh),
            "active": active, "failed": failed, "overdue": overdue,
            "signals": signals, "note": note}


def _attention(findings):
    urgent = Q(code__in=URGENT, evidence="observed")
    buckets = (findings.filter(urgent, status="open"), findings.filter(urgent, status="acknowledged"),
               findings.filter(status="open").exclude(urgent), findings.filter(status="acknowledged").exclude(urgent))
    items = []
    for bucket in buckets:
        if len(items) >= 6:
            break
        items.extend(bucket.order_by("-first_seen_at", "-pk").values(
            "pk", "source", "code", "status", "evidence", "assigned_to_id")[:6-len(items)])
    for item in items:
        item.update(label=CODES.get(item["code"], "Operational finding"),
                    domain=SOURCES.get(item["source"], "Automation"),
                    priority="Urgent" if item["code"] in URGENT and item["evidence"] == "observed" else "Review",
                    unavailable=item["evidence"] == "unavailable",
                    url=center_url(section="findings", finding=item["pk"]))
    return items


def _recent(now):
    failures = []
    for model, field, section, label in ((AutomationAttempt, "job_id", "jobs", "Platform job"),
                                         (WorkflowAttempt, "execution_id", "workflows", "Workflow")):
        rows = model.objects.filter(outcome__in=("failed", "interrupted"),
            finished_at__gte=now-timedelta(days=7), finished_at__lte=now).filter(
            finished_at__gte=F("started_at")).order_by("-finished_at", "-pk").values(
                field, "number", "outcome", "finished_at")[:5]
        failures.extend({"label": label, "record": row[field], "number": row["number"],
                         "outcome": row["outcome"].capitalize(), "time": row["finished_at"],
                         "url": center_url(section=section, q=row[field])} for row in rows)
    failures.sort(key=lambda item: item["time"], reverse=True)
    audit = InternalAuditEvent.objects.filter(category__in=("system", "support"), action__in=RECOVERY_ACTIONS,
        created_at__gte=now-timedelta(days=7), created_at__lte=now).order_by("-created_at", "-pk").values(
            "action", "created_at")[:5]
    return failures[:5], [{"label": RECOVERY_ACTIONS[row["action"]], "time": row["created_at"]} for row in audit]


def overview(request):
    # Both capabilities are presently superuser-only. Enforce both before
    # touching global findings, email and audited recovery evidence.
    from django.core.exceptions import PermissionDenied
    if not has_capability(request.user, Capability.EMAIL_READ, request.employee_profile):
        raise PermissionDenied("Email operations access is required.")
    now = timezone.now()
    stock = automation_stock(now)
    worker = latest("exceptions", now)
    scan_fresh = (worker["state"] == "Healthy" and stock["exception_sources_expected"] > 0
                  and stock["exception_sources_expected"] == stock["exception_sources_complete"])
    findings = visible(request.user).filter(status__in=("open", "acknowledged"))
    active = stock["platform_pending"] + stock["platform_retry"] + stock["platform_running"]
    workflow_active = stock["workflow_pending"] + stock["workflow_retry"] + stock["workflow_running"]
    email = email_stock(now)
    email_worker = latest("email", now)
    finance_findings = findings.filter(source="business.invoice_issue").count()
    finance_configured = "business.invoice_issue" in sources()
    finance_fresh = finance_configured and scan_fresh and ExceptionScanCursor.objects.filter(
        source="business.invoice_issue", last_completed_at__gte=now-timedelta(hours=1),
        last_completed_at__lte=now).exists()
    domains = [
        _domain("Platform jobs", "gear", center_url(section="jobs"), stock["failed"] + stock["platform_stale"],
                stock["overdue"], scan_fresh, active, stock["failed"], stock["overdue"],
                [("Stale claims", stock["platform_stale"])]),
        _domain("Photographer workflows", "diagram-3", center_url(section="workflows"),
                stock["workflow_failed"] + stock["workflow_stale"], stock["workflow_uncertain"] + stock["workflow_overdue"],
                scan_fresh, workflow_active, stock["workflow_failed"], stock["workflow_overdue"],
                [("Unknown outcomes", stock["workflow_uncertain"]), ("Stale claims", stock["workflow_stale"])]),
        _domain("Support notifications", "headset", center_url(section="support"), stock["support_failed"],
                stock["support_overdue"], scan_fresh, stock["support_pending"] + stock["support_retry"],
                stock["support_failed"], stock["support_overdue"]),
        _domain("Financial automation", "receipt", center_url(section="finance"), False,
                bool(finance_findings), finance_fresh, None, None, None,
                [("Invoice email findings", finance_findings)],
                "Invoice discovery only" if finance_configured else "Discovery not configured"),
        _domain("Email operations", "envelope", reverse("internal_ops:email_operations"),
                email["dead"] + email["blocked"] or email_worker["state"] == "Failed",
                email["uncertain"] + email["overdue"] + email["missing_intents"] or email_worker["state"] == "Degraded",
                email_worker["state"] == "Healthy",
                email["queued"] + email["sending"] + email["retrying"], email["dead"], email["overdue"],
                [("Uncertain", email["uncertain"]), ("Blocked", email["blocked"]), ("Missing intents", email["missing_intents"])]),
    ]
    critical = worker["state"] == "Failed" or any(d["state"] == "Critical" for d in domains)
    degraded = (stock["exceptions_active"] or worker["state"] == "Degraded"
                or any(d["state"] == "Degraded" for d in domains))
    health = health_state(critical, degraded, scan_fresh and all(d["state"] == "Healthy" for d in domains))
    recent_failures, recovery = _recent(now)
    affected = [d["label"] for d in domains if d["state"] == health and health in ("Critical", "Degraded")]
    if worker["state"] == "Failed" or (health == "Degraded" and worker["state"] == "Degraded"):
        affected.append("Discovery worker")
    return {"observed_at": now, "health": health, "health_note": {
                "Critical": "Recorded failures or blocked operations need review.",
                "Degraded": "Open findings or execution delays need review.",
                "Unavailable": "Fresh evidence is incomplete. Check reconciliation coverage.",
                "Healthy": "No current blockers detected in the monitored domains.",
            }[health],
            "affected": affected, "worker": worker, "email_worker": email_worker, "scan_complete": stock["exception_sources_complete"],
            "scan_expected": stock["exception_sources_expected"], "trend": execution_trend(request.user, now),
            "active_jobs": active + workflow_active, "failed_jobs": stock["failed"] + stock["workflow_failed"],
            "overdue_jobs": stock["overdue"] + stock["workflow_overdue"],
            "open_findings": stock["exceptions_active"], "unassigned_findings": stock["exceptions_unassigned"],
            "unavailable_findings": stock["exceptions_unavailable"], "attention": _attention(findings),
            "domains": domains, "recent_failures": recent_failures, "recovery": recovery}
