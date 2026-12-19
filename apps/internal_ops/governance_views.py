from apps.billing.commercial_terms import proposal_display
import csv
import json

from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_GET, require_POST
from django.core.exceptions import PermissionDenied
from .access import Capability, has_capability
from .customer_lifecycle import can_open_execution
from .employee_lifecycle import can_execute_employee_request, can_withdraw_employee_request
from .customer_links import approval_target_link
from .audit_permissions import CONTRACTS, csv_cell, known_event_condition, project_event, project_events, summary_rows
from .pagination import window

from .approval_permissions import can_open_resource_control, own_approval_condition, visible_approvals
from .approval_validation import RESOURCE_KINDS
from .decorators import internal_employee_required, internal_capability_required
from .governance import actor_for_request, cancel_approval, can_review_approval, create_approval, decide_approval, parse_proposed_changes, record_audit
from .support_permissions import visible_audit_events
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent


# These are labels for a requester-supplied reference, not a record lookup or grant.
REVIEW_REFERENCE_TYPES = (
    ("accounts.User", "Customer account"),
    ("photographer_profile", "Photographer workspace"),
    ("employee_profile", "Employee record"),
    ("support_ticket", "Support ticket"),
    ("system", "System or process"),
    ("other", "Other reference"),
)


def _superuser_flag(request):
    return request.user.is_superuser


def _audit_filters(events, data):
    query = data.get("q", "").strip()[:100]
    category = data.get("category", "all")
    actor = data.get("actor", "").strip()[:30]
    action = data.get("action", "").strip()[:120]
    if query:
        # Do not turn hidden summary/reason/metadata/email into a search oracle.
        predicate = Q(target_id=query) & known_event_condition()
        if query.isascii() and query.isdecimal() and len(query) <= 18:
            predicate |= Q(pk=int(query))
        events = events.filter(predicate)
    if category != "all":
        events = events.filter(category=category) if category in InternalAuditEvent.Category.values else events.none()
    if actor:
        events = events.filter(actor_id=int(actor)) if actor.isascii() and actor.isdecimal() and len(actor) <= 18 else events.none()
    if action:
        names = [name for name in CONTRACTS if action.casefold() in name.casefold()]
        events = events.filter(known_event_condition(), action__in=names)
    return events, {"query": query, "selected_category": category, "selected_actor": actor, "action_query": action}


@internal_employee_required
@require_GET
def audit_trail(request):
    scope = visible_audit_events(request.user, InternalAuditEvent.objects.all())
    events, filters = _audit_filters(scope, request.GET)
    totals = scope.aggregate(event_count=Count("pk"),
        security_count=Count("pk", filter=Q(category=InternalAuditEvent.Category.SECURITY)),
        approval_count=Count("pk", filter=Q(action__startswith="approval.request.")))
    page_rows, navigation = window(request, summary_rows(events), ("-created_at", "-pk"))
    context = {
        "employee": actor_for_request(request),
        "is_internal_superuser": _superuser_flag(request),
        "active_nav": "audit",
        "events": project_events(page_rows, include_metadata=False), "navigation": navigation,
        **filters,
        "category_choices": InternalAuditEvent.Category.choices,
        "can_export_audit": has_capability(request.user, Capability.AUDIT_EXPORT, request.employee_profile),
        **totals,
    }
    return render(request, "internal_ops/governance/audit_list.html", context)


@internal_employee_required
@require_GET
def audit_event_detail(request, event_id):
    event = project_event(get_object_or_404(visible_audit_events(request.user, InternalAuditEvent.objects.all()), pk=event_id))
    return render(request, "internal_ops/governance/audit_detail.html", {
        "employee": actor_for_request(request),
        "is_internal_superuser": _superuser_flag(request),
        "active_nav": "audit",
        "event": event,
        "metadata_pretty": json.dumps(event["metadata"], indent=2, sort_keys=True),
    })


