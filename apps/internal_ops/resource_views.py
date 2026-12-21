from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.db import connection
from django.db.models import CharField, Count, DecimalField, F, Q, Sum, Value
from django.db.models.functions import Cast, Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.models import PhotographerProfile
from apps.ai_engine.models import AIJob
from apps.billing.models import AIUsageTransaction, Plan, PlanAllowance, PlanPrice, Subscription, SubscriptionCommercialTerms
from apps.billing.commercial_terms import build_request, commercial_summary, current_terms, proposal_display
from apps.billing.services import is_provider_managed, customer_can_select
from apps.galleries.models import Gallery
from apps.dashboard.tenant_integrity import consistent

from .access import Capability, has_capability, fresh_capability_actor
from .financial_contracts import platform_summary, platform_money, photographer_invoice_snapshot, catalog_prices
from .pagination import window
from .approval_permissions import visible_approvals, can_open_resource_control, can_execute_resource
from .customer_links import workspace_link
from .decorators import internal_capability_required, internal_employee_required
from .data_projection import job_display, ledger_display, read_ai_balance, read_ai_balances, workspace_label
from .governance import actor_for_request, create_approval
from .models import ApprovalRequest, Department, InternalAuditEvent
from .resource_operations import execute_ai_credit_grant, execute_plan_override
from .resource_contracts import contract_rows, select_section
from .resource_evidence_presentation import evidence_groups
from .ai_processing import pipeline_counts, processing_rows, attempt_rows, worker_summary
from .ai_credit_intelligence import ledger_summary, reconciliation_context, approval_context
from .storage_intelligence import format_bytes, storage_population, platform_capacity, quota_fields, reconciliation, upload_context, deletion_context
from .storage_inventory import inventory_summary
from .storage_intelligence import storage_health, capacity_presentation, _id as storage_workspace_id
from .infrastructure_intelligence import cost_context


_format_bytes = format_bytes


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
        storage_by_id = {row["pk"]: row for row in storage_population(ids)}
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
            population = storage_by_id.get(pk, {"logical":0,"quota_used":0,"quota_reserved":0})
            storage = population["logical"]
            allowance = allowances.get(subscription.plan_id) if subscription else None
            limit_bytes = int(allowance.value) if allowance and allowance.limit_type == PlanAllowance.LimitType.NUMERIC and allowance.value is not None else None
            row.update(storage_bytes=int(storage), storage_display=_format_bytes(storage),
                storage_limit_display=_format_bytes(limit_bytes) if limit_bytes is not None else
                    (allowance.get_limit_type_display() if allowance else "Not configured"),
                storage_percent=round((Decimal(storage) / Decimal(limit_bytes)) * 100) if limit_bytes else None)
            row.update(quota_fields(population, allowance))
        rows.append(row)
    return rows


AI_SECTIONS = (("overview", "Overview"), ("jobs", "Processing jobs"), ("attempts", "Attempts"), ("workers", "Workers & queues"),
               ("exceptions", "Exceptions"), ("balances", "AI credits & usage"),
               ("ledger", "Ledger"), ("reconciliation", "Reconciliation"), ("approvals", "Credit adjustments"), ("history", "History"), ("evidence", "Data evidence"))
STORAGE_SECTIONS = (("overview", "Overview"), ("workspaces", "Photographer storage"),
                    ("galleries", "Gallery storage"), ("reconciliation", "Reconciliation"), ("inventory", "Physical inventory"),
                    ("uploads", "Uploads"), ("deletions", "Deletions"), ("history", "History"), ("evidence", "Data evidence"))


def _resource_context(request, domain, sections, nav):
    section = select_section(request, dict(sections))
    return {**_base_context(request, nav), "resource_section": section,
            "resource_sections": sections, "resource_domain": domain,
            "query": request.GET.get("q", "").strip()[:160]}


