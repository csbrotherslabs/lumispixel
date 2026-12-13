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
from django.db import connections
from django.db.models import Q, Value
from django.db.models.expressions import RawSQL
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


def _search_predicates(term, *, profile_prefixes=True):
    """Use identical literal predicates for candidate selection and hydration."""
    lookup = "istartswith" if len(term) < 3 else "icontains"
    def matches(fields):
        result = Q(pk__in=[])
        for field in fields:
            result |= Q(**{field+"__"+lookup: term})
        return result
    account = matches(("email", "first_name", "last_name"))
    parts = term.split()
    if len(parts) == 2 and all(len(part) >= 3 for part in parts):
        account |= Q(first_name__icontains=parts[0], last_name__icontains=parts[1])
    client = "client_profile__" if profile_prefixes else ""
    owner = "photographer_profile__" if profile_prefixes else ""
    return (account, matches((client+"display_name",)),
            matches((owner+"display_name", owner+"business_name")))


def _exact(qs, term):
    if not term:
        return qs, True
    try:
        pk = UUID(term)
    except ValueError:
        pk = None
    if pk is not None:
        return qs.filter(pk=pk), True
    if EMAIL.fullmatch(term):
        return qs.alias(directory_email=Lower("email")).filter(directory_email=Lower(Value(term))), True
    return qs, False


def _search(qs, term):
    # Hydration already has a bounded ID list. Do not repeat a global search
    # union; apply the same predicates directly to these selected records.
    qs, exact = _exact(qs, term)
    if exact:
        return qs
    account, client, owner = _search_predicates(term)
    return qs.filter(account | client | owner)


def _candidate_keys(qs, term, order, *, sparse=False):
    """Apply scope and seek before each bounded branch; merge exact top K.

    PostgreSQL's optimizer can choose a catastrophic repeated inner scan for
    IN (global UNION ALL matches) under an ordered LIMIT. Independent source
    branches remove that shape. Materialized sparse/profile branches prevent
    the outer LIMIT from pulling a selective profile predicate into a walk
    of the entire recent-user index. Each branch is unique by canonical UUID
    (one-to-one profile joins, membership EXISTS). Its K+1 prefix is sufficient
    for the global deduplicated K+1 prefix. SQL parameters remain bound.
    """
    exact_qs, exact = _exact(qs, term)
    db = connections[qs.db]
    if db.vendor != "postgresql":
        return list(_search(qs, term).order_by(*order).values_list("date_joined", "pk")[:PAGE_SIZE+1])
    if exact and (term or not sparse):
        return list(exact_qs.order_by(*order).values_list("date_joined", "pk")[:PAGE_SIZE+1])
    # Filter at the source grain BEFORE joining authorized user scope.
    # In particular an owner business-name match must not force the account
    # branch to walk the entire ordered customer population. Materialize
    # matching canonical IDs once, then intersect live scope and seek before
    # taking each prefix. Keep the recent-index short-prefix account path
    # because common 1–2-character account prefixes can match nearly everyone.
    ordering = "joined DESC, user_id DESC" if order[0].startswith("-") else "joined ASC, user_id ASC"
    ctes, selects, parameters = [], [], []
    def add_cte(name, columns, query):
        sql, params = query.query.get_compiler(using=qs.db).as_sql()
        ctes.append(f"{name}({columns}) AS MATERIALIZED ({sql})")
        parameters.extend(params)
    if exact:
        branches=[(exact_qs, True)]
    else:
        branches=[]
        sources=(User,ClientProfile,PhotographerProfile)
        source_predicates=_search_predicates(term,profile_prefixes=False)
        for i,(source,pred) in enumerate(zip(sources,source_predicates)):
            if i==0 and len(term)<3 and not sparse:
                branches.append((qs.filter(pred),False))
                continue
            matches=source.objects.using(qs.db).filter(pred).order_by().values_list(
                "pk" if i==0 else "user_id",flat=True)
            name=f"directory_matches_{i}"
            add_cte(name,"user_id",matches)
            # Identifier is generated from a fixed three-source registry;
            # search text, UUIDs and dates remain ORM-bound SQL parameters.
            branches.append((qs.filter(pk__in=RawSQL(f"SELECT user_id FROM {name}",[],output_field=User._meta.pk)),True))
    for i,(branch,materialize_all) in enumerate(branches):
        projected=branch.order_by().values_list("date_joined","pk")
        if not materialize_all:
            projected=projected.order_by(*order)[:PAGE_SIZE+1]
        name=f"directory_branch_{i}"
        add_cte(name,"joined,user_id",projected)
        selects.append(f"(SELECT joined,user_id FROM {name} ORDER BY {ordering} LIMIT {PAGE_SIZE+1})")
    sql = ("WITH " + ", ".join(ctes) + " SELECT joined,user_id FROM ("
           + " UNION ".join(selects) + f") AS directory_keys ORDER BY {ordering} LIMIT {PAGE_SIZE+1}")
    with db.cursor() as cursor:
        cursor.execute(sql, parameters)
        return cursor.fetchall()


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


