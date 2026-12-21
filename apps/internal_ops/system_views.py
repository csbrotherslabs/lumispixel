from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.http import Http404
from .system_presentation import workspace, decorate_checks, evidence_groups, overview_metrics, WORKERS, worker_summary
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .access import Capability, can_manage_system_alert, can_view_system, has_capability
from .record_permissions import visible_system_alerts
from .safe_diagnostics import project_alert
from .pagination import window
from .decorators import internal_employee_required
from .models import InternalAuditEvent, SystemAlert, MonitoringRun
from .monitoring_engine import latest_checks, request_run


def _actor(request):
    return getattr(request, "employee_profile", None)


@internal_employee_required
@require_http_methods(["GET", "POST"])
def system_monitor(request):
    actor = _actor(request)
    if not can_view_system(request.user, actor):
        raise PermissionDenied("System monitor access is required.")
    can_run_checks = has_capability(request.user, Capability.SYSTEM_RUN_CHECKS, actor)
    if request.method == "POST":
        from .incident_engine import fresh_identity
        user,actor = fresh_identity(request.user)
        if not has_capability(user,Capability.SYSTEM_RUN_CHECKS,actor):
            raise PermissionDenied("System check access is required.")
        if request.POST.get("action") != "run_checks":
            messages.error(request, "Unsupported system action.")
            return redirect("internal_ops:system")
        with transaction.atomic():
            run = request_run("manual")
            InternalAuditEvent.objects.create(
                actor=actor,
                category=InternalAuditEvent.Category.SYSTEM,
                action="internal.system.checks.request",
                target_type="system_monitor",
                summary="Requested background system monitoring checks",
                metadata={"run_key": run.pk, "superuser": request.user.is_superuser},
            )
        messages.success(request, "System check request recorded or coalesced with an existing request. Background monitoring processes queued requests.")
        return redirect("internal_ops:system")

    section = request.GET.get("section", "overview")
    context = workspace(request.user, actor, section)
    allowed = {row["key"] for row in context["system_navigation"]}
    if section not in allowed or section == "reliability":
        raise Http404("System section not found")
    checks = decorate_checks(latest_checks(request.user, actor)) if section != "alerts" else []
    context.update(employee=actor, is_internal_superuser=request.user.is_superuser,
        can_run_checks=can_run_checks, checks=checks)
    if section in ("infrastructure", "workers", "evidence"):
        if section == "workers":
            context["worker_metrics"] = worker_summary(checks)
        context["evidence_groups"] = evidence_groups(checks if section == "evidence" else [
            c for c in checks if (c["key"] in WORKERS) == (section == "workers")])
        return render(request, "internal_ops/system/monitor.html", context)
    alerts = visible_system_alerts(request.user, actor)
    active = ~Q(status=SystemAlert.Status.RESOLVED)
    totals = alerts.filter(active).aggregate(open_count=Count("pk"),
        critical_count=Count("pk", filter=Q(severity=SystemAlert.Severity.CRITICAL)),
        warning_count=Count("pk", filter=Q(severity=SystemAlert.Severity.WARNING)))
    if section == "overview" and context["platform_access"]:
        alerts = alerts.exclude(status="resolved")
    visible_alerts, navigation = window(request, alerts, ("-last_seen_at", "-pk"), size=5 if section == "overview" and context["platform_access"] else 50)
    from .incident_policies import POLICIES
    for alert in visible_alerts:
        alert.can_manage = alert.key not in POLICIES and can_manage_system_alert(request.user, alert, actor)
    context.update({
        "employee": actor,
        "is_internal_superuser": request.user.is_superuser,
        "alerts": [project_alert(alert) for alert in visible_alerts], "navigation": navigation,
        "can_run_checks": can_run_checks,
        "can_view_incidents": has_capability(request.user, Capability.SYSTEM_INCIDENT_READ, actor),
        "summary_metrics": overview_metrics(checks, totals),
        "critical_checks": [c for c in checks if c["critical"]],
        "latest_monitoring_run": (MonitoringRun.objects.exclude(kind="external").order_by("-requested_at", "-pk").values("status", "requested_at", "finished_at").first() if can_run_checks else None),
        **totals,
    })
    return render(request, "internal_ops/system/monitor.html", context)


@internal_employee_required
@require_http_methods(["POST"])
@transaction.atomic
def system_alert_action(request, alert_id):
    from .incident_engine import fresh_identity
    user,actor = fresh_identity(request.user)
    if not can_view_system(user, actor):
        raise PermissionDenied("System monitor access is required.")
    alert = get_object_or_404(visible_system_alerts(user, actor).select_for_update(), pk=alert_id)
    user,actor = fresh_identity(user)
    if not can_manage_system_alert(user, alert, actor):
        raise PermissionDenied("Alert action access is required.")
    from .incident_policies import POLICIES
    if alert.key in POLICIES:
        messages.error(request, "Manage governed infrastructure alerts through the incident lifecycle.")
        return redirect("internal_ops:system_incidents")
    action = request.POST.get("action")
    now = timezone.now()

    if action == "acknowledge" and alert.status != SystemAlert.Status.RESOLVED:
        alert.status = SystemAlert.Status.ACKNOWLEDGED
        alert.acknowledged_at = now
        alert.acknowledged_by = actor
        alert.save(update_fields=["status", "acknowledged_at", "acknowledged_by", "last_seen_at"])
        verb = "Acknowledged"
    elif action == "resolve":
        alert.status = SystemAlert.Status.RESOLVED
        alert.resolved_at = now
        alert.resolved_by = actor
        alert.save(update_fields=["status", "resolved_at", "resolved_by", "last_seen_at"])
        verb = "Resolved"
    elif action == "reopen":
        alert.status = SystemAlert.Status.OPEN
        alert.resolved_at = None
        alert.resolved_by = None
        alert.save(update_fields=["status", "resolved_at", "resolved_by", "last_seen_at"])
        verb = "Reopened"
    else:
        messages.error(request, "Unsupported alert action.")
        return redirect("internal_ops:system")

    InternalAuditEvent.objects.create(
        actor=actor,
        category=InternalAuditEvent.Category.SYSTEM,
        action=f"internal.system.alert.{action}",
        target_type="system_alert",
        target_id=str(alert.pk),
        summary=f"{verb} system alert {alert.key}",
        metadata={"alert_key": alert.key, "severity": alert.severity, "superuser": request.user.is_superuser},
    )
    messages.success(request, f"{verb} system alert.")
    return redirect("internal_ops:system")
