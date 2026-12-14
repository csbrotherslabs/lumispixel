"""Governed account state changes. Off by default until deployment acceptance.

Restriction retains existing can_login semantics; suspension disables Django
authentication. Every execution increments a session generation. This is not
revocation of public/guest gallery URLs, external tokens or in-flight requests.
"""
from uuid import UUID
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from .access import Capability, fresh_capability_actor, has_capability
from .approval_validation import request_digest
from .customer_action_policy import lifecycle_request_preflight, lifecycle_review_preflight, _TRANSITIONS
from .governance import create_approval, record_audit
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole, InternalAuditEvent

CREATION_ACTION="internal.customer.lifecycle.request"
EXECUTION_ACTION="internal.customer.lifecycle.execute"

def enabled():
    return getattr(settings,"IW610_LIFECYCLE_ENABLED",False) is True

def _enabled():
    if not enabled():
        raise PermissionDenied("Lifecycle controls are disabled.")

def _lock_users_and_assignments(ids, department_id=None):
    """Serialize with ordinary row updates to account, assignment and grants.
    Lock order: approval (if existing), users, employee rows, roles, departments.
    PostgreSQL is the supported mutation backend.
    """
    from django.db import connection
    if connection.vendor!="postgresql":
        raise PermissionDenied("Lifecycle execution requires PostgreSQL.")
    from .employee_services import _lock_provisioning
    _lock_provisioning()
    users={u.pk:u for u in User.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
    if len(users)!=len(set(ids)):
        raise PermissionDenied("Lifecycle identities are unavailable.")
    profiles=list(EmployeeProfile.objects.select_for_update().filter(user_id__in=ids).order_by("pk"))
    list(InternalRole.objects.select_for_update().filter(pk__in={p.role_id for p in profiles if p.role_id}).order_by("pk").values_list("pk",flat=True))
    departments={p.department_id for p in profiles if p.department_id}
    if department_id:
        departments.add(department_id)
    list(Department.objects.select_for_update().filter(pk__in=departments).order_by("pk").values_list("pk",flat=True))
    return users

def available_transitions(status,is_active):
    # Refuse inconsistent rows; repair is a separate governed operation.
    if is_active != (status in (User.AccountStatus.ACTIVE,User.AccountStatus.RESTRICTED)):
        return []
    return [(desired,dict(User.AccountStatus.choices)[desired])
            for before,desired in sorted(_TRANSITIONS) if before==status]

@transaction.atomic
def request_lifecycle(actor,user_id,*,expected_status,desired_status,expected_is_active,reason):
    _enabled()
    if not isinstance(user_id,UUID):
        raise ValueError("A customer UUID is required.")
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_LIFECYCLE_REQUEST)
    department=Department.objects.filter(code="executive",is_active=True).first()
    if department is None:
        raise PermissionDenied("Executive review is unavailable.")
    users=_lock_users_and_assignments([current.pk,user_id],department.pk)
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_LIFECYCLE_REQUEST)
    target=users[user_id]
    intent=lifecycle_request_preflight(current,user_id,expected_status=expected_status,
        desired_status=desired_status,expected_is_active=expected_is_active,reason=reason)
    if desired_status not in dict(available_transitions(target.account_status,target.is_active)):
        raise ValueError("Unsupported or inconsistent account state.")
    # Reject simultaneous pending/approved dedicated requests for same target.
    if ApprovalRequest.objects.filter(kind=ApprovalRequest.Kind.ACCOUNT_RESTRICTION,
        target_type="accounts.User",target_id=str(user_id),status__in=("pending","approved"),
        proposed_changes__policy_version=1).exists():
        raise ValueError("A lifecycle request is already awaiting review or execution.")
    approval=create_approval(requester_user=current,requester_employee=getattr(current,"employee_profile",None),
        kind=ApprovalRequest.Kind.ACCOUNT_RESTRICTION,risk_level=ApprovalRequest.Risk.HIGH,
        title="Customer account status change",reason=intent.reason,target_type="accounts.User",
        target_id=str(user_id),proposed_changes=intent.proposed_changes(),approver_department=department)
    record_audit(actor=getattr(current,"employee_profile",None),category="security",
        action=CREATION_ACTION,target_type="approval_request",target_id=approval.reference,
        summary="Created governed customer lifecycle request",metadata={
            "request_digest":request_digest(approval),"target_generation":target.session_generation,
            "target_updated_at":target.updated_at.isoformat()})
    return approval

