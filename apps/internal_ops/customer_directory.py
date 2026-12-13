"""IW6.6: count-free, authorized live directory with bounded candidate hydration.

Search predicates are isolated by source grain, not ORs across subscription joins.
The final projection is an explicit allowlist. Cursors carry navigation only.
"""
from datetime import date, datetime
from hashlib import sha256
import re
from types import SimpleNamespace
from uuid import UUID

from django.core import signing
from django.core.exceptions import ValidationError
from django.db.models import Q, Value
from django.db.models.functions import Lower
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from .customer_command import FILTERS, command_snapshot, live_cohort
from .customer_identity import classify, _member_rows

PAGE_SIZE = 50
CURSOR_SALT = "internal.customer.directory.v1"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TYPES = {
    "all": None, "client": "client_profiles", "photographer": "photographer_profiles",
    "client_only": "client_only", "photographer_only": "photographer_only",
    "dual_profile": "dual_profile", "membership_only": "membership_only",
    "member": "member_accounts",
}
TYPE_LABELS = {
    "all": "All account types", "client": "Clients (including dual)",
    "photographer": "Photographers (including dual)", "client_only": "Client only",
    "photographer_only": "Photographer only", "dual_profile": "Dual profile",
    "membership_only": "Membership only", "member": "Qualifying studio members",
}
SORTS = {"newest": ("-date_joined", "-pk"), "oldest": ("date_joined", "pk")}
WORKSPACES = {"all": None, "individual": "individual", "studio": "studio", "unknown": "business_unknown"}
OWNER_COHORTS = frozenset(("photographer_profiles", "individual", "studio", "business_unknown",
                          "owner_onboarding_incomplete", "member_accounts"))


def _search(qs, term, ids=None):
    if not term:
        return qs
    try:
        pk = UUID(term)
    except ValueError:
        pk = None
    if pk is not None:
        return qs.filter(pk=pk)
    if EMAIL.fullmatch(term):
        return qs.alias(directory_email=Lower("email")).filter(directory_email=Lower(Value(term)))
    # Prefix for short inputs; literal case-insensitive substring otherwise.
    lookup = "istartswith" if len(term) < 3 else "icontains"
    def matches(fields):
        result = Q(pk__in=[])
        for field in fields:
            result |= Q(**{field+"__"+lookup: term})
        return result
    account_match = matches(("email", "first_name", "last_name"))
    parts = term.split()
    if len(parts) == 2 and all(len(part) >= 3 for part in parts):
        account_match |= Q(first_name__icontains=parts[0], last_name__icontains=parts[1])
    accounts = User.objects.filter(account_match).order_by().values_list("pk", flat=True)
    clients = ClientProfile.objects.filter(matches(("display_name",))).order_by().values_list("user_id", flat=True)
    owners = PhotographerProfile.objects.filter(matches(("display_name", "business_name"))).order_by().values_list("user_id", flat=True)
    if ids is not None:
        accounts=accounts.filter(pk__in=ids)
        clients=clients.filter(user_id__in=ids)
        owners=owners.filter(user_id__in=ids)
    return qs.filter(pk__in=accounts.union(clients, owners, all=True))


def _options(request, legacy):
    q = request.GET.get("q", "").strip()
    if len(q) > 254 or any(ord(c) < 32 for c in q):
        raise ValueError("Search must be at most 254 characters, without control characters.")
    kind = request.GET.get("type", "all").strip().lower()
    status = request.GET.get("status", "all").strip().lower()
    sort = request.GET.get("sort", "newest")
    workspace = request.GET.get("workspace", "all")
    if kind not in TYPES or (legacy and kind == "membership_only"):
        raise ValueError("Unsupported account type.")
    if status not in ("all", "unknown", *User.AccountStatus.values):
        raise ValueError("Unsupported account status.")
    if sort not in SORTS or workspace not in WORKSPACES:
        raise ValueError("Unsupported sort or workspace type.")
    return q, kind, status, sort, workspace


def _cursor_scope(request, order):
    params = request.GET.copy()
    params.pop("cursor", None)
    return sha256(repr((request.path_info, str(request.user.pk), order,
                        sorted(params.lists()))).encode()).hexdigest()


def _page(request, qs, order):
    """Select only K+1 canonical keys. Seek in either direction with a signed cursor."""
    scope = _cursor_scope(request, order)
    token = request.GET.get("cursor", "")
    direction = None
    if token and len(token) <= 2048:
        try:
            payload = signing.loads(token, salt=CURSOR_SALT)
            if payload["scope"] != scope or payload["direction"] not in ("next", "previous"):
                raise ValueError("Cursor scope changed")
            stamp = datetime.fromisoformat(payload["date"])
            pk = UUID(payload["id"])
            if timezone.is_naive(stamp):
                raise ValueError("Naive cursor")
            direction = payload["direction"]
        except (signing.BadSignature, ValidationError, ValueError, TypeError, KeyError, OverflowError):
            direction = None
    scan_order = order
    if direction == "previous":
        scan_order = tuple(s[1:] if s.startswith("-") else "-"+s for s in order)
    if direction:
        op = "lt" if scan_order[0].startswith("-") else "gt"
        # Inclusive date range enables the existing date/UUID composite index
        # to seek instead of walking all earlier dates at deep page boundaries.
        qs = qs.filter(**{"date_joined__"+op+"e": stamp}).filter(
            Q(**{"date_joined__"+op: stamp}) |
            Q(date_joined=stamp, **{"pk__"+op: pk}))
    keys = list(qs.order_by(*scan_order).values_list("date_joined", "pk")[:PAGE_SIZE+1])
    more = len(keys) > PAGE_SIZE
    keys = keys[:PAGE_SIZE]
    if direction == "previous":
        keys.reverse()
    params = request.GET.copy()
    params.pop("cursor", None)
    nav = {"first_url": "?"+params.urlencode() if direction else "",
           "next_url": "", "previous_url": ""}
    def url(boundary, direction):
        values = params.copy()
        values["cursor"] = signing.dumps({"scope": scope, "direction": direction,
            "date": boundary[0].isoformat(), "id": str(boundary[1])}, salt=CURSOR_SALT)
        return "?"+values.urlencode()
    if keys:
        if (direction == "previous" and more) or direction == "next":
            nav["previous_url"] = url(keys[0], "previous")
        if (direction != "previous" and more) or direction == "previous":
            nav["next_url"] = url(keys[-1], "next")
    return keys, nav