@internal_capability_required(Capability.AI_READ)
@require_GET
def ai_operations(request):
    context = _resource_context(request, "ai", AI_SECTIONS, "ai_operations")
    section, q = context["resource_section"], context["query"]
    context["can_open_resource_profile"] = has_capability(request.user,Capability.CUSTOMER_READ) and has_capability(request.user,Capability.PHOTOGRAPHER_READ)
    # Overview retains bounded existing job/balance previews and cursor contracts.
    if section == "overview" or (section == "jobs" and request.GET.get("pipeline", "gallery") == "gallery"):
        jobs = AIJob.objects.filter(photographer_id=F("gallery__photographer_id"),
            gallery_id__in=consistent(Gallery.objects.all()).values("pk"))
        if section == "overview":
            context.update(jobs.aggregate(**{f"{status}_count": Count("pk", filter=Q(status=status))
                for status in AIJob.Status.values}))
        if q:
            jobs = jobs.annotate(_workspace=Cast("photographer_id", CharField()), _gallery=Cast("gallery_id", CharField())).filter(
                Q(_workspace__icontains=q) | Q(_gallery__icontains=q) | Q(task_type__icontains=q) | Q(status__icontains=q))
        job_rows, job_nav = window(request, jobs.values("pk", "photographer_id", "gallery_id", "task_type",
            "status", "attempts", "queued_at"), ("-queued_at", "-pk"), key="cursor_job")
        context.update(recent_jobs=[job_display(row) for row in job_rows], job_nav=job_nav)
    if section == "overview":
        context["pipeline_counts"] = [pipeline_counts("gallery", context), pipeline_counts("face"), pipeline_counts("semantic")]
        # These totals count retained job records, not equivalent workloads or unique photos.
        context["ai_overview_totals"] = {status: sum(row[status] for row in context["pipeline_counts"])
                                         for status in ("queued", "running", "failed")}
        context["worker_observation"] = worker_summary()
        # Preserve legacy search/cursor bookmarks and the bounded projection contract.
        context["ai_overview_filtered"] = bool(q or request.GET.get("cursor_job") or request.GET.get("cursor_workspace"))
    if section in ("jobs", "exceptions"):
        context.update(processing_rows(request, exceptions=section == "exceptions"))
        # The original gallery jobs projection remains available for Batch A consumers.
        context.setdefault("recent_jobs", [])
    if section == "attempts":
        context.update(attempt_rows(request))
    if section == "workers":
        context["worker_observation"] = worker_summary()
        context["pipeline_counts"] = [pipeline_counts(key) for key in ("gallery", "face", "semantic")]
        # Presentation totals from the existing three ownership-consistent populations.
        context["worker_workload"] = {status: sum(row[status] for row in context["pipeline_counts"])
                                      for status in ("queued", "running")}
    if section in ("overview", "balances", "approvals"):
        workspace_ids, workspace_nav = window(request, _workspace_profiles(q).values("pk"), ("pk",), key="cursor_workspace")
        context.update(workspace_rows=_photographer_rows(purpose="ai", ids=[row["pk"] for row in workspace_ids]),
                       workspace_nav=workspace_nav)
        if section == "balances":
            from .ai_credit_presentation import credit_presentation
            context["workspace_rows"] = [credit_presentation(row) for row in context["workspace_rows"]]
    if section == "reconciliation":
        context.update(reconciliation_context(request))
    if section == "ledger":
        ledger = AIUsageTransaction.objects.filter(
            Q(period__isnull=True) | Q(period__account_id=F("account_id"))).filter(
            Q(related_transaction__isnull=True) | Q(related_transaction__account_id=F("account_id")))
        if q:
            ledger = ledger.annotate(_workspace=Cast("account__photographer_id", CharField())).filter(
                Q(_workspace__icontains=q) | Q(kind__icontains=q))
        context.update(ledger_summary(request, ledger))
        ledger = context.pop("filtered_ledger")
        ledger_rows, ledger_nav = window(request, ledger.values("pk", "account__photographer_id",
            "kind", "included_units", "purchased_units", "operation__name", "created_at"),
            ("-created_at", "-pk"), key="cursor_ledger")
        context.update(recent_transactions=[ledger_display(row) for row in ledger_rows], ledger_nav=ledger_nav)
    if section == "approvals":
        context.update(approval_context(request))
    if section == "history":
        from .resource_history import history_context
        context.update(history_context(request, "ai"))
        context["ai_history_measured"] = any(series["coverage"] for series in context["history_series"])
        from .ai_history_presentation import ai_history_dashboard
        context["history_dashboard"] = ai_history_dashboard(context["history_series"])
    if section == "evidence":
        context["resource_contracts"] = contract_rows(request.user, "ai")
        context["evidence_groups"] = evidence_groups(context["resource_contracts"], "ai")
    return render(request, "internal_ops/resources/ai_operations.html", context)


