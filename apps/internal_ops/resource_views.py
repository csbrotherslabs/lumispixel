from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import CharField, Count, DecimalField, Q, Sum, Value
from django.db.models.functions import Cast, Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from apps.accounts.models import PhotographerProfile
from apps.ai_engine.models import AIJob
from apps.billing.models import AIUsageTransaction, Plan, PlanAllowance, Subscription
from apps.galleries.models import Gallery
from apps.dashboard.tenant_integrity import consistent

from .access import Capability
from .pagination import window
from .approval_permissions import visible_approvals, can_open_resource_control, can_execute_resource
from .decorators import internal_capability_required, internal_employee_required
from .data_projection import job_display, ledger_display, read_ai_balance, read_ai_balances, workspace_label
from .governance import actor_for_request, create_approval
from .models import ApprovalRequest, Department, InternalAuditEvent
from .resource_operations import execute_ai_credit_grant, execute_plan_override


GIB = 1024 ** 3


def _format_bytes(value):
    value = int(value or 0)
    if value >= 1024 ** 4:
        return f"{value / 1024 ** 4:.1f} TB"
    if value >= GIB:
        return f"{value / GIB:.1f} GB"
    if value >= 1024 ** 2:
        return f"{value / 1024 ** 2:.1f} MB"
    if value >= 1024:
        return f"{value / 1024:.1f} KB"
    return f"{value} B"


def _base_context(request, nav):
    return {
        "employee": actor_for_request(request),
        "is_internal_superuser": request.user.is_superuser,
        "active_nav": nav,
    }


def _workspace_profiles(query=""):
    profiles = PhotographerProfile.objects.all()
    if query:
        profiles = profiles.annotate(_search_id=Cast("pk", CharField())).filter(_search_id__icontains=query)
    return profiles


def _photographer_rows(query="", limit=100, *, purpose, ids=None):
    if purpose not in {"ai", "storage"}:
        raise ValueError("Unknown operational projection.")
    if ids is None:
        ids = list(_workspace_profiles(query).order_by("pk").values_list("pk", flat=True)[:limit])
    subscriptions = {sub.photographer_id: sub for sub in
        Subscription.objects.filter(photographer_id__in=ids).select_related("plan")}
    balances = read_ai_balances(ids) if purpose == "ai" else {}
    storage_by_id, allowances = {}, {}
    if purpose == "storage":
        storage_by_id = {row["photographer_id"]: row["total"] for row in
            consistent(Gallery.objects.filter(photographer_id__in=ids)).order_by()
            .values("photographer_id").annotate(total=Sum("storage_used"))}
        allowances = {row.plan_id: row for row in PlanAllowance.objects.filter(
            plan_id__in={sub.plan_id for sub in subscriptions.values()}, key="storage_bytes")}
    rows = []
    for pk in ids:
        subscription = subscriptions.get(pk)
        row = {"workspace_id": pk, "workspace": workspace_label(pk),
               "plan_name": subscription.plan.name if subscription else "Not provisioned"}
        if purpose == "ai":
            row["ai"] = balances.get(pk)
        else:
            storage = storage_by_id.get(pk, 0) or 0
            allowance = allowances.get(subscription.plan_id) if subscription else None
            limit_bytes = int(allowance.value or 0) if allowance and allowance.limit_type == PlanAllowance.LimitType.NUMERIC else None
            row.update(storage_bytes=int(storage), storage_display=_format_bytes(storage),
                storage_limit_display=_format_bytes(limit_bytes) if limit_bytes is not None else
                    (allowance.get_limit_type_display() if allowance else "Not configured"),
                storage_percent=round((Decimal(storage) / Decimal(limit_bytes)) * 100) if limit_bytes else None)
        rows.append(row)
    return rows


@internal_capability_required(Capability.AI_READ)
def ai_operations(request):
    q = request.GET.get("q", "").strip()
    jobs = AIJob.objects.all()
    if q:
        jobs = jobs.annotate(_workspace=Cast("photographer_id", CharField()), _gallery=Cast("gallery_id", CharField())).filter(
            Q(_workspace__icontains=q) | Q(_gallery__icontains=q) | Q(task_type__icontains=q) | Q(status__icontains=q))
    counts = AIJob.objects.aggregate(**{f"{status}_count": Count("pk", filter=Q(status=status))
        for status in (AIJob.Status.QUEUED, AIJob.Status.RUNNING, AIJob.Status.FAILED, AIJob.Status.COMPLETED)})
    workspace_ids, workspace_nav = window(request, _workspace_profiles(q).values("pk"), ("pk",), key="cursor_workspace")
    job_rows, job_nav = window(request, jobs.values("pk", "photographer_id", "gallery_id", "task_type",
        "status", "attempts", "queued_at"), ("-queued_at", "-pk"), key="cursor_job")
    ledger_rows, ledger_nav = window(request, AIUsageTransaction.objects.values("pk", "account__photographer_id",
        "kind", "included_units", "purchased_units", "operation__name", "created_at"), ("-created_at", "-pk"), key="cursor_ledger")
    context = _base_context(request, "ai_operations")
    context.update({
        "query": q,
        **counts,
        "recent_jobs": [job_display(row) for row in job_rows],
        "recent_transactions": [ledger_display(row) for row in ledger_rows],
        "workspace_rows": _photographer_rows(purpose="ai", ids=[row["pk"] for row in workspace_ids]),
        "workspace_nav": workspace_nav, "job_nav": job_nav, "ledger_nav": ledger_nav,
        "pending_ai_approvals": visible_approvals(request.user).filter(kind=ApprovalRequest.Kind.AI_CREDITS, status__in=[ApprovalRequest.Status.PENDING, ApprovalRequest.Status.APPROVED]).select_related("requester_user")[:30],
    })
    return render(request, "internal_ops/resources/ai_operations.html", context)


