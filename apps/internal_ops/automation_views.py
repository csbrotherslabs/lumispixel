from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.automation.models import AutomationJob
from apps.automation.monitoring import snapshot
from apps.automation.recovery import retry_failed
from .access import Capability
from .decorators import internal_capability_required
from .pagination import window


@internal_capability_required(Capability.AUTOMATION_READ)
@require_GET
def automation_center(request):
    from apps.dashboard.financial_automation import financial_metrics
    from .models import SupportNotificationEvent
    from .support_notification_events import snapshot as support_snapshot
    jobs = AutomationJob.objects.order_by("-created_at", "-pk")
    status = request.GET.get("status", "")
    if status in AutomationJob.Status.values:
        jobs = jobs.filter(status=status)
    return render(request, "internal_ops/automation/center.html", {
        "employee": request.employee_profile, "is_internal_superuser": True,
        "financial_metrics": financial_metrics(), "support_metrics": support_snapshot(),
        "support_failures": SupportNotificationEvent.objects.filter(status="failed").select_related("ticket").order_by("-created_at", "-pk")[:50], "metrics": snapshot(), "jobs": Paginator(jobs, 50).get_page(request.GET.get("page")),
        "statuses": AutomationJob.Status.choices, "selected_status": status,
    })


@internal_capability_required(Capability.AUTOMATION_RETRY)
@require_POST
def automation_retry(request, job_id):
    get_object_or_404(AutomationJob, pk=job_id)
    try:
        retry_failed(job_id=job_id, user=request.user, reason=request.POST.get("reason"))
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, "Automation queued for retry.")
    return redirect("internal_ops:automation_center")


@internal_capability_required(Capability.EMAIL_READ)
@require_GET
def email_exceptions(request):
    from apps.notifications.models import EmailDelivery
    rows = EmailDelivery.objects.filter(status__in=["uncertain", "dead", "failed"]).only(
        "pk", "status", "attempt_count", "last_attempt_at", "last_error", "created_at").order_by("-created_at", "-pk")
    return render(request, "internal_ops/automation/email_exceptions.html", {
        "employee": request.employee_profile, "is_internal_superuser": True,
        "deliveries": Paginator(rows, 50).get_page(request.GET.get("page")),
    })


@internal_capability_required(Capability.EMAIL_MANAGE)
@require_POST
def email_resolve(request, delivery_id):
    from apps.notifications.models import EmailDelivery
    from apps.automation.email_recovery import resolve_email
    get_object_or_404(EmailDelivery, pk=delivery_id)
    try:
        resolve_email(delivery_id=delivery_id, user=request.user,
                      outcome=request.POST.get("outcome"), evidence=request.POST.get("evidence"))
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, "Verified outcome recorded. No email was sent.")
    return redirect("internal_ops:email_exceptions")


@internal_capability_required(Capability.EMAIL_READ)
@require_GET
def email_operations(request):
    from datetime import timedelta
    from django.utils import timezone
    from apps.automation.email_monitoring import PERIODS, FILTERS, delivery_rows, filtered_rows, email_snapshot
    from apps.notifications.models import BrevoEmailEvent, EmailAttempt
    from django.db.models import Prefetch
    try:
        days = int(request.GET.get("days", 7))
    except (TypeError, ValueError):
        days = 7
    if days not in PERIODS:
        days = 7
    status = request.GET.get("status", "all")
    if status not in FILTERS:
        status = "all"
    now = timezone.now()
    metrics, events, event_types, backlog = email_snapshot(days, now)
    from apps.automation.email_health import persisted_reconciliation_health
    rows = filtered_rows(delivery_rows(days, now), status).only("pk", "status", "created_at",
        "lifecycle_kind", "attempt_count", "sent_at").order_by("-created_at", "-pk")
    query = request.GET.get("q", "").strip()[:80]
    if query:
        rows = rows.filter(pk=int(query)) if query.isascii() and query.isdecimal() and len(query) <= 18 else rows.none()
    from django.db.models import Count, Q
    from django.db.models.functions import TruncDate
    daily = list(delivery_rows(days, now).annotate(day=TruncDate("created_at")).values("day").annotate(total=Count("pk"), delivered=Count("pk", filter=Q(has_delivery=True))).order_by("day"))
    peak = max((item["total"] for item in daily), default=1)
    for item in daily:
        item["total_pct"] = round(100 * item["total"] / peak)
        item["delivered_pct"] = round(100 * item["delivered"] / peak)
    from apps.notifications.business_reconciliation import snapshot as business_snapshot
    from apps.notifications.intents import missing_intents
    intents = missing_intents()
    return render(request, "internal_ops/automation/email_operations.html", {
        "missing_intents": intents.order_by("created_at", "pk")[:25],
        "missing_intent_count": intents.count(),
        "business_missing": business_snapshot(),
        "employee": request.employee_profile, "is_internal_superuser": True,
        "days": days, "periods": PERIODS, "selected_status": status, "filters": FILTERS,
        "query": query, "daily": daily, "reconciliation_health": persisted_reconciliation_health(backlog, now),
        "metrics": metrics, "events": events, "event_types": event_types, "backlog": backlog,
        "deliveries": Paginator(rows.prefetch_related(Prefetch("attempt_history",
            queryset=EmailAttempt.objects.order_by("-number")[:3], to_attr="preview_attempts")), 50).get_page(request.GET.get("page")),
        "recent_events": BrevoEmailEvent.objects.filter(received_at__gte=now-timedelta(days=days), received_at__lte=now).order_by("-received_at", "-pk")[:25],
    })


