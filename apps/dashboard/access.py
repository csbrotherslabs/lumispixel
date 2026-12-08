"""Role presets and studio-safe authorization helpers for the Business Hub.

UI visibility is deliberately not part of this module: callers must authorize a
request and scope every queryset on the server.
"""
from dataclasses import dataclass
from functools import cached_property
from apps.dashboard.permission_catalog import ACTIONS, PERMISSIONS, PROTECTED, SCOPES, DELEGABLE_SCOPES

from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Exists, F, OuterRef, Q, QuerySet

from apps.dashboard.models import StudioMembership


ROLE_PERMISSIONS = {
    StudioMembership.Role.OWNER: frozenset({
        "business_data", "clients", "galleries", "bookings", "schedule", "team",
        "financials", "growth", "analytics", "settings", "billing", "ai",
        "manage_members", "assign_owner", "ownership_transfer",
    }),
    StudioMembership.Role.MANAGER: frozenset({
        "clients", "galleries", "bookings", "schedule", "team", "analytics", "ai",
        "manage_members", "assignments",
    }),
    StudioMembership.Role.PHOTOGRAPHER: frozenset({
        "clients", "galleries", "bookings", "schedule", "ai", "delivery",
        "personal_performance",
    }),
}

ROLE_SUMMARIES = {
    StudioMembership.Role.OWNER: "Full Business Hub access, including Team, Financials, Growth, Analytics, Settings, Billing, and all business data.",
    StudioMembership.Role.MANAGER: "Operational access to permitted Clients, Galleries, Bookings, Schedule, Team assignments, operational analytics, and AI tools. No Billing, subscription management, ownership transfer, or unrestricted company settings.",
    StudioMembership.Role.PHOTOGRAPHER: "Access only to assigned bookings, assigned clients, assigned galleries, personal schedule, AI culling and editing, allowed delivery actions, and personal performance.",
}


@dataclass(frozen=True)
class StudioAccess:
    studio: object
    role: str
    membership: StudioMembership | None = None

    @cached_property
    def configured_grants(self):
        """One consistent grant snapshot for this already resolved access object."""
        if self.membership is None or not self.membership.access_role_id:
            return {}
        return dict(self.membership.access_role.grants.values_list("permission", "scope"))

    @cached_property
    def grants(self):
        if self.membership is None:
            return {p: "all" for p in PERMISSIONS}
        member = self.membership
        if member.status != StudioMembership.Status.ACTIVE or member.studio_id != self.studio.pk or member.role == StudioMembership.Role.OWNER:
            return {}
        if not member.access_role_id:
            return {p: "assigned" if self.role == StudioMembership.Role.PHOTOGRAPHER else "all"
                    for p in ROLE_PERMISSIONS.get(self.role, ()) if p not in PROTECTED}
        role = member.access_role
        if role.studio_id != self.studio.pk or role.archived or role.code == "owner":
            return {}
        # During the compatibility rollout, grants can restrict but never expand
        # legacy access. Full custom-role activation follows endpoint auditing.
        legacy = ROLE_PERMISSIONS.get(self.role, ())
        expected = "assigned" if self.role == StudioMembership.Role.PHOTOGRAPHER else "all"
        configured = self.configured_grants
        if getattr(role, "explicit_authorization", False):
            grants = {p: scope for p, scope in configured.items()
                      if p in DELEGABLE_SCOPES and scope in DELEGABLE_SCOPES[p]}
            # Operations without audited independent scope still retain the
            # legacy boundary, and owner-only privileges never delegate.
            grants.update({p: scope for p, scope in configured.items()
                if p in legacy and p not in PROTECTED and p not in DELEGABLE_SCOPES and scope == expected})
            for permission in ACTIONS:
                module = permission.split(".", 1)[0]
                if module in grants and configured.get(permission) == grants[module]:
                    grants[permission] = grants[module]
            return grants
        grants = {p: scope for p, scope in configured.items()
                  if p in legacy and p not in PROTECTED and scope == expected}
        for permission in ACTIONS:
            module = permission.split(".", 1)[0]
            if module in grants and configured.get(permission) == expected:
                grants[permission] = expected
        return grants

    @cached_property
    def configured_action_modules(self):
        if self.membership is None or not self.membership.access_role_id:
            return frozenset()
        return frozenset(p.split(".", 1)[0] for p in
                         self.configured_grants
                         if p in ACTIONS)

    def allows_action(self, permission):
        if permission not in ACTIONS:
            return False
        module = permission.split(".", 1)[0]
        if not self.allows(module):
            return False
        if self.membership is None:
            return self.allows(permission)
        if self.membership.access_role_id and getattr(self.membership.access_role, "explicit_authorization", False):
            return self.allows(permission)
        if module not in self.configured_action_modules:
            # Existing module-only roles retain their current behavior.
            return True
        return self.allows(permission)

    @cached_property
    def effective_permissions(self):
        """Include inherited actions, but never advertise explicitly denied ones."""
        return sorted(set(self.grants) | {p for p in ACTIONS if self.allows_action(p)})

    def allows_view(self, module):
        permission = f"{module}.view"
        return self.allows(module) and (permission not in ACTIONS or self.allows_action(permission))

    def scope(self, permission):
        return self.grants.get(permission, "none")

    def allows(self, permission):
        return self.scope(permission) != "none"