@internal_capability_required(Capability.STORAGE_READ)
@require_GET
def storage_operations(request):
    context = _resource_context(request, "storage", STORAGE_SECTIONS, "storage_operations")
    section, q = context["resource_section"], context["query"]
    context["can_open_resource_profile"] = has_capability(request.user,Capability.CUSTOMER_READ) and has_capability(request.user,Capability.PHOTOGRAPHER_READ)
    if section in ("overview", "galleries"):
        galleries = consistent(Gallery.objects.all())
        if section == "overview":
            totals = galleries.aggregate(total=Coalesce(Sum("storage_used"), Value(0), output_field=DecimalField()),
                                        galleries=Count("pk"))
            context.update(total_storage=_format_bytes(totals["total"]), gallery_count=totals["galleries"])
            context["capacity"] = platform_capacity()
            context["storage_health"] = storage_health()
            context["storage_review_count"] = sum(context["storage_health"][key] for key in ("stale","conflict","pending","retry","exhausted"))
            context["inventory"] = inventory_summary()
            context["physical_display"] = format_bytes(context["inventory"].get("observed_bytes"))
        if q:
            galleries = galleries.annotate(_workspace=Cast("photographer_id", CharField()), _gallery=Cast("pk", CharField())).filter(
                Q(_workspace__icontains=q) | Q(_gallery__icontains=q))
        gallery_rows, gallery_nav = window(request, galleries.values("pk", "photographer_id", "storage_used", "image_count", "updated_at"),
            ("-storage_used", "-pk"), key="cursor_gallery")
        context.update(largest_galleries=[{"gallery_id": row["pk"], "workspace": workspace_label(row["photographer_id"]),
            "storage_used": row["storage_used"], "storage_display": _format_bytes(row["storage_used"]),
            "image_count": row["image_count"], "updated_at": row["updated_at"]} for row in gallery_rows], gallery_nav=gallery_nav)
        maximum=max((row["storage_used"] for row in context["largest_galleries"]),default=0)
        for row in context["largest_galleries"]:
            row["relative_percent"]=max(0,min(100,int(Decimal(row["storage_used"])*100/maximum))) if maximum>0 else 0
    if section in ("overview", "workspaces"):
        workspace_ids, workspace_nav = window(request, _workspace_profiles(q).values("pk"), ("pk",), key="cursor_workspace")
        context.update(workspace_rows=[capacity_presentation(row) for row in _photographer_rows(purpose="storage", ids=[row["pk"] for row in workspace_ids])],
                       workspace_nav=workspace_nav)
        if section=="workspaces" and request.GET.get("inspect"):
            selected=storage_workspace_id(request.GET["inspect"])
            evidence=reconciliation(request,selected=selected,preview=True)
            selected_rows=_photographer_rows(purpose="storage",ids=[selected])
            if not selected_rows:
                raise Http404("Unknown workspace")
            context["storage_inspect"]={**evidence,"row":capacity_presentation(selected_rows[0])}
    if section == "reconciliation":
        context.update(reconciliation(request))
    if section == "inventory":
        context["inventory"] = inventory_summary()
        inventory_total=context["inventory"].get("observed_bytes",0)
        for asset in context["inventory"].get("assets", []):
            asset["share_percent"]=int(Decimal(asset.get("current_bytes",0)+asset.get("retained_bytes",0))*100/inventory_total) if inventory_total>0 else 0
            asset["current_display"] = format_bytes(asset.get("current_bytes"))
            asset["retained_display"] = format_bytes(asset.get("retained_bytes"))
        context["physical_display"] = format_bytes(context["inventory"].get("observed_bytes"))
        context["current_display"] = format_bytes(context["inventory"].get("current_bytes"))
        context["retained_display"] = format_bytes(context["inventory"].get("retained_bytes"))
        context["candidate_display"] = format_bytes(context["inventory"].get("counts", {}).get("candidate_bytes"))
    if section == "uploads":
        context.update(upload_context(request))
    if section == "deletions":
        context.update(deletion_context(request))
    if section == "history":
        from .resource_history import history_context
        context.update(history_context(request, "storage"))
        context["storage_history_measured"] = any(series["coverage"] for series in context["history_series"])
    if section == "evidence":
        context["resource_contracts"] = contract_rows(request.user, "storage")
        context["evidence_groups"] = evidence_groups(context["resource_contracts"], "storage")
    return render(request, "internal_ops/resources/storage_operations.html", context)


@internal_capability_required(Capability.INFRASTRUCTURE_COST_READ)
@require_GET
def infrastructure_economics(request):
    context = _resource_context(request, "cost", (("overview", "Overview"), ("costs", "Provider costs"),
        ("rates", "Rate cards"), ("allocations", "Allocations"), ("units", "Unit economics"), ("history", "History"), ("evidence", "Data evidence")),
        "infrastructure_economics")
    section = context["resource_section"]
    if section == "evidence":
        context["resource_contracts"] = contract_rows(request.user, "cost")
        context["evidence_groups"] = evidence_groups(context["resource_contracts"], "cost")
    elif section == "history":
        from .resource_history import cost_history
        context.update(cost_history(request))
    else:
        context.update(cost_context(request, section))
    return render(request, "internal_ops/resources/infrastructure_economics.html", context)