@internal_capability_required(Capability.EMAIL_MANAGE)
@require_POST
def email_intent_cancel(request, intent_id):
    from apps.notifications.models import EmailIntent
    from apps.notifications.intents import cancel_missing_intent
    get_object_or_404(EmailIntent, pk=intent_id)
    try:
        cancel_missing_intent(intent_id=intent_id, user=request.user, reason=request.POST.get("reason"))
    except ValidationError as exc:
        messages.error(request, "; ".join(exc.messages))
    else:
        messages.success(request, "Intent cancelled with audit reason. No email sent.")
    return redirect("internal_ops:email_operations")


@internal_capability_required(Capability.EMAIL_READ)
@require_GET
def email_delivery_detail(request, delivery_id):
    from apps.notifications.models import EmailDelivery
    from apps.notifications.provider_lookup import recipient_outcomes
    from apps.notifications.brevo_webhook import digest
    delivery = get_object_or_404(EmailDelivery.objects.only("pk", "status", "lifecycle_kind",
        "attempt_count", "recipients"), pk=delivery_id)
    attempts, navigation = window(request, delivery.attempt_history.all(), ("-number", "-pk"))
    current = next((a for a in attempts if a.number == delivery.attempt_count), None)
    if current is None:
        current = delivery.attempt_history.filter(number=delivery.attempt_count).first()
    outcomes = recipient_outcomes(current) if current and current.transport == "brevo" else {}
    recipients = [{"number": i, "outcome": outcomes.get(digest(address.strip().casefold()), "unknown")}
                  for i, address in enumerate(delivery.recipients, 1)]
    return render(request, "internal_ops/automation/email_delivery_detail.html", {
        "employee": request.employee_profile, "is_internal_superuser": True,
        "delivery": delivery, "attempts": attempts, "current": current, "recipients": recipients,
        "navigation": navigation,
    })


@internal_capability_required(Capability.EMAIL_MANAGE)
@require_POST
def email_reconcile_provider(request, delivery_id):
    from django.core.cache import cache
    from apps.notifications.models import EmailDelivery
    from apps.notifications.provider_lookup import fetch_evidence
    from apps.internal_ops.models import InternalAuditEvent
    delivery = get_object_or_404(EmailDelivery, pk=delivery_id)
    attempt = delivery.attempt_history.filter(number=delivery.attempt_count, transport="brevo").first()
    if not attempt or delivery.status not in ("sent", "uncertain"):
        messages.error(request, "No eligible current Brevo attempt.")
    elif not cache.add(f"email:manual-reconcile:{delivery.pk}", 1, timeout=60):
        messages.warning(request, "Please wait one minute before checking again.")
    else:
        InternalAuditEvent.objects.create(actor=getattr(request.user, "employee_profile", None),
            category=InternalAuditEvent.Category.SYSTEM, action="automation.email.provider_lookup",
            target_type="email_delivery", target_id=str(delivery.pk),
            summary="Operator requested provider evidence lookup", reason="Manual reconciliation",
            metadata={"user_id": str(request.user.pk), "attempt": attempt.number})
        try:
            count = fetch_evidence(attempt)
        except Exception:
            messages.error(request, "Provider lookup failed. No email was submitted.")
        else:
            messages.success(request, f"Matched {count} provider events. No email was submitted.")
    return redirect("internal_ops:email_delivery_detail", delivery_id=delivery.pk)


@internal_capability_required(Capability.AUTOMATION_RETRY)
@require_POST
def support_notification_retry(request, event_id):
    from .models import SupportNotificationEvent
    from .support_notification_events import retry_failed
    get_object_or_404(SupportNotificationEvent, pk=event_id)
    try:
        retry_failed(event_id, request.user, request.POST.get("reason"))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Support notification queued for recovery. No email sent directly.")
    return redirect("internal_ops:automation_center")