@internal_capability_required(Capability.AUDIT_EXPORT)
@require_POST
def audit_export_csv(request):
    reason = request.POST.get("reason", "").strip()
    if not reason or len(reason) > 500:
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest("An export reason of at most 500 characters is required.")
    scope = visible_audit_events(request.user, InternalAuditEvent.objects.all())
    events, _ = _audit_filters(scope, request.POST)
    rows = project_events(summary_rows(events).order_by("-created_at", "-pk")[:5001], include_metadata=False)
    truncated = len(rows) > 5000
    rows = rows[:5000]
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="lumispixel-audit-export.csv"'
    response["X-Content-Type-Options"] = "nosniff"
    response["X-Audit-Export-Truncated"] = "true" if truncated else "false"
    writer = csv.writer(response, quoting=csv.QUOTE_ALL)
    writer.writerow(["event_id", "timestamp", "category", "action", "actor", "target_type", "target_id", "summary"])
    for row in rows:
        writer.writerow([csv_cell(value) for value in (
            row["pk"], row["created_at"].isoformat(), row["category"], row["action"],
            row["actor_label"], row["target_type"], row["target_id"], row["summary"])])
    # No successful response is returned unless the export evidence is recorded.
    record_audit(actor=actor_for_request(request), category=InternalAuditEvent.Category.SECURITY,
        action="audit.export.csv", target_type="internal_audit_event",
        summary="Exported internal audit trail to CSV", reason=reason,
        metadata={"row_limit": 5000, "row_count": len(rows), "truncated": truncated,
                  "user_id": str(request.user.pk), "superuser": request.user.is_superuser})
    return response


@internal_employee_required
def approval_list(request):
    scope = visible_approvals(request.user)
    approvals = scope.select_related("requester_user", "approver_department").defer("reason", "proposed_changes", "decision_note")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    risk = request.GET.get("risk", "all")
    mine = request.GET.get("mine") == "1"
    if q:
        approvals = approvals.filter(Q(reference__icontains=q) | Q(title__icontains=q) | Q(target_id__icontains=q) | Q(requester_user__email__icontains=q))
    if status != "all":
        approvals = approvals.filter(status=status)
    if risk != "all":
        approvals = approvals.filter(risk_level=risk)
    if mine:
        approvals = approvals.filter(own_approval_condition(request.user, actor_for_request(request)))

    pending = Q(status=ApprovalRequest.Status.PENDING)
    totals = scope.aggregate(pending_count=Count("pk", filter=pending),
        high_risk_count=Count("pk", filter=pending & Q(risk_level__in=[ApprovalRequest.Risk.HIGH, ApprovalRequest.Risk.CRITICAL])),
        my_pending_count=Count("pk", filter=pending & own_approval_condition(request.user, actor_for_request(request))))
    page_rows, navigation = window(request, approvals, ("-created_at", "-pk"))
    return render(request, "internal_ops/governance/approval_list.html", {
        "employee": actor_for_request(request),
        "is_internal_superuser": _superuser_flag(request),
        "active_nav": "approvals",
        "approvals": page_rows, "navigation": navigation,
        "query": q,
        "selected_status": status,
        "selected_risk": risk,
        "mine": mine,
        "has_filters": bool(q or status != "all" or risk != "all" or mine),
        "status_choices": ApprovalRequest.Status.choices,
        "risk_choices": ApprovalRequest.Risk.choices,
        **totals,
    })


