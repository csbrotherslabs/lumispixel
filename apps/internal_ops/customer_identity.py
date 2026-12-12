"""IW6 operational identity v1; read-only, authorized, not wired into legacy views.

User UUID is canonical. Profile ownership and delegated membership are independent.
This service returns minimal facts, not workspace authorization or tenant content.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db.models import Case, Count, Exists, F, OuterRef, Q, Subquery, Value, When, BooleanField
from django.db.models.functions import Lower

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.dashboard.models import StudioMembership
from .access import Capability, has_capability

POPULATION_KEY = "iw6.operational_customer"
POPULATION_VERSION = 1
LEGACY_POPULATION_KEY = "customer.registered"
LEGACY_POPULATION_VERSION = 1


class CustomerClass(StrEnum):
    CLIENT_ONLY = "client_only"
    PHOTOGRAPHER_ONLY = "photographer_only"
    DUAL_PROFILE = "dual_profile"
    MEMBERSHIP_ONLY = "membership_only"
    NONCUSTOMER = "noncustomer"


class IdentityFilter(StrEnum):
    ALL = "all"
    CLIENT = "client"
    PHOTOGRAPHER = "photographer"
    CLIENT_ONLY = "client_only"
    PHOTOGRAPHER_ONLY = "photographer_only"
    DUAL_PROFILE = "dual_profile"
    MEMBERSHIP_ONLY = "membership_only"
    MEMBER = "member"


def classify(*, client: bool, owner: bool, member: bool) -> CustomerClass:
    if client and owner:
        return CustomerClass.DUAL_PROFILE
    if client:
        return CustomerClass.CLIENT_ONLY
    if owner:
        return CustomerClass.PHOTOGRAPHER_ONLY
    if member:
        return CustomerClass.MEMBERSHIP_ONLY
    return CustomerClass.NONCUSTOMER


@dataclass(frozen=True)
class Identity:
    user_id: UUID
    date_joined: datetime
    client_profile_id: int | None
    owned_workspace_id: int | None
    has_qualifying_membership: bool
    account_status: str
    is_active: bool

    @property
    def classification(self):
        return classify(client=self.client_profile_id is not None,
                        owner=self.owned_workspace_id is not None,
                        member=self.has_qualifying_membership)

    @property
    def in_legacy_population(self):
        return self.client_profile_id is not None or self.owned_workspace_id is not None


@dataclass(frozen=True)
class IdentityCursor:
    """Trusted service-layer value; not a serialized or signed HTTP cursor."""
    filter: IdentityFilter
    date_joined: datetime
    user_id: UUID


@dataclass(frozen=True)
class IdentityPage:
    rows: tuple[Identity, ...]
    next_cursor: IdentityCursor | None


@dataclass(frozen=True)
class MembershipFact:
    membership_id: int
    workspace_id: int
    role: str
    status: str
    qualifies: bool


@dataclass(frozen=True)
class MembershipPage:
    rows: tuple[MembershipFact, ...]
    next_after_id: int | None


def _authorize(actor):
    # Reload the assignment: don't trust cached role or employee status.
    if not getattr(actor, "is_authenticated", False) or not getattr(actor, "pk", None):
        raise PermissionDenied
    current = User.objects.select_related("employee_profile__role", "employee_profile__department").filter(pk=actor.pk).first()
    if current is None or not has_capability(current, Capability.CUSTOMER_READ):
        raise PermissionDenied


def _qualifying():
    return (Q(user__isnull=False, status=StudioMembership.Status.ACTIVE,
              role__in=(StudioMembership.Role.MANAGER, StudioMembership.Role.PHOTOGRAPHER))
            & (Q(access_role__isnull=True) |
               (Q(access_role__studio_id=F("studio_id"), access_role__archived=False)
                & ~Q(access_role__code="owner"))))


def _member_rows():
    return StudioMembership.objects.filter(_qualifying()).order_by()


def _facts():
    return User.objects.order_by().annotate(
        has_member=Exists(_member_rows().filter(user_id=OuterRef("pk"))))


def _project(qs):
    return tuple(Identity(user_id=row["pk"], date_joined=row["date_joined"],
                          client_profile_id=row["client_profile__pk"],
                          owned_workspace_id=row["photographer_profile__pk"],
                          has_qualifying_membership=row["has_member"],
                          account_status=row["account_status"], is_active=row["is_active"])
                 for row in qs.values("pk", "date_joined", "client_profile__pk",
                                     "photographer_profile__pk", "has_member",
                                     "account_status", "is_active"))


def _one(qs):
    rows = _project(qs[:1])
    return rows[0] if rows and rows[0].classification != CustomerClass.NONCUSTOMER else None


def identity_for(actor, user_id):
    """Resolve exact platform UUID; absent/noncustomer returns None."""
    _authorize(actor)
    if not isinstance(user_id, UUID):
        raise ValueError("A platform UUID is required")
    return _one(_facts().filter(pk=user_id))


def identity_by_email(actor, email):
    """Exact case-insensitive lookup using existing Lower(email) uniqueness.
    No fuzzy matching, alias inference or CRM/invitation-email matching.
    """
    _authorize(actor)
    if not isinstance(email, str) or not email.strip() or len(email.strip()) > 254:
        raise ValueError("A bounded email is required")
    return _one(_facts().alias(normalized_email=Lower("email")).filter(
        normalized_email=Lower(Value(email.strip()))))


def _page_size(size):
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError("Page size must be an integer in 1..100")


def _candidates(queryset, size, after):
    # Each branch contributes at most K+1 distinct user keys. The union of
    # these prefixes contains the global K+1 prefix even with overlapping branches.
    if after is not None:
        queryset = queryset.filter(
            Q(user__date_joined__lt=after.date_joined) |
            Q(user__date_joined=after.date_joined, user_id__lt=after.user_id))
    queryset = queryset.order_by("-user__date_joined", "-user_id").values_list(
        "user__date_joined", "user_id")
    return list(queryset[:size+1])


def _membership_candidates(size, after, *, membership_only=False):
    """Start from qualifying membership rows, not an ordered global User join.

    A scalar PK lookup supplies the canonical registration date. DISTINCT is
    applied before LIMIT so multiple memberships never consume page slots.
    Profile exclusions use existence predicates on the linked user key.
    """
    qs = _member_rows()
    if membership_only:
        qs = qs.filter(~Exists(ClientProfile.objects.filter(user_id=OuterRef("user_id"))),
                       ~Exists(PhotographerProfile.objects.filter(user_id=OuterRef("user_id"))))
    date_lookup = User.objects.filter(pk=OuterRef("user_id")).order_by().values("date_joined")[:1]
    qs = qs.annotate(member_joined=Subquery(date_lookup))
    if after is not None:
        qs = qs.filter(Q(member_joined__lt=after.date_joined) |
                       Q(member_joined=after.date_joined, user_id__lt=after.user_id))
    return list(qs.order_by("-member_joined", "-user_id").values_list(
        "member_joined", "user_id").distinct()[:size+1])


def identity_page(actor, *, kind=IdentityFilter.ALL, size=50, after=None):
    """Bounded candidates from profile/membership grains, then hydrate selected IDs.

    No global counts or subscription joins. HTTP signing/filter binding belongs
    to the future directory adapter. Current-state keyset, not a snapshot.
    """
    _authorize(actor)
    _page_size(size)
    kind = IdentityFilter(kind)
    if after is not None and (not isinstance(after, IdentityCursor) or after.filter != kind
                             or not isinstance(after.user_id, UUID)
                             or not isinstance(after.date_joined, datetime)
                             or after.date_joined.utcoffset() is None):
        raise ValueError("Invalid identity cursor")
    clients = ClientProfile.objects.all()
    owners = PhotographerProfile.objects.all()
    branches = []
    if kind == IdentityFilter.ALL:
        branches = [clients, owners]
    elif kind == IdentityFilter.CLIENT:
        branches = [clients]
    elif kind == IdentityFilter.PHOTOGRAPHER:
        branches = [owners]
    elif kind == IdentityFilter.CLIENT_ONLY:
        branches = [clients.filter(user__photographer_profile__isnull=True)]
    elif kind == IdentityFilter.PHOTOGRAPHER_ONLY:
        branches = [owners.filter(user__client_profile__isnull=True)]
    elif kind == IdentityFilter.DUAL_PROFILE:
        branches = [owners.filter(user__client_profile__isnull=False)]
    keys = {key for qs in branches for key in _candidates(qs, size, after)}
    if kind in (IdentityFilter.ALL, IdentityFilter.MEMBER, IdentityFilter.MEMBERSHIP_ONLY):
        keys.update(_membership_candidates(size, after,
                    membership_only=kind == IdentityFilter.MEMBERSHIP_ONLY))
    keys = sorted(keys, reverse=True)
    selected = keys[:size]
    # Recheck current classification after candidate selection. Concurrent
    # changes can shorten a page; a cursor still advances past selected keys.
    facts = {row.user_id: row for row in _project(_facts().filter(pk__in=[pk for _, pk in selected]))}
    def matches(row):
        if row.classification == CustomerClass.NONCUSTOMER:
            return False
        if kind == IdentityFilter.ALL:
            return True
        if kind == IdentityFilter.CLIENT:
            return row.client_profile_id is not None
        if kind == IdentityFilter.PHOTOGRAPHER:
            return row.owned_workspace_id is not None
        if kind == IdentityFilter.MEMBER:
            return row.has_qualifying_membership
        return row.classification.value == kind.value
    rows = tuple(facts[pk] for _, pk in selected if pk in facts and matches(facts[pk]))
    cursor = IdentityCursor(kind, *selected[-1]) if len(keys) > size else None
    return IdentityPage(rows, cursor)


def membership_page(actor, user_id, *, size=50, after_id=None):
    """Linked relationship facts, including nonqualifying history/status.
    Only current operational identities are resolvable; no invitation PII.
    Ownership is reported by Identity.owned_workspace_id, not member role.
    """
    _authorize(actor)
    _page_size(size)
    if not isinstance(user_id, UUID):
        raise ValueError("A platform UUID is required")
    if after_id is not None and (type(after_id) is not int or after_id < 1):
        raise ValueError("Invalid membership cursor")
    if _one(_facts().filter(pk=user_id)) is None:
        return None
    qs = StudioMembership.objects.filter(user_id=user_id)
    if after_id is not None:
        qs = qs.filter(pk__gt=after_id)
    rows = list(qs.annotate(qualifies=Case(When(_qualifying(), then=Value(True)),
                                         default=Value(False), output_field=BooleanField()))
                .order_by("pk").values_list("pk", "studio_id", "role", "status", "qualifies")[:size+1])
    return MembershipPage(tuple(MembershipFact(*row) for row in rows[:size]),
                          rows[size-1][0] if len(rows)>size else None)


def population_counts(actor):
    """One SQL statement for internally consistent population reconciliation.

    Full population aggregate: background/explicit reconciliation only, not
    directory or dashboard request path. Counts do not represent historical state.
    """
    _authorize(actor)
    c, p, m = Q(client_profile__isnull=False), Q(photographer_profile__isnull=False), Q(has_member=True)
    return _facts().aggregate(
        legacy=Count("pk", filter=c|p), operational=Count("pk", filter=c|p|m),
        client_only=Count("pk", filter=c&~p), photographer_only=Count("pk", filter=p&~c),
        dual_profile=Count("pk", filter=c&p), membership_only=Count("pk", filter=~c&~p&m),
        client_profiles=Count("pk", filter=c), photographer_profiles=Count("pk", filter=p),
        member_accounts=Count("pk", filter=m), noncustomer=Count("pk", filter=~c&~p&~m))


def membership_diagnostics(actor):
    """Aggregate-only exceptions, separate statement from population counts.
    Legitimate owner marker rows are not delegated membership or exceptions.
    No mutation/repair. Unknown status is explicitly counted.
    """
    _authorize(actor)
    active = Q(status=StudioMembership.Status.ACTIVE)
    valid = _qualifying()
    owner_marker = (active & Q(user__isnull=False, role=StudioMembership.Role.OWNER,
                              user_id=F("studio__user_id"))
                    & (Q(access_role__isnull=True) |
                       Q(access_role__studio_id=F("studio_id"), access_role__archived=False,
                         access_role__code="owner")))
    return StudioMembership.objects.order_by().aggregate(
        active_rows=Count("pk", filter=active),
        qualifying_rows=Count("pk", filter=valid),
        owner_markers=Count("pk", filter=owner_marker),
        invalid_active_rows=Count("pk", filter=active&~valid&~owner_marker),
        unknown_status_rows=Count("pk", filter=~Q(status__in=StudioMembership.Status.values)))