def _creation_matches(approval,target):
    return InternalAuditEvent.objects.filter(category="security",action=CREATION_ACTION,
        target_type="approval_request",target_id=approval.reference,
        metadata__request_digest=request_digest(approval),
        metadata__target_generation=target.session_generation,
        metadata__target_updated_at=target.updated_at.isoformat()).exists()

def can_open_execution(actor,approval):
    # A display hint only; executor repeats all checks after locking.
    return (enabled() and has_capability(actor,Capability.CUSTOMER_LIFECYCLE_EXECUTE)
        and approval.kind==ApprovalRequest.Kind.ACCOUNT_RESTRICTION and approval.status==ApprovalRequest.Status.APPROVED
        and approval.proposed_changes.get("policy_version")==1
        and actor.pk not in (approval.requester_user_id,approval.reviewed_by_user_id)
        and InternalAuditEvent.objects.filter(category="security",action=CREATION_ACTION,
            target_type="approval_request",target_id=approval.reference).exists()) if isinstance(approval.proposed_changes,dict) else False

@transaction.atomic
def execute_lifecycle(actor,approval_id,*,note):
    _enabled()
    if not isinstance(approval_id,UUID):
        raise ValueError("An approval UUID is required.")
    if not isinstance(note,str) or not note.strip() or len(note)>4000:
        raise ValueError("A bounded execution note is required.")
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_LIFECYCLE_EXECUTE)
    approval=ApprovalRequest.objects.select_for_update().filter(pk=approval_id).first()
    if approval is None or approval.kind!=ApprovalRequest.Kind.ACCOUNT_RESTRICTION or approval.status!=ApprovalRequest.Status.APPROVED:
        raise PermissionDenied("Approved lifecycle request unavailable.")
    try:
        user_id=UUID(approval.target_id)
    except (ValueError,TypeError,AttributeError):
        raise PermissionDenied("Invalid lifecycle target.")
    if not approval.requester_user_id or not approval.reviewed_by_user_id:
        raise PermissionDenied("Independent review required.")
    users=_lock_users_and_assignments([current.pk,approval.requester_user_id,approval.reviewed_by_user_id,user_id],approval.approver_department_id)
    intent=lifecycle_review_preflight(actor,approval.pk)
    target=users[user_id]
    if not _creation_matches(approval,target):
        raise ValueError("Request is stale or lacks dedicated lifecycle evidence; submit a replacement.")
    if intent.desired_status not in dict(available_transitions(target.account_status,target.is_active)):
        raise ValueError("Unsupported or inconsistent account state.")
    if target.session_generation>=2**63-1:
        raise ValueError("Session generation limit reached.")
    target.account_status=intent.desired_status
    target.is_active=intent.desired_status!=User.AccountStatus.SUSPENDED
    target.session_generation+=1
    # Conditional write guards the reviewed state even if another writer is
    # not using the lifecycle service; row lock covers the transaction.
    changed=User.objects.filter(pk=target.pk,account_status=intent.expected_status,
        is_active=intent.expected_is_active,session_generation=target.session_generation-1,
        updated_at=target.updated_at).update(account_status=target.account_status,is_active=target.is_active,
        session_generation=target.session_generation,updated_at=timezone.now())
    if changed!=1:
        raise ValueError("Customer state changed.")
    current=fresh_capability_actor(actor,Capability.CUSTOMER_READ,Capability.CUSTOMER_LIFECYCLE_EXECUTE)
    record_audit(actor=getattr(current,"employee_profile",None),category="customer",action=EXECUTION_ACTION,
        target_type="accounts.User",target_id=str(target.pk),summary="Executed governed account status change",
        reason=note.strip(),metadata={"approval_reference":approval.reference,"before_status":intent.expected_status,
            "after_status":intent.desired_status,"executor_user_id":str(current.pk),
            "session_generation":target.session_generation})
    from .resource_operations import _complete_execution
    _complete_execution(approval,current,getattr(current,"employee_profile",None),note,
        {"before_status":intent.expected_status,"after_status":intent.desired_status,
         "session_generation":target.session_generation})
    return target