@internal_capability_required(Capability.STORAGE_READ)
def storage_operations(request):
    q = request.GET.get("q", "").strip()
    galleries = consistent(Gallery.objects.all())
    if q:
        galleries = galleries.annotate(_workspace=Cast("photographer_id", CharField()), _gallery=Cast("pk", CharField())).filter(
            Q(_workspace__icontains=q) | Q(_gallery__icontains=q))
    totals = consistent(Gallery.objects.all()).aggregate(
        total=Coalesce(Sum("storage_used"), Value(0), output_field=DecimalField()),
        galleries=Count("pk"),
    )
    workspace_ids, workspace_nav = window(request, _workspace_profiles(q).values("pk"), ("pk",), key="cursor_workspace")
    gallery_rows, gallery_nav = window(request, galleries.values("pk", "photographer_id", "storage_used", "image_count", "updated_at"),
        ("-storage_used", "-pk"), key="cursor_gallery")
    context = _base_context(request, "storage_operations")
    context.update({
        "query": q,
        "total_storage": _format_bytes(totals["total"]),
        "gallery_count": totals["galleries"],
        "largest_galleries": [{"gallery_id": row["pk"], "workspace": workspace_label(row["photographer_id"]),
            "storage_used": row["storage_used"], "image_count": row["image_count"], "updated_at": row["updated_at"]}
            for row in gallery_rows],
        "workspace_rows": sorted(_photographer_rows(purpose="storage", ids=[row["pk"] for row in workspace_ids]), key=lambda item: item["storage_bytes"], reverse=True),
        "workspace_nav": workspace_nav, "gallery_nav": gallery_nav,
    })
    return render(request, "internal_ops/resources/storage_operations.html", context)


@internal_capability_required(Capability.BILLING_READ)
def billing_operations(request):
    q = request.GET.get("q", "").strip()
    subscriptions = Subscription.objects.select_related("photographer__user", "plan")
    if q:
        subscriptions = subscriptions.filter(Q(photographer__user__email__icontains=q) | Q(photographer__business_name__icontains=q) | Q(plan__name__icontains=q))
    plan_counts = list(
        Subscription.objects.values("plan__name", "plan__code").annotate(total=Count("pk")).order_by("plan__sort_order")
    )
    counts = Subscription.objects.aggregate(active_count=Count("pk", filter=Q(status=Subscription.Status.ACTIVE)),
        past_due_count=Count("pk", filter=Q(status=Subscription.Status.PAST_DUE)),
        provider_none_count=Count("pk", filter=Q(provider=Subscription.Provider.NONE)))
    subscriptions, navigation = window(request, subscriptions, ("-created_at", "-pk"))
    context = _base_context(request, "billing_operations")
    context.update({
        "query": q,
        "subscriptions": subscriptions, "navigation": navigation,
        "plans": Plan.objects.filter(is_active=True).prefetch_related("prices", "allowances").order_by("sort_order"),
        "plan_counts": plan_counts,
        **counts,
        "pending_plan_approvals": visible_approvals(request.user).filter(kind=ApprovalRequest.Kind.PLAN_OVERRIDE, status__in=[ApprovalRequest.Status.PENDING, ApprovalRequest.Status.APPROVED]).select_related("requester_user")[:30],
    })
    return render(request, "internal_ops/resources/billing_operations.html", context)