def _page(request, qs, order, *, term='', sparse=False):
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
    keys = _candidate_keys(qs, term, scan_order, sparse=sparse)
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


def directory_context(request, *, legacy=False, photographers=False, segment=None):
    key = "photographer_profiles" if photographers else "legacy" if legacy else request.GET.get("metric", "operational")
    if segment is not None:
        key, segment_label, segment_definition, segment_day, segment_predicate = segment
    if key not in FILTERS:
        raise ValueError("Unknown customer metric.")
    # Keep legacy route's scope fixed; do not accept arbitrary cohort overrides.
    start = end = None
    if not legacy and not photographers and segment is None:
        raw_start, raw_end = request.GET.get("start"), request.GET.get("end")
        start = date.fromisoformat(raw_start) if raw_start is not None else None
        end = date.fromisoformat(raw_end) if raw_end is not None else None
    term, kind, status, sort, workspace = _options(request, legacy)
    additional = tuple(k for k in (TYPES[kind], WORKSPACES[workspace]) if k)
    # Authorize every selected cohort/filter before any customer query.
    qs = live_cohort(request.user, key, start=start, end=end, additional_keys=additional)
    if segment is not None:
        qs = qs.filter(segment_predicate)
    if status != "all":
        qs = qs.filter(~Q(account_status__in=User.AccountStatus.values) if status == "unknown"
                       else Q(account_status=status))
    if key in ("membership_only", "member_accounts") or kind in ("membership_only","member"):
        qs=qs.filter(pk__in=_member_rows().values("user_id"))
    scoped = qs
    # Ownership/member cohorts are sparse relative to the whole User table.
    sparse = any(k in (OWNER_COHORTS | {"photographer_only", "dual_profile", "membership_only"})
                 for k in (key, *additional))
    keys, nav = _page(request, qs, SORTS[sort], term=term, sparse=sparse)
    # Recheck all filters and relationship predicates on hydration, including
    # search. A concurrent change may shorten a page; cursor still advances.
    # Legacy plan display now also requires billing capability (IW6.7).
    fields = ["pk", "email", "first_name", "last_name", "date_joined", "account_status",
              "client_profile__pk", "photographer_profile__pk", "has_member",
              "photographer_profile__business_name"]
    from .access import Capability, has_capability
    show_plan = legacy and has_capability(request.user, Capability.BILLING_READ)
    if photographers:
        fields.extend(('photographer_profile__business_type','photographer_profile__onboarding_completed'))
    if show_plan:
        fields.append("photographer_profile__billing_subscription__plan__name")
    bounded = scoped.filter(pk__in=[pk for _, pk in keys])
    # Search revalidation on the selected IDs uses direct predicates.
    hydrated = {row["pk"]: row for row in _search(bounded, term).values(*fields)}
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
        if photographers:
            row["workspace_id"]=p
            row["workspace_type"]=row.pop("photographer_profile__business_type")
            row["workspace_onboarding"]=row.pop("photographer_profile__onboarding_completed")
        rows.append(row)
    snapshot = command_snapshot(request.user)
    metrics = snapshot["metrics"]
    def value(name):
        return metrics[name]["value"] if name in metrics else None
    summary_keys = ("legacy","client_profiles","photographer_profiles") if legacy else (
        "operational","client_only","photographer_only","dual_profile","membership_only")
    if photographers:
        summary_keys=("photographer_profiles","individual","studio","owner_onboarding_incomplete")
    summaries = [metrics[name] for name in summary_keys if name in metrics]
    label, _, definition, _ = FILTERS[key]
    if segment is not None:
        label, definition = segment_label, segment_definition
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
            "type_options":[(k,TYPE_LABELS[k]) for k in TYPES if (not legacy or k!="membership_only") and (not photographers or k in ("all","photographer","photographer_only","dual_profile","member"))],
            "status_options":[("all","All statuses"),*User.AccountStatus.choices,("unknown","Unknown status")],
            "sort_options":[("newest","Newest first"),("oldest","Oldest first")],
            "workspace_options":[("all","All workspace types"),("individual","Individual"),("studio","Studio"),("unknown","Unknown type")],
            "segment_route":segment is not None,"segment_day":segment_day if segment is not None else None,
            "legacy_route":legacy,"photographers_route":photographers,"show_plan":show_plan,"metric":key,"label":label,"definition":definition,
            "start":start,"end":end,"page_size":PAGE_SIZE,
            "customer_tab":"photographers" if key in OWNER_COHORTS else "customers"}
