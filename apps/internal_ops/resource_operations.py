from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.utils import timezone

from apps.billing.models import AIUsageAccount, AIUsageTransaction, Plan, Subscription
from apps.billing.services import is_provider_managed, select_plan
from apps.billing.commercial_terms import execute_terms

from .approval_permissions import can_execute_resource
from .approval_validation import has_review_evidence
from .governance import record_audit
from .models import ApprovalRequest, EmployeeProfile, InternalAuditEvent


def _assert_approved(approval, *, kind, target_type, target_id):
    if approval.status != ApprovalRequest.Status.APPROVED:
        raise ValueError("This operation requires an approved request.")
    if approval.kind != kind:
        raise ValueError("Approval type does not match this operation.")
    if approval.target_type != target_type or str(approval.target_id) != str(target_id):
        raise ValueError("Approval target does not match this operation.")


def _authorize_execution(approval, user, employee, note):
    # Reload identity instead of trusting a caller's cached role or department.
    user = get_user_model().objects.get(pk=user.pk)
    profile = EmployeeProfile.objects.select_related("user", "role", "department").filter(user_id=user.pk).first()
    if employee is not None and (profile is None or profile.pk != employee.pk):
        raise PermissionError("Executor identity does not match the employee record.")
    if not can_execute_resource(user, profile, approval):
        raise PermissionError("This approval is not eligible for execution by this employee.")
    if not isinstance(note, str) or not note.strip():
        raise ValueError("An execution note is required.")
    # Finance must be the designated reviewer group for both resource kinds.
    # Existing incorrectly routed approvals need a replacement request.
    if not approval.approver_department_id or not approval.approver_department.is_active or approval.approver_department.code != "finance":
        raise ValueError("Resource approvals must be routed to active Finance.")
    if not has_review_evidence(approval):
        raise ValueError("The reviewed request has changed or lacks review evidence; submit a replacement request.")
    return user, profile


def _complete_execution(approval, user, employee, note, evidence):
    """Private finalizer; invoked only after the domain mutation and audit."""
    approval.status = ApprovalRequest.Status.EXECUTED
    approval.executed_at = timezone.now()
    approval.save(update_fields=["status", "executed_at", "updated_at"])
    record_audit(
        actor=employee, category=InternalAuditEvent.Category.SECURITY,
        action="approval.request.executed", target_type="approval_request",
        target_id=approval.reference, summary=f"Executed approval request {approval.reference}",
        reason=note.strip(), metadata={"executor_user_id": str(user.pk), "execution": evidence},
    )


@transaction.atomic
def execute_ai_credit_grant(*, approval, photographer, executor_user, executor_employee, note):
    approval = ApprovalRequest.objects.select_for_update().get(pk=approval.pk)
    _assert_approved(
        approval,
        kind=ApprovalRequest.Kind.AI_CREDITS,
        target_type="photographer_profile",
        target_id=photographer.pk,
    )
    executor_user, executor_employee = _authorize_execution(approval, executor_user, executor_employee, note)
    changes = approval.proposed_changes
    units = changes.get("purchased_units") if isinstance(changes, dict) else None
    max_balance = connection.ops.integer_field_range("PositiveBigIntegerField")[1]
    if type(units) is not int or units <= 0 or units > max_balance:
        raise ValueError("Approved AI credit grants must contain a valid positive integer amount.")
    if units >= 10000 and approval.risk_level not in (ApprovalRequest.Risk.HIGH, ApprovalRequest.Risk.CRITICAL):
        raise ValueError("Large AI credit grants require a high-risk approval.")

    key = f"approval:{approval.reference}:ai-credit-grant"
    existing = AIUsageTransaction.objects.filter(idempotency_key=key).first()
    if existing:
        raise ValueError("An existing ledger entry requires reconciliation; execution was not repeated.")

    account, _ = AIUsageAccount.objects.get_or_create(photographer=photographer)
    account = AIUsageAccount.objects.select_for_update().get(pk=account.pk)
    if account.purchased_balance > max_balance - units:
        raise ValueError("The credit grant would exceed the supported balance range.")
    account.purchased_balance += units
    account.save(update_fields=["purchased_balance", "updated_at"])

    tx = AIUsageTransaction.objects.create(
        account=account,
        period=None,
        operation=None,
        kind=AIUsageTransaction.Kind.PURCHASE_GRANT,
        included_units=0,
        purchased_units=units,
        idempotency_key=key,
        source_reference=approval.reference,
        metadata={"approval_reference": approval.reference, "internal_grant": True},
    )
    record_audit(
        actor=executor_employee,
        category=InternalAuditEvent.Category.AI,
        action="internal.ai.credit_grant.execute",
        target_type="photographer_profile",
        target_id=photographer.pk,
        summary=f"Granted {units:,} purchased AI units via {approval.reference}",
        reason=note,
        metadata={"approval_reference": approval.reference, "units": units, "transaction_id": tx.pk},
    )
    _complete_execution(approval, executor_user, executor_employee, note,
                        {"ai_transaction_id": tx.pk, "units": units})
    return tx


