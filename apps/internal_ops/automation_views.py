from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.automation.models import AutomationJob
from apps.automation.recovery import retry_failed
from .access import Capability
from .decorators import internal_capability_required
from .pagination import window
from .automation_workspace import workspace, execution_context, evidence_context, trends


@internal_capability_required(Capability.AUTOMATION_READ)
@require_GET
def automation_center(request):
    context = workspace(request, "automation")
    context.update(execution_context(request, context["section"]))
    return render(request, "internal_ops/automation/center.html", context)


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
    selected = request.GET.get("status", "")
    if selected == "terminal":
        rows = rows.filter(status__in=("dead", "failed"))
    elif selected in ("uncertain", "dead", "failed"):
        rows = rows.filter(status=selected)
    else:
        selected = ""
    return render(request, "internal_ops/automation/email_exceptions.html", {
        **workspace(request, "exceptions"), "selected_status": selected,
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
    from django.utils import timezone
    from apps.automation.email_monitoring import PERIODS, FILTERS, delivery_rows, filtered_rows, email_snapshot
    from apps.notifications.models import EmailAttempt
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
    context = workspace(request, "email")
    context.update(days=days, periods=PERIODS)
    if context["section"] == "trends":
        context.update(trends(request, "email"))
        return render(request, "internal_ops/automation/email_operations.html", context)
    if context["section"] == "evidence":
        context.update(evidence_context(request, days, now))
        return render(request, "internal_ops/automation/email_operations.html", context)
    metrics, events, _, backlog = email_snapshot(days, now)
    from apps.automation.email_health import persisted_reconciliation_health
    rows = filtered_rows(delivery_rows(days, now), status).only("pk", "status", "created_at",
        "lifecycle_kind", "attempt_count", "sent_at").order_by("-created_at", "-pk")
    query = request.GET.get("q", "").strip()[:80]
    if query:
        rows = rows.filter(pk=int(query)) if query.isascii() and query.isdecimal() and len(query) <= 18 else rows.none()
    return render(request, "internal_ops/automation/email_operations.html", {
        **context,
        "selected_status": status, "filters": FILTERS,
        "filter_labels": [(k, k.replace("_", " ").capitalize()) for k in FILTERS],
        "breakdown": [(k, k.replace("_", " ").capitalize(), metrics[k]) for k in FILTERS if k in metrics],
        "query": query, "reconciliation_health": persisted_reconciliation_health(backlog, now),
        "metrics": metrics, "events": events, "backlog": backlog,
        "deliveries": Paginator(rows.prefetch_related(Prefetch("attempt_history",
            queryset=EmailAttempt.objects.order_by("-number").only("number", "delivery_id", "started_at",
                "transport", "outcome", "error_code")[:3], to_attr="preview_attempts")), 50).get_page(request.GET.get("page")),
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
        **workspace(request, "detail"),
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