def directory_context(request, *, legacy=False):
    key = "legacy" if legacy else request.GET.get("metric", "operational")
    if key not in FILTERS:
        raise ValueError("Unknown customer metric.")
    # Keep legacy route's scope fixed; do not accept arbitrary cohort overrides.
    start = end = None
    if not legacy:
        raw_start, raw_end = request.GET.get("start"), request.GET.get("end")
        start = date.fromisoformat(raw_start) if raw_start is not None else None
        end = date.fromisoformat(raw_end) if raw_end is not None else None
    # Authorize before filtering, including security-gated cohort keys.
    qs = live_cohort(request.user, key, start=start, end=end)
    term, kind, status, sort, workspace = _options(request, legacy)
    if TYPES[kind]:
        qs = qs.filter(FILTERS[TYPES[kind]][1])
    if status != "all":
        qs = qs.filter(~Q(account_status__in=User.AccountStatus.values) if status == "unknown"
                       else Q(account_status=status))
    if WORKSPACES[workspace]:
        qs = qs.filter(FILTERS[WORKSPACES[workspace]][1])
    if key in ("membership_only", "member_accounts") or kind in ("membership_only","member"):
        qs=qs.filter(pk__in=_member_rows().values("user_id"))
    scoped = qs
    qs = _search(qs, term)
    keys, nav = _page(request, qs, SORTS[sort])
    # Recheck all filters and relationship predicates on hydration, including
    # search. A concurrent change may shorten a page; cursor still advances.
    # Subscription projection remains available only on the legacy route,
    # where it was already part of the existing customer-read contract.
    fields = ["pk", "email", "first_name", "last_name", "date_joined", "account_status",
              "client_profile__pk", "photographer_profile__pk", "has_member",
              "photographer_profile__business_name"]
    if legacy:
        fields.append("photographer_profile__billing_subscription__plan__name")
    bounded = scoped.filter(pk__in=[pk for _, pk in keys])
    # Search revalidation on a bounded candidate set; all source branches are
    # restricted to those same IDs rather than rescanning a global union.
    hydrated = {row["pk"]: row for row in _search(bounded, term, ids=[pk for _, pk in keys]).values(*fields)}
    rows = []
    for _, pk in keys:
        if pk not in hydrated:
            continue
        row = hydrated[pk]
        c = row.pop("client_profile__pk")
        p = row.pop("photographer_profile__pk")
        classification = classify(client=c is not None, owner=p is not None, member=row["has_member"])
        if classification.value == "noncustomer":
            continue
        row.update(classification=classification.value.replace("_", " ").title(),
                   legacy=c is not None or p is not None,
                   display_name=(row.pop("first_name")+" "+row.pop("last_name")).strip() or row["email"],
                   business_name=row.pop("photographer_profile__business_name") or "",
                   status_label=dict(User.AccountStatus.choices).get(row["account_status"], "Unknown status"),
                   plan_name=row.pop("photographer_profile__billing_subscription__plan__name", None))
        rows.append(row)
    snapshot = command_snapshot(request.user)
    metrics = snapshot["metrics"]
    def value(name):
        return metrics[name]["value"] if name in metrics else None
    summary_keys = ("legacy","client_profiles","photographer_profiles") if legacy else (
        "operational","client_only","photographer_only","dual_profile","membership_only")
    summaries = [metrics[name] for name in summary_keys if name in metrics]
    label, _, definition, _ = FILTERS[key]
    # Compatibility context for existing internal baseline callers; it contains
    # projected objects, not full User or profile ORM instances.
    compat = [{"user":SimpleNamespace(pk=row["pk"], email=row["email"],
                                     display_name=row["display_name"]),
               "photographer":bool(row["classification"] in ("Photographer Only","Dual Profile")),
               "client":bool(row["classification"] in ("Client Only","Dual Profile"))} for row in rows]
    return {"rows":rows,"customer_rows":compat,"navigation":nav,
            "customer_count":value("legacy" if legacy else "operational"),
            "photographer_count":value("photographer_profiles"),"client_count":value("client_profiles"),
            "summaries":summaries,"snapshot_status":snapshot["status"],
            "snapshot_at":snapshot["calculated_at"],"query":term,"account_type":kind,
            "status_filter":status,"sort":sort,"workspace_filter":workspace,
            "type_options":[(k,TYPE_LABELS[k]) for k in TYPES if not legacy or k!="membership_only"],
            "status_options":[("all","All statuses"),*User.AccountStatus.choices,("unknown","Unknown status")],
            "sort_options":[("newest","Newest first"),("oldest","Oldest first")],
            "workspace_options":[("all","All workspace types"),("individual","Individual"),("studio","Studio"),("unknown","Unknown type")],
            "legacy_route":legacy,"metric":key,"label":label,"definition":definition,
            "start":start,"end":end,"page_size":PAGE_SIZE,
            "customer_tab":"photographers" if key in OWNER_COHORTS else "customers"}
