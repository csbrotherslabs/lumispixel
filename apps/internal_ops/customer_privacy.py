"""IW6.4 purpose-limited customer reads. No writes, tenant access or raw ORM output."""
from dataclasses import dataclass
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db.models import Q

from apps.accounts.models import User
from .access import Capability, fresh_capability_actor, has_capability
from .customer_identity import _facts, _member_rows
from .audit_permissions import _customer_view_events_for_current
from .support_permissions import visible_tickets
from .models import SupportTicket


def _customer_scope(user_id):
    if not isinstance(user_id, UUID):
        raise ValueError("A platform UUID is required")
    return _facts().filter(pk=user_id).filter(
        Q(client_profile__isnull=False) | Q(photographer_profile__isnull=False) | Q(has_member=True))


def _resolve(actor, user_id, *extra):
    current = fresh_capability_actor(actor, Capability.CUSTOMER_READ, *extra)
    row = _customer_scope(user_id).values("pk", "photographer_profile__pk").first()
    if row is None:
        return current, None
    return current, row


def customer_profile(actor, user_id):
    """Allowlisted values only. Absence/noncustomer is concealed as None.

    Authorization before querying target. Private/security fields are not selected
    unless permitted. Contact is deliberately retained for authorized support.
    """
    current = fresh_capability_actor(actor, Capability.CUSTOMER_READ)
    fields = ["pk", "email", "first_name", "last_name", "date_joined",
              "account_status", "is_active", "client_profile__pk",
              "photographer_profile__pk", "has_member"]
    private = has_capability(current, Capability.CUSTOMER_PRIVATE_READ)
    security = has_capability(current, Capability.CUSTOMER_SECURITY_READ)
    if private:
        fields.extend(("last_active_workspace", "client_profile__marketing_emails"))
    if security:
        fields.extend(("email_verified", "email_verified_at", "required_password_reset", "last_login"))
    row = _customer_scope(user_id).values(*fields).first()
    if row is None:
        return None
    from .customer_identity import classify
    result = {
        "user_id": row["pk"], "email": row["email"], "first_name": row["first_name"],
        "last_name": row["last_name"], "date_joined": row["date_joined"],
        "account_status": row["account_status"], "is_active": row["is_active"],
        "classification": classify(client=row["client_profile__pk"] is not None,
                                   owner=row["photographer_profile__pk"] is not None,
                                   member=row["has_member"]).value,
        "owned_workspace_id": row["photographer_profile__pk"],
        "has_qualifying_membership": row["has_member"],
    }
    if private:
        result["private"] = {"last_workspace": row["last_active_workspace"],
                             "marketing_emails": row["client_profile__marketing_emails"]}
    if security:
        result["security"] = {key: row[key] for key in (
            "email_verified", "email_verified_at", "required_password_reset", "last_login")}
    return result


@dataclass(frozen=True)
class WorkspaceRelationship:
    workspace_id: int
    relationship: str


def _workspace_id(workspace_id):
    if type(workspace_id) is not int or workspace_id < 1:
        raise ValueError("A positive workspace ID is required")


def customer_workspace(actor, user_id, workspace_id):
    """Relationship only; does not grant access to studio records or resources."""
    current, row = _resolve(actor, user_id, Capability.PHOTOGRAPHER_READ)
    _workspace_id(workspace_id)
    if row is None:
        return None
    if row["photographer_profile__pk"] == workspace_id:
        return WorkspaceRelationship(workspace_id, "owner")
    if _member_rows().filter(user_id=user_id, studio_id=workspace_id).exists():
        return WorkspaceRelationship(workspace_id, "member")
    return None


def customer_resource_workspace(actor, user_id, workspace_id, *, capability):
    """Customer-360 resource data must be owner-attributed AND domain-authorized.
    Specialist modules retain their separate existing access; no PII bridge.
    """
    try:
        capability = Capability(capability)
    except (TypeError, ValueError):
        raise PermissionDenied
    if capability not in (Capability.AI_READ, Capability.STORAGE_READ, Capability.BILLING_READ):
        raise PermissionDenied
    current, row = _resolve(actor, user_id, Capability.PHOTOGRAPHER_READ, capability)
    _workspace_id(workspace_id)
    if row is None or row["photographer_profile__pk"] != workspace_id:
        return None
    return WorkspaceRelationship(workspace_id, "owner")


def customer_support_summary(actor, user_id):
    current, row = _resolve(actor, user_id)
    if row is None:
        return None
    # Preserve assigned queue scope, including for executive department staff
    # without SUPPORT_MANAGE. No ticket body, free text or unrelated records.
    tickets = visible_tickets(current).filter(requester_id=user_id)
    return {"open_count": tickets.exclude(status__in=(SupportTicket.Status.RESOLVED,
                                                       SupportTicket.Status.CLOSED)).count(),
            "recent": tuple(tickets.order_by("-created_at", "-pk").values("pk", "status")[:8])}


def customer_audit_history(actor, user_id, *, size=10):
    current, row = _resolve(actor, user_id)
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError("Audit page size must be in 1..100")
    if row is None:
        return None
    return tuple({"event_id": event["pk"], "actor_id": event["actor_id"],
                  "created_at": event["created_at"], "summary": "Viewed customer account"}
                 for event in _customer_view_events_for_current(current, user_id).values("pk", "actor_id", "created_at")[:size])
