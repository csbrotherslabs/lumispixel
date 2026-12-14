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
from django.core.exceptions import EmptyResultSet, ValidationError
from django.db import connections
from django.db.models import F, Q, Value
from django.db.models.expressions import RawSQL
from django.db.models.functions import Lower
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from .customer_command import FILTERS, command_snapshot, _authorized_cohort_predicates, _cohort_queryset
from .customer_identity import classify, _member_rows

PAGE_SIZE = 50
ORDERED_PROBE_SIZE = 256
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


def _text_match(field, term):
    lookup = "istartswith" if len(term) < 3 else "icontains"
    condition = Q(**{field+"__"+lookup: term})
    # Nonempty is logically redundant for a nonempty literal search, but
    # explicitly matches the partial GIN predicate. Exclude blanks from
    # index maintenance rather than paying to search their pending entries.
    if term and field != "email":
        condition &= ~Q(**{field: ""})
    return condition


def _account_search_branches(term):
    email = _text_match("email", term)
    first = _text_match("first_name", term)
    last = _text_match("last_name", term)
    parts = term.split()
    if len(parts) == 2 and all(len(part) >= 3 for part in parts):
        # Factor the first-token superset of the first-name phrase and the
        # cross-field pair. Both alternatives still require exact rechecks.
        first = _text_match("first_name", parts[0]) & (
            first | _text_match("last_name", parts[1]))
    return email, first, last


def _search_predicates(term, *, profile_prefixes=True):
    """Identical literal predicates for candidate selection and hydration."""
    email, first, last = _account_search_branches(term)
    client = "client_profile__" if profile_prefixes else ""
    owner = "photographer_profile__" if profile_prefixes else ""
    return (email | first | last, _text_match(client+"display_name", term),
            _text_match(owner+"display_name", term) |
            _text_match(owner+"business_name", term))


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