@internal_capability_required(Capability.BILLING_READ)
@require_GET
def billing_operations(request):
    # Each section loads only its own data. Legacy directory filter URLs
    # continue to work; pagination binds the section and filter state.
    sections = ("overview", "subscriptions", "plans", "intelligence", "approvals")
    section = request.GET.get("section", "")
    if not section:
        section = "subscriptions" if any(key in request.GET for key in
            ("q", "status", "provider", "interval", "plan", "cursor")) else "overview"
    if section not in sections:
        section = "overview"
    fresh_capability_actor(request.user, Capability.FINANCE_PLATFORM_READ)
    context = _base_context(request, "billing_operations")
    context["billing_section"] = section
    photo_access = has_capability(request.user, Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ)
    context["photo_access"] = photo_access

    if section in ("overview", "subscriptions"):
        context.update(platform_summary(request.user))
    if section == "overview":
        context.update({
            "plan_total": Plan.objects.filter(is_active=True).count(),
            "plan_counts": list(Subscription.objects.values("plan__name", "plan__code")
                .annotate(total=Count("pk")).order_by("plan__sort_order", "plan__code")),
            "recent_subscriptions": Subscription.objects.select_related("photographer__user", "plan")
                .order_by("-created_at", "-pk")[:5],
            "pending_override_count": visible_approvals(request.user).filter(
                kind=ApprovalRequest.Kind.PLAN_OVERRIDE,
                status__in=[ApprovalRequest.Status.PENDING, ApprovalRequest.Status.APPROVED]).count(),
            "photographer_invoice": photographer_invoice_snapshot(request.user) if photo_access else None,
        })
        context["distribution_total"] = sum(row["total"] for row in context["plan_counts"])
    elif section == "subscriptions":
        q = request.GET.get("q", "").strip()[:200]
        subscriptions = Subscription.objects.select_related("photographer__user", "plan")
        filters = {}
        choices = {"status": Subscription.Status.choices, "provider": Subscription.Provider.choices,
                   "interval": Subscription.BillingInterval.choices,
                   "plan": list(Plan.objects.filter(is_active=True).order_by("sort_order", "pk").values_list("code", "name"))}
        for key, options in choices.items():
            value = request.GET.get(key, "")
            if value in dict(options):
                filters[key] = value
                field = {"plan": "plan__code", "interval": "billing_interval"}.get(key, key)
                subscriptions = subscriptions.filter(**{field: value})
        if q:
            subscriptions = subscriptions.filter(Q(photographer__user__email__icontains=q) |
                Q(photographer__business_name__icontains=q) | Q(plan__name__icontains=q))
        subscriptions, navigation = window(request, subscriptions, ("-created_at", "-pk"))
        for sub in subscriptions:
            sub.provider_managed = is_provider_managed(sub)
        context.update({"query": q, "filters": filters, "filter_groups": [
            {"name": key, "label": label, "choices": choices[key], "selected": filters.get(key, "")}
            for key, label in (("plan", "Plan"), ("status", "Status"), ("provider", "Provider"), ("interval", "Billing interval"))],
            "subscriptions": subscriptions, "navigation": navigation})
    elif section == "plans":
        plans = list(Plan.objects.filter(is_active=True).prefetch_related("prices", "allowances", "entitlements").order_by("sort_order", "pk"))
        for plan in plans:
            plan.display_prices = catalog_prices(plan)
            plan.effective_selectable = customer_can_select(plan)
        context["plans"] = plans
    elif section == "intelligence":
        context["platform_money"] = platform_money(request.user)
        context["commercial_summary"] = commercial_summary()
        context["photographer_invoice"] = photographer_invoice_snapshot(request.user) if photo_access else None
    elif section == "approvals":
        approvals = visible_approvals(request.user).filter(kind=ApprovalRequest.Kind.PLAN_OVERRIDE)
        status = request.GET.get("approval_status", "")
        if status in dict(ApprovalRequest.Status.choices):
            approvals = approvals.filter(status=status)
        else:
            status = ""
        approvals, navigation = window(request, approvals.select_related("requester_user"), ("-created_at", "-pk"))
        context.update({"plan_approvals": approvals, "approval_status": status,
                        "approval_status_choices": ApprovalRequest.Status.choices, "navigation": navigation})
    return render(request, "internal_ops/resources/billing_operations.html", context)