@transaction.atomic
def execute_plan_override(*, approval, photographer, executor_user, executor_employee, note):
    approval = ApprovalRequest.objects.select_for_update().get(pk=approval.pk)
    _assert_approved(
        approval,
        kind=ApprovalRequest.Kind.PLAN_OVERRIDE,
        target_type="photographer_profile",
        target_id=photographer.pk,
    )
    executor_user, executor_employee = _authorize_execution(approval, executor_user, executor_employee, note)
    if approval.risk_level not in (ApprovalRequest.Risk.HIGH, ApprovalRequest.Risk.CRITICAL):
        raise ValueError("Managed plan overrides require a high-risk approval.")
    changes = approval.proposed_changes
    if not isinstance(changes, dict):
        raise ValueError("Invalid approved plan payload.")
    plan_code = changes.get("plan_code")
    previous_plan_code = changes.get("previous_plan_code")
    if not isinstance(plan_code, str) or not plan_code or not isinstance(previous_plan_code, str):
        raise ValueError("Approved plan overrides must specify the current and requested plans.")
    plan = Plan.objects.select_for_update().filter(code=plan_code, is_active=True).first()
    if plan is None:
        raise ValueError("The approved plan is no longer active.")

    previous = Subscription.objects.select_for_update().filter(photographer=photographer).first()
    previous_code = previous.plan.code if previous else None
    if previous is None or previous_code != previous_plan_code:
        raise ValueError("The current plan has changed; submit a new approval.")
    if is_provider_managed(previous):
        raise ValueError("Provider-managed subscriptions require a dedicated billing workflow.")
    commercial = None
    if "commercial_terms" in changes:
        subscription, commercial = execute_terms(previous, changes, approval.reference)
    else:
        # Existing two-field approvals retain their pre-IW9.14.2 managed
        # assignment contract only when no commercial terms exist.
        subscription = select_plan(photographer, plan_code, enforce_customer_selectable=False,
                                   approval_reference=approval.reference)
    evidence = {"subscription_id": subscription.pk, "before_plan": previous_code,
                "after_plan": subscription.plan.code}
    if commercial is not None:
        evidence.update({"commercial_terms_id": commercial.pk, "commercial_status": commercial.status,
                         "currency": commercial.currency, "agreed_amount_cents": commercial.agreed_amount_cents})
    record_audit(
        actor=executor_employee,
        category=InternalAuditEvent.Category.BILLING,
        action="internal.billing.plan_override.execute",
        target_type="photographer_profile",
        target_id=photographer.pk,
        summary=(f"Recorded {commercial.get_status_display()} commercial terms via {approval.reference}" if commercial
                 else f"Changed plan from {previous_code or 'none'} to {subscription.plan.code} via {approval.reference}"),
        reason=note,
        metadata={"approval_reference": approval.reference, **evidence},
    )
    _complete_execution(approval, executor_user, executor_employee, note, evidence)
    return subscription