def _candidate_keys(qs, term, order, *, predicates, sparse=False, seek=None):
    """Adaptive, exact top-K selection in one PostgreSQL statement.

    Dense list/prefix requests first inspect a bounded ordered User window.
    A full eligible K+1 prefix proves the answer. Otherwise discard the
    partial prefix and compute the exact result from independently scoped
    source branches. Profile searches prove the corresponding profile
    exists, so redundant population joins need not be evaluated there.

    No source is limited before all applicable authorization, filters and
    seek conditions are applied. One-to-one profile joins and membership
    EXISTS preserve unique canonical IDs within a branch.
    """
    exact_qs, exact = _exact(qs, term)
    db = connections[qs.db]
    size = PAGE_SIZE + 1
    if db.vendor != "postgresql":
        return list(_search(qs, term).order_by(*order).values_list("date_joined", "pk")[:size])
    if exact and term:
        return list(exact_qs.order_by(*order).values_list("date_joined", "pk")[:size])

    ordering = "joined DESC, user_id DESC" if order[0].startswith("-") else "joined ASC, user_id ASC"
    seek = seek if seek is not None else Q()
    ctes, parameters = [], []

    def compile_query(query):
        return query.query.get_compiler(using=qs.db).as_sql()

    def add_cte(name, columns, sql, params=()):
        ctes.append(f"{name}({columns}) AS MATERIALIZED ({sql})")
        parameters.extend(params)

    # Do not probe the global User order for explicitly sparse cohorts.
    # A 1-2 character match can otherwise materialize the entire population.
    probe = not sparse and (not term or len(term) < 3)
    if probe:
        window = User.objects.using(qs.db).filter(seek).order_by(*order).values_list(
            "date_joined", "pk")[:ORDERED_PROBE_SIZE]
        window_sql, window_params = compile_query(window)
        add_cte("directory_probe", "joined,user_id", window_sql, window_params)
        # Correlated LIMIT 1 is intentional: each probe key gets a bounded
        # eligibility check rather than a hashed scan of whole profile tables.
        eligible = _search(qs.filter(pk=RawSQL("directory_probe.user_id", [],
                            output_field=User._meta.pk)), term).order_by().values_list("pk")[:1]
        eligible_sql, eligible_params = compile_query(eligible)
        add_cte("directory_probe_keys", "joined,user_id",
                "SELECT directory_probe.joined,directory_probe.user_id FROM directory_probe "
                f"CROSS JOIN LATERAL ({eligible_sql}) AS eligible "
                f"ORDER BY {ordering} LIMIT {size}", eligible_params)
        add_cte("directory_probe_full", "is_full",
                f"SELECT cardinality(ARRAY(SELECT user_id FROM directory_probe_keys)) = {size}")
    gate = "NOT (SELECT is_full FROM directory_probe_full)" if probe else "TRUE"

    # The default legacy population can have a recent cluster of members
    # without profiles. A failed probe must not materialize every customer.
    # Stream the existing date/UUID index with a correlated eligibility check;
    # LIMIT applies only to eligible keys. Other (potentially sparse) cohorts
    # keep the exact materialized fallback, including rare status filters.
    ordered_legacy = (not term and not sparse and
                      tuple(predicates) == (FILTERS["legacy"][1],))
    if ordered_legacy:
        ordered = User.objects.using(qs.db).filter(seek).order_by(*order).values_list(
            "date_joined", "pk")
        ordered_sql, ordered_params = compile_query(ordered)
        eligible = exact_qs.filter(pk=RawSQL("directory_ordered.user_id", [],
                                  output_field=User._meta.pk)).order_by().values_list("pk")[:1]
        eligible_sql, eligible_params = compile_query(eligible)
        direction = "DESC" if order[0].startswith("-") else "ASC"
        add_cte("directory_branch_ordered", "joined,user_id",
                "SELECT directory_ordered.joined,directory_ordered.user_id "
                f"FROM ({ordered_sql}) AS directory_ordered(joined,user_id) "
                f"CROSS JOIN LATERAL ({eligible_sql}) AS eligible WHERE {gate} "
                f"ORDER BY directory_ordered.joined {direction}, "
                f"directory_ordered.user_id {direction} LIMIT {size}",
                (*ordered_params, *eligible_params))
        branches = []
    elif exact:
        branches = [exact_qs]
    else:
        account, client, owner = _search_predicates(term)
        parts = term.split()
        account_conditions = (_account_search_branches(term)
                              if len(parts) == 2 and all(len(p) >= 3 for p in parts)
                              else [account])
        branches = [qs.filter(condition) for condition in account_conditions]
        # For text of at least three characters, isolate the profile source
        # at its own grain. A semijoin projects only matching user IDs;
        # cohort simplification is justified by that positive source match.
        # Preserve the established short-prefix fallback.
        if len(term) >= 3:
            _, client_source, owner_source = _search_predicates(term, profile_prefixes=False)
            for profile, model, condition in (
                ("client_profile", ClientProfile, client_source),
                ("photographer_profile", PhotographerProfile, owner_source),
            ):
                matches = model.objects.using(qs.db).filter(condition).order_by().values("user_id")
                branch = _cohort_queryset(predicates, matched_profile=profile).using(qs.db)
                branches.append(branch.filter(seek, pk__in=matches))
        else:
            for profile, condition in (("client_profile", client), ("photographer_profile", owner)):
                branch = _cohort_queryset(predicates, matched_profile=profile).using(qs.db)
                branches.append(branch.filter(seek, condition))

    selects = (["SELECT joined,user_id FROM directory_branch_ordered"]
               if ordered_legacy else [])
    for i, branch in enumerate(branches):
        try:
            branch_sql, branch_params = compile_query(branch.order_by().values_list("date_joined", "pk"))
        except EmptyResultSet:
            continue
        name = f"directory_branch_{i}"
        # Keep the profile/rare-match join independent of the final ordered
        # LIMIT. The gate is a one-time filter; a complete probe skips fallback.
        add_cte(name, "joined,user_id",
                f"SELECT * FROM ({branch_sql}) AS scoped WHERE {gate}", branch_params)
        selects.append(f"(SELECT joined,user_id FROM {name} ORDER BY {ordering} LIMIT {size})")

    if not selects:
        if not probe:
            return []
        final = "SELECT joined,user_id FROM directory_probe_keys"
    else:
        fallback = ("SELECT joined,user_id FROM (" + " UNION ".join(selects) +
                    f") AS directory_keys ORDER BY {ordering} LIMIT {size}")
        if probe:
            final = ("SELECT joined,user_id FROM directory_probe_keys "
                     "WHERE (SELECT is_full FROM directory_probe_full) UNION ALL "
                     f"SELECT joined,user_id FROM ({fallback}) AS fallback WHERE {gate}")
        else:
            final = fallback
    sql = ("WITH " + ", ".join(ctes) + " SELECT joined,user_id FROM (" +
           final + f") AS result ORDER BY {ordering} LIMIT {size}")
    with db.cursor() as cursor:
        cursor.execute(sql, parameters)
        return cursor.fetchall()