@internal_capability_required(Capability.AI_READ)
@require_POST
def request_ai_credit_grant(request):
    photographer = get_object_or_404(PhotographerProfile.objects.select_related("user"), pk=request.POST.get("photographer"))
    try:
        units = int(request.POST.get("units", "0"))
    except ValueError:
        units = 0
    reason = request.POST.get("reason", "").strip()
    if units <= 0 or not reason:
        messages.error(request, "A positive credit amount and business reason are required.")
        return redirect("internal_ops:ai_operations")
    finance = Department.objects.filter(code="finance", is_active=True).first()
    try:
        approval = create_approval(
            requester_user=request.user,
            requester_employee=actor_for_request(request),
            kind=ApprovalRequest.Kind.AI_CREDITS,
            risk_level=ApprovalRequest.Risk.HIGH if units >= 10000 else ApprovalRequest.Risk.MEDIUM,
            title=f"Grant {units:,} AI credits to {workspace_label(photographer.pk)}",
            reason=reason,
            target_type="photographer_profile",
            target_id=str(photographer.pk),
            proposed_changes={"purchased_units": units},
            approver_department=finance,
        )
    except (ValueError, PermissionError):
        messages.error(request, "Invalid resource approval request. Check the amount, target and Finance routing.")
        return redirect("internal_ops:ai_operations")
    messages.success(request, f"Approval request {approval.reference} created.")
    return redirect("internal_ops:approval_detail", reference=approval.reference)


@internal_capability_required(Capability.BILLING_READ)
@require_POST
def request_plan_override(request):
    photographer = get_object_or_404(PhotographerProfile.objects.select_related("user"), pk=request.POST.get("photographer"))
    plan = get_object_or_404(Plan, code=request.POST.get("plan"), is_active=True)
    reason = request.POST.get("reason", "").strip()
    if not reason:
        messages.error(request, "A business reason is required.")
        return redirect("internal_ops:billing_operations")
    current = Subscription.objects.filter(photographer=photographer).select_related("plan").first()
    if current is None or current.provider != Subscription.Provider.NONE or current.provider_customer_id or current.provider_subscription_id:
        messages.error(request, "An existing unmanaged subscription is required for this workflow.")
        return redirect("internal_ops:billing_operations")
    finance = Department.objects.filter(code="finance", is_active=True).first()
    try:
        approval = create_approval(
            requester_user=request.user,
            requester_employee=actor_for_request(request),
            kind=ApprovalRequest.Kind.PLAN_OVERRIDE,
            risk_level=ApprovalRequest.Risk.HIGH,
            title=f"Managed plan override: {current.plan.name} → {plan.name}",
            reason=reason,
            target_type="photographer_profile",
            target_id=str(photographer.pk),
            proposed_changes={"plan_code": plan.code, "previous_plan_code": current.plan.code},
            approver_department=finance,
        )
    except (ValueError, PermissionError):
        messages.error(request, "Invalid resource approval request. Check the amount, target and Finance routing.")
        return redirect("internal_ops:billing_operations")
    messages.success(request, f"Approval request {approval.reference} created.")
    return redirect("internal_ops:approval_detail", reference=approval.reference)


@internal_employee_required
@require_http_methods(["GET", "POST"])
def approved_operation(request, reference):
    approval = get_object_or_404(visible_approvals(request.user), reference=reference)
    if approval.kind not in {ApprovalRequest.Kind.AI_CREDITS, ApprovalRequest.Kind.PLAN_OVERRIDE}:
        messages.error(request, "This approval is not executed through AI/billing operations.")
        return redirect("internal_ops:approval_detail", reference=approval.reference)
    if not can_open_resource_control(request.user, approval, actor_for_request(request)):
        raise PermissionDenied("Resource operation access is required.")
    photographer = get_object_or_404(PhotographerProfile.objects.select_related("user"), pk=approval.target_id)
    can_execute = can_execute_resource(request.user, actor_for_request(request), approval)
    if request.method == "POST":
        if not can_execute:
            messages.error(request, "You are not permitted to execute this approved operation.")
            return redirect("internal_ops:approved_operation", reference=approval.reference)
        note = request.POST.get("note", "").strip()
        if not note:
            messages.error(request, "An execution note is required.")
            return redirect("internal_ops:approved_operation", reference=approval.reference)
        try:
            if approval.kind == ApprovalRequest.Kind.AI_CREDITS:
                execute_ai_credit_grant(
                    approval=approval,
                    photographer=photographer,
                    executor_user=request.user,
                    executor_employee=actor_for_request(request),
                    note=note,
                )
                messages.success(request, "Approved AI credit grant executed and recorded in the ledger.")
            else:
                execute_plan_override(
                    approval=approval,
                    photographer=photographer,
                    executor_user=request.user,
                    executor_employee=actor_for_request(request),
                    note=note,
                )
                messages.success(request, "Approved managed plan override executed.")
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
        return redirect("internal_ops:approval_detail", reference=approval.reference)

    context = _base_context(request, "approvals")
    context.update({
        "approval": approval,
        "workspace_label": workspace_label(photographer.pk),
        "can_execute": can_execute,
        "is_ai_operation": approval.kind == ApprovalRequest.Kind.AI_CREDITS,
        "plan_name": (Subscription.objects.filter(photographer=photographer).values_list("plan__name", flat=True).first()
                      if approval.kind == ApprovalRequest.Kind.PLAN_OVERRIDE else None),
        "ai_balance": read_ai_balance(photographer.pk) if approval.kind == ApprovalRequest.Kind.AI_CREDITS else None,
    })
    return render(request, "internal_ops/resources/approved_operation.html", context)