@internal_employee_required
@require_http_methods(["GET", "POST"])
def approval_create(request):
    form_error = ""
    values = {"kind": "", "risk_level": ApprovalRequest.Risk.HIGH, "title": "", "reason": "",
              "target_type": "", "target_id": "", "approver_department": "", "requested_outcome": ""}
    if request.method == "POST":
        # Bound values are escaped by the template; preserve entered business fields
        # after rejection without echoing a raw or invalid technical payload.
        values.update({key: request.POST.get(key, "").strip()[:limit] for key, limit in (
            ("kind", 32), ("risk_level", 16), ("title", 180), ("reason", 4000),
            ("target_type", 80), ("target_id", 100), ("approver_department", 30),
            ("requested_outcome", 2000))})
        kind = request.POST.get("kind", "")
        risk = request.POST.get("risk_level", "")
        title = request.POST.get("title", "").strip()
        reason = request.POST.get("reason", "").strip()
        target_type = request.POST.get("target_type", "").strip()
        target_id = request.POST.get("target_id", "").strip()
        department_id = request.POST.get("approver_department", "")
        try:
            if kind == ApprovalRequest.Kind.IW13_REMEDIATION:
                raise ValueError("Submit Trust & Safety requests through their dedicated operation.")
            if kind in RESOURCE_KINDS:
                raise ValueError("Submit AI and plan requests through their dedicated operations pages.")
            department = Department.objects.filter(pk=int(department_id), is_active=True).first() if department_id else None
            if department_id and department is None:
                raise ValueError("Invalid approver department.")
            if "requested_outcome" in request.POST:
                outcome = request.POST.get("requested_outcome", "").strip()
                if len(outcome) > 2000 or request.POST.get("proposed_changes", "").strip():
                    raise ValueError("Invalid or conflicting review description.")
                if target_type and target_type not in dict(REVIEW_REFERENCE_TYPES):
                    raise ValueError("Invalid related record type.")
                proposed = {"requested_outcome": outcome} if outcome else {}
            else:
                # Compatibility for established review-only POST callers. The
                # same typed/resource/remediation validation still applies.
                proposed = parse_proposed_changes(request.POST.get("proposed_changes", ""))
            if "employee_policy_version" in proposed:
                raise ValueError("Use the dedicated employee access request workflow.")
            approval = create_approval(requester_user=request.user, requester_employee=actor_for_request(request),
                kind=kind, risk_level=risk, title=title, reason=reason, target_type=target_type,
                target_id=target_id, proposed_changes=proposed, approver_department=department)
        except (ValueError, PermissionError, OverflowError):
            # Render safe validation feedback in the same response as the bound form.
            # Do not queue a flash message that the internal shell cannot display.
            form_error = ("Invalid approval request. Check the action, risk, routing and request details. "
                          "Sensitive review-only requests require high or critical risk and Executive review.")
        else:
            messages.success(request, f"Approval request {approval.reference} created.")
            return redirect("internal_ops:approval_detail", reference=approval.reference)

    return render(request, "internal_ops/governance/approval_create.html", {
        "employee": actor_for_request(request),
        "is_internal_superuser": _superuser_flag(request),
        "active_nav": "approvals",
        "kind_choices": [(value, label) for value, label in ApprovalRequest.Kind.choices if value not in RESOURCE_KINDS | {ApprovalRequest.Kind.IW13_REMEDIATION}],
        "risk_choices": ApprovalRequest.Risk.choices,
        "form_values": values,
        "form_error": form_error,
        "reference_types": REVIEW_REFERENCE_TYPES,
        "departments": Department.objects.filter(is_active=True).order_by("name"),
    })


@internal_employee_required
@require_http_methods(["GET", "POST"])
def approval_detail(request, reference):
    approval = get_object_or_404(
        visible_approvals(request.user).select_related("requester__user", "requester_user", "approver_department", "reviewed_by__user", "reviewed_by_user"),
        reference=reference,
    )
    employee = actor_for_request(request)
    if request.method == "POST":
        action = request.POST.get("action")
        note = request.POST.get("note", "").strip()
        try:
            if action in {ApprovalRequest.Status.APPROVED, ApprovalRequest.Status.REJECTED}:
                decide_approval(approval=approval, reviewer_user=request.user, reviewer_employee=employee, decision=action, note=note)
            elif action == "cancel":
                if not note:
                    raise ValueError("A cancellation reason is required.")
                cancel_approval(approval=approval, requester_user=request.user, requester_employee=employee, reason=note)
            elif action == "executed":
                raise PermissionError("Execution is only available through an authorized domain operation.")
            else:
                raise ValueError("Unknown approval action.")
        except (ValueError, PermissionError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Approval workflow updated.")
        return redirect("internal_ops:approval_detail", reference=approval.reference)

    changes = approval.proposed_changes
    plain_outcome = (changes["requested_outcome"] if isinstance(changes, dict)
                     and set(changes) == {"requested_outcome"}
                     and isinstance(changes["requested_outcome"], str) else "")
    related_audit = visible_audit_events(request.user, InternalAuditEvent.objects.all()).filter(target_type="approval_request", target_id=approval.reference).select_related("actor__user")[:30]
    return render(request, "internal_ops/governance/approval_detail.html", {
        "employee": employee,
        "is_internal_superuser": _superuser_flag(request),
        "active_nav": "approvals",
        "approval": approval,
        "customer_target_url":approval_target_link(request.user,approval),
        "can_review": can_review_approval(request.user, employee, approval) and approval.status == ApprovalRequest.Status.PENDING,
        "can_cancel": approval.status == ApprovalRequest.Status.PENDING and (approval.requester_user_id == request.user.pk or request.user.is_superuser),
        "can_execute": False,
        "can_execute_lifecycle": can_open_execution(request.user,approval),
        "can_execute_employee": can_execute_employee_request(request.user, approval),
        "can_withdraw_employee": can_withdraw_employee_request(request.user, approval),
        "can_open_resource_control": can_open_resource_control(request.user, approval, employee),
        "commercial_proposal": proposal_display(approval.proposed_changes),
        "plain_outcome": plain_outcome,
        "proposed_changes_pretty": json.dumps(approval.proposed_changes, indent=2, sort_keys=True),
        "related_audit": project_events(summary_rows(related_audit), include_metadata=False),
    })