def _hydrate_directory(qs, term, keys, fields):
    """Revalidate selected keys and project fields without whole-profile scans.

    PostgreSQL's bounded lateral lookups prevent a hash join over a whole
    profile table for a page of at most 50 keys. The ORM still compiles every
    authorization, filter, search and projection expression. The explicit
    aliases let us preserve the field mapping independently of SQL column order.
    """
    if not keys:
        return {}
    ids = [pk for _, pk in keys]
    db = connections[qs.db]
    if db.vendor != "postgresql":
        bounded = qs.filter(pk__in=ids).order_by()
        return {row["pk"]: row for row in _search(bounded, term).values(*fields)}
    aliases = {f"directory_col_{i}": field for i, field in enumerate(fields)}
    bounded = _search(qs.filter(pk=RawSQL("directory_hydration.user_id", [],
                             output_field=User._meta.pk)), term).order_by()
    projected = bounded.annotate(**{alias: F(field) for alias, field in aliases.items()})
    compiler = projected.values(*aliases)[:1].query.get_compiler(using=qs.db)
    try:
        sql, params = compiler.as_sql()
    except EmptyResultSet:
        return {}
    with db.cursor() as cursor:
        cursor.execute("SELECT hydrated.* FROM unnest(%s::uuid[]) AS directory_hydration(user_id) "
                       f"CROSS JOIN LATERAL ({sql}) AS hydrated", [ids, *params])
        names = [aliases[col[0]] for col in cursor.description]
        rows = cursor.fetchall()
    # Apply the same expression/backend conversions as an ORM values query.
    converters = compiler.get_converters([expression for expression, _, _ in compiler.select])
    if converters:
        rows = compiler.apply_converters(rows, converters)
    result = {}
    for values in rows:
        row = dict(zip(names, values))
        result[row["pk"]] = row
    return result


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


def _page(request, qs, order, *, predicates, term='', sparse=False):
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
    seek = Q()
    if direction:
        op = "lt" if scan_order[0].startswith("-") else "gt"
        # Inclusive date range enables the existing date/UUID composite index
        # to seek instead of walking all earlier dates at deep page boundaries.
        seek = Q(**{"date_joined__"+op+"e": stamp}) & (
            Q(**{"date_joined__"+op: stamp}) |
            Q(date_joined=stamp, **{"pk__"+op: pk}))
        qs = qs.filter(seek)
    keys = _candidate_keys(qs, term, scan_order, sparse=sparse,
                           predicates=predicates, seek=seek)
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
    predicates = list(_authorized_cohort_predicates(request.user, key, start=start,
                                                   end=end, additional_keys=additional))
    if segment is not None:
        predicates.append(segment_predicate)
    if status != "all":
        predicates.append(~Q(account_status__in=User.AccountStatus.values) if status == "unknown"
                          else Q(account_status=status))
    if key in ("membership_only", "member_accounts") or kind in ("membership_only","member"):
        predicates.append(Q(pk__in=_member_rows().values("user_id")))
    scoped = _cohort_queryset(predicates)
    # Ownership/member cohorts are sparse relative to the whole User table.
    sparse = any(k in (OWNER_COHORTS | {"photographer_only", "dual_profile", "membership_only"})
                 for k in (key, *additional))
    keys, nav = _page(request, scoped, SORTS[sort], term=term, sparse=sparse,
                      predicates=predicates)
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
    # Search and all scope predicates are revalidated inside the bounded lookup.
    hydrated = _hydrate_directory(scoped, term, keys, fields)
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