@internal_capability_required(Capability.BILLING_READ)
@require_GET
def subscription_detail(request, subscription_id):
    # Scope is platform-wide for the existing Finance/Executive billing grant.
    current_actor = fresh_capability_actor(request.user, Capability.FINANCE_PLATFORM_READ)
    sub = get_object_or_404(Subscription.objects.select_related("photographer", "plan"), pk=subscription_id)
    events, navigation = window(request, sub.lifecycle_events.all(), ("-created_at", "-pk"))
    context = _base_context(request, "billing_operations")
    eligible = not is_provider_managed(sub)
    terms = current_terms(sub)
    context.update({"billing_section": "subscriptions", "subscription": sub, "provider_managed": not eligible,
        "customer_workspace_url": workspace_link(current_actor, sub.photographer_id),
        "override_plans": list(Plan.objects.filter(is_active=True).order_by("sort_order", "pk").values("code", "name")) if eligible else [],
        "commercial_prices": list(PlanPrice.objects.filter(is_active=True, plan__is_active=True)
            .order_by("plan__sort_order", "billing_interval", "currency")
            .values("plan__code", "billing_interval", "currency", "amount_cents")) if eligible else [],
        "pricing_modes": SubscriptionCommercialTerms.Mode.choices,
        "active_terms": terms.get("active"), "pending_terms": terms.get("pending_payment"),
        "terms_history": sub.commercial_terms.select_related("plan").order_by("-pk")[:30],
        "events": events, "navigation": navigation, "prices": catalog_prices(sub.plan),
        "allowances": sub.plan.allowances.order_by("key")[:100],
        "entitlements": sub.plan.entitlements.filter(enabled=True).order_by("code")[:100]})
    return render(request, "internal_ops/resources/subscription_detail.html", context)


@internal_capability_required(Capability.AI_READ)
@require_POST
def request_ai_credit_grant(request):
    photographer = get_object_or_404(PhotographerProfile.objects.select_related("user"), pk=request.POST.get("photographer"))
    try:
        units = int(request.POST.get("units", "0"))
    except ValueError:
        units = 0
    reason = request.POST.get("reason", "").strip()
    max_units = connection.ops.integer_field_range("PositiveBigIntegerField")[1]
    if units <= 0 or units > max_units or not reason or len(reason) > 2000:
        messages.error(request, "A valid positive credit amount and business reason (up to 2000 characters) are required.")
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
    if current is None or is_provider_managed(current):
        messages.error(request, "An existing unmanaged subscription is required for this workflow.")
        return redirect("internal_ops:billing_operations")
    finance = Department.objects.filter(code="finance", is_active=True).first()
    try:
        changes = build_request(current, plan, request.POST)
        approval = create_approval(
            requester_user=request.user,
            requester_employee=actor_for_request(request),
            kind=ApprovalRequest.Kind.PLAN_OVERRIDE,
            risk_level=ApprovalRequest.Risk.HIGH,
            title=f"Subscription terms: {current.plan.name} → {plan.name}",
            reason=reason,
            target_type="photographer_profile",
            target_id=str(photographer.pk),
            proposed_changes=changes,
            approver_department=finance,
        )
    except (ValueError, PermissionError):
        messages.error(request, "Invalid subscription terms. Check pricing, effective date, duration and Finance routing.")
        return redirect("internal_ops:subscription_detail", subscription_id=current.pk)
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
                messages.success(request, "Approved subscription operation executed. Positive-price terms remain pending customer acceptance and payment." if "commercial_terms" in approval.proposed_changes else "Approved managed plan override executed.")
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
        return redirect("internal_ops:approval_detail", reference=approval.reference)

    context = _base_context(request, "approvals")
    context.update({
        "approval": approval,
        "workspace_label": workspace_label(photographer.pk),
        "customer_workspace_url": workspace_link(request.user, photographer.pk),
        "can_execute": can_execute,
        "is_ai_operation": approval.kind == ApprovalRequest.Kind.AI_CREDITS,
        "commercial_proposal": proposal_display(approval.proposed_changes),
        "plan_name": (Subscription.objects.filter(photographer=photographer).values_list("plan__name", flat=True).first()
                      if approval.kind == ApprovalRequest.Kind.PLAN_OVERRIDE else None),
        "ai_balance": read_ai_balance(photographer.pk) if approval.kind == ApprovalRequest.Kind.AI_CREDITS else None,
        "credit_grant_units": (approval.proposed_changes.get("purchased_units") if approval.kind == ApprovalRequest.Kind.AI_CREDITS and isinstance(approval.proposed_changes, dict) and type(approval.proposed_changes.get("purchased_units")) is int else None),
    })
    return render(request, "internal_ops/resources/approved_operation.html", context)