def studio_account_eligible(user):
    return bool(user.is_authenticated and getattr(user, "can_login", False)
                and getattr(user, "email_verified", False)
                and not getattr(user, "required_password_reset", True))


def _access_from_membership(membership):
    """Validate a selected, already-loaded membership before constructing access."""
    if membership.status != StudioMembership.Status.ACTIVE or membership.role == StudioMembership.Role.OWNER:
        raise PermissionDenied
    if membership.access_role_id and (
        membership.access_role.studio_id != membership.studio_id
        or membership.access_role.archived or membership.access_role.code == "owner"
    ):
        raise PermissionDenied
    return StudioAccess(membership.studio, membership.role, membership)


def access_for(user, *, studio=None, require=None):
    """Resolve active access for an explicitly authorized studio or legacy default."""
    if not studio_account_eligible(user):
        raise PermissionDenied
    owned = getattr(user, "photographer_profile", None)
    if owned is not None and (studio is None or studio.pk == owned.pk):
        access = StudioAccess(owned, StudioMembership.Role.OWNER)
    else:
        memberships = StudioMembership.objects.select_related("studio", "access_role").filter(
            user=user, status=StudioMembership.Status.ACTIVE
        )
        if studio is not None:
            memberships = memberships.filter(studio=studio)
        membership = memberships.first()
        if membership is None:
            raise PermissionDenied
        access = _access_from_membership(membership)
    if require and not access.allows(require):
        raise PermissionDenied
    return access


def scope_assigned(queryset: QuerySet, access: StudioAccess):
    """Studio-scope records and restrict photographers to explicit assignments.

    The assignment relation is unique per membership/record pair, so this scope
    does not need DISTINCT. Keeping the queryset non-distinct is important for
    callers that add select_for_update(): PostgreSQL rejects FOR UPDATE on a
    DISTINCT query even though SQLite accepts it.
    """
    from .tenant_integrity import consistent
    queryset = consistent(queryset.filter(photographer=access.studio))
    kind = queryset.model._meta.model_name
    module = {"client": "clients", "clientsession": "bookings", "gallery": "galleries"}.get(kind)
    if module and not access.allows_view(module):
        return queryset.none()
    if module and access.scope(module) == "assigned":
        if access.membership is None:
            raise PermissionDenied
        queryset = queryset.filter(assigned_members=access.membership)
    elif module and access.scope(module) != "all":
        return queryset.none()
    return queryset


def validate_assignment(membership, record):
    if membership.studio_id != record.photographer_id:
        raise ValidationError("The member and assigned record must belong to the same studio.")


def request_studio_access(request, *, studio_id=None, require=None):
    """Bind one authorized tenant to a request; never fall back from an explicit ID.

    Only server-side routing should supply studio_id. A session preference is
    not an authorization credential. Repeated calls cannot change tenants.
    """
    from apps.accounts.models import PhotographerProfile

    existing = getattr(request, "studio_access", None)
    if existing is not None:
        if studio_id is not None and str(existing.studio.pk) != str(studio_id):
            raise PermissionDenied
        if require and not existing.allows(require):
            raise PermissionDenied
        return existing
    studio = None
    if studio_id is not None:
        try:
            studio_id = int(studio_id)
        except (TypeError, ValueError, OverflowError):
            raise PermissionDenied from None
        if not 0 < studio_id <= 9223372036854775807:
            raise PermissionDenied
        studio = PhotographerProfile.objects.filter(pk=studio_id).first()
        if studio is None:
            raise PermissionDenied
    access = access_for(request.user, studio=studio, require=require)
    request.studio_access = access
    request.studio = access.studio
    return access


def available_studio_accesses(user):
    """Enumerate valid workspaces without treating membership as global access."""
    if not studio_account_eligible(user):
        return []
    result = []
    owned = getattr(user, "photographer_profile", None)
    if owned is not None:
        result.append(StudioAccess(owned, StudioMembership.Role.OWNER))
    memberships = StudioMembership.objects.filter(
        user=user, status=StudioMembership.Status.ACTIVE
    ).select_related("studio", "access_role").order_by("studio_id")
    for membership in memberships:
        if owned is not None and membership.studio_id == owned.pk:
            continue
        try:
            # The active membership, studio and custom role are already
            # selected in the single user-scoped query above.
            result.append(_access_from_membership(membership))
        except PermissionDenied:
            continue
    return result


def scope_leads(queryset, access):
    """Leads have no assignment relation; never grant studio-wide leads to assigned-only staff."""
    from .tenant_integrity import consistent
    queryset = consistent(queryset.filter(photographer=access.studio))
    return queryset if access.allows_view("clients") and access.scope("clients") == "all" else queryset.none()


def scope_client_tasks(queryset, access):
    from apps.clients.models import Client
    from .tenant_integrity import consistent
    queryset = consistent(queryset.filter(photographer=access.studio))
    if not access.allows_view("clients"):
        return queryset.none()
    if access.scope("clients") != "all":
        queryset = queryset.filter(client__in=scope_assigned(Client.objects.all(), access), lead__isnull=True)
    return queryset
