from types import SimpleNamespace

from django.db import DatabaseError
from django.db.models import Prefetch, Value
from django.db.models.functions import JSONObject

from apps.billing.models import Plan, PlanAllowance, PlanEntitlement, PlanPrice
from apps.core.templatetags.premium_navigation import premium_navigation
from apps.core.public_performance import measure_public_phase, public_phase
from apps.core.public_navigation_data import load_public_navigation


AUDIENCE = {
    "free": "Build the foundation.",
    "pro": "Run the whole business.",
    "studio": "Scale with a team.",
    "enterprise": "Shape it around your operation.",
}

ALLOWANCE_ORDER = [
    "active_galleries",
    "storage_bytes",
    "crm_contacts",
    "team_members",
    "ai_monthly_actions",
]

LABELS = {
    "active_galleries": "active galleries",
    "crm_contacts": "CRM contacts",
    "team_members": "team members",
    "ai_monthly_actions": "AI image actions / month",
}


def _format_storage(value):
    gib = value / (1024 ** 3)
    if gib >= 1024 and gib % 1024 == 0:
        return f"{int(gib / 1024)} TB storage"
    return f"{int(gib)} GB storage"


def _format_allowance(allowance):
    if allowance.key == "storage_bytes":
        if allowance.limit_type == PlanAllowance.LimitType.UNLIMITED:
            return "Unlimited storage"
        if allowance.limit_type == PlanAllowance.LimitType.CUSTOM:
            return "Custom storage"
        return _format_storage(allowance.value or 0)

    label = LABELS.get(allowance.key, allowance.label)
    if allowance.limit_type == PlanAllowance.LimitType.UNLIMITED:
        return f"Unlimited {label}"
    if allowance.limit_type == PlanAllowance.LimitType.CUSTOM:
        return f"Custom {label}"
    return f"{allowance.value or 0:,} {label}"


def _usd(cents):
    whole, fraction = divmod(cents, 100)
    return f"${whole:,}" + (f".{fraction:02d}" if fraction else "")


def _monthly_text(price, *, custom=False):
    if price is None or price.amount_cents is None:
        return "Custom" if custom else "Not published"
    if price.amount_cents == 0:
        return "$0"
    return f"{_usd(price.amount_cents)} / month"


def _annual_text(price, *, free=False, custom=False):
    if price is None or price.amount_cents is None:
        return "$0" if free else ("Custom" if custom else "Not published")
    if price.amount_cents == 0:
        return "$0"
    # Round only the monthly equivalent to the nearest cent; the annual
    # charge remains exact. Mark non-integral cent equivalents as approximate.
    cents, remainder = divmod(price.amount_cents, 12)
    equivalent = cents + int(remainder >= 6)
    prefix = "Approx. " if remainder else ""
    return f"{prefix}{_usd(equivalent)} / month · billed annually at {_usd(price.amount_cents)}"


def _annual_savings(monthly, annual):
    if monthly is None or annual is None:
        return ""
    if monthly.amount_cents is None or annual.amount_cents is None:
        return ""
    savings = monthly.amount_cents * 12 - annual.amount_cents
    return _usd(savings) if savings > 0 else ""


# Display only selected, meaningful commercial entitlements. These records
# describe configured plan scope, not independent feature-release readiness.
COMPARISON_ENTITLEMENTS = (
    ("basic_photographer_profile", "Photographer profile"),
    ("full_photographer_website", "Full photographer website"),
    ("custom_domain", "Custom domain"),
    ("client_favorites", "Client favorites"),
    ("booking_calendar", "Booking and calendar tools"),
    ("contracts", "Contracts"),
    ("invoices", "Invoices"),
    ("basic_workflow_automation", "Workflow automation"),
    ("advanced_workflow_automation", "Advanced automation"),
    ("team_roles_permissions", "Team roles and permissions"),
    ("ai_photo_search", "AI photo search (planned)"),
    ("face_matching", "Face matching (planned)"),
    ("ai_culling", "AI culling (planned)"),
    ("ai_editing", "AI editing (planned)"),
)

COMPARISON_ALLOWANCES = (
    ("storage_bytes", "Photo storage"),
    ("active_galleries", "Active galleries"),
    ("crm_contacts", "CRM contacts"),
    ("team_members", "Team members"),
    ("ai_monthly_actions", "AI image actions / month (planned)"),
)


def _prefetched_pricing_plans(*, include_comparison=False):
    allowance_keys = set(ALLOWANCE_ORDER)
    if include_comparison:
        allowance_keys.update(key for key, _ in COMPARISON_ALLOWANCES)
    plans = (
        Plan.objects.filter(is_active=True, is_public=True)
        .prefetch_related(
            Prefetch("prices", queryset=PlanPrice.objects.filter(
                is_active=True, currency="USD",
            ).order_by("pk"), to_attr="_public_prices"),
            Prefetch("allowances", queryset=PlanAllowance.objects.filter(
                key__in=allowance_keys,
            ).order_by("pk"), to_attr="_public_allowances"),
        )
        .order_by("sort_order", "pk")
    )
    if include_comparison:
        plans = plans.prefetch_related(Prefetch(
            "entitlements", queryset=PlanEntitlement.objects.filter(
                code__in=[key for key, _ in COMPARISON_ENTITLEMENTS],
            ).order_by("pk"), to_attr="_public_entitlements",
        ))
    return list(plans)


def _public_pricing_plans():
    """Read a fresh catalog in one SQL statement, without join fan-out.

    UNION ALL returns one JSON object per plan or related row. Both supported
    database backends (PostgreSQL and SQLite) support Django's JSONObject.
    Each branch clears model ordering; Python restores the public plan order.
    No shared cache, provider identifiers, entitlement metadata or private data.
    """
    def rows(queryset, kind, **fields):
        return queryset.order_by().annotate(
            _catalog_row=JSONObject(kind=Value(kind), **fields),
        ).values_list("_catalog_row", flat=True)

    public = Plan.objects.filter(is_active=True, is_public=True)
    related = {"plan__is_active": True, "plan__is_public": True}
    allowance_keys = set(ALLOWANCE_ORDER) | {key for key, _ in COMPARISON_ALLOWANCES}
    plan_rows = rows(public, "plan", plan_id="pk", code="code", name="name",
                     description="description", sort_order="sort_order",
                     customer_selectable="customer_selectable")
    price_rows = rows(PlanPrice.objects.filter(is_active=True, currency="USD", **related),
                      "price", plan_id="plan_id", billing_interval="billing_interval",
                      amount_cents="amount_cents")
    allowance_rows = rows(PlanAllowance.objects.filter(key__in=allowance_keys, **related),
                          "allowance", plan_id="plan_id", key="key", label="label",
                          limit_type="limit_type", value="value")
    entitlement_rows = rows(PlanEntitlement.objects.filter(
        code__in=[key for key, _ in COMPARISON_ENTITLEMENTS], **related),
        "entitlement", plan_id="plan_id", code="code", enabled="enabled")

    # Do not depend on UNION branch order. Group children independently.
    plans, children = {}, {}
    for row in plan_rows.union(price_rows, allowance_rows, entitlement_rows, all=True):
        kind, plan_id = row.pop("kind"), row.pop("plan_id")
        if kind == "plan":
            row["customer_selectable"] = bool(row["customer_selectable"])
            plans[plan_id] = SimpleNamespace(**row)
        else:
            if kind == "entitlement":
                row["enabled"] = bool(row["enabled"])
            children.setdefault(plan_id, {}).setdefault(kind, []).append(SimpleNamespace(**row))
    for plan_id, plan in plans.items():
        group = children.get(plan_id, {})
        plan._public_prices = group.get("price", [])
        plan._public_allowances = group.get("allowance", [])
        plan._public_entitlements = group.get("entitlement", [])
    return [plans[plan_id] for plan_id in sorted(plans, key=lambda pk: (plans[pk].sort_order, pk))]


def pricing_catalog(*, include_comparison=False, request=None):
    with public_phase(request, "pricing_read"):
        plans = (_public_pricing_plans() if include_comparison
                 else _prefetched_pricing_plans())
    with public_phase(request, "pricing_format"):
        return _format_pricing_catalog(plans, include_comparison=include_comparison)


def _format_pricing_catalog(plans, *, include_comparison=False):
    catalog = []
    for plan in plans:
        # The public catalog is USD. Do not silently display another
        # currency as dollars or choose an arbitrary multi-currency price.
        prices = {item.billing_interval: item for item in plan._public_prices}
        allowances = {item.key: item for item in plan._public_allowances}
        monthly = prices.get(PlanPrice.BillingInterval.MONTHLY)
        annual = prices.get(PlanPrice.BillingInterval.ANNUAL)
        custom = PlanPrice.BillingInterval.CUSTOM in prices
        free = plan.code == "free" and monthly is not None and monthly.amount_cents == 0
        item = {
            "code": plan.code,
            "name": plan.name,
            "audience": AUDIENCE.get(plan.code, plan.description),
            "monthly": _monthly_text(monthly, custom=custom),
            "annual": _annual_text(annual, free=free, custom=custom),
            "annual_savings": _annual_savings(monthly, annual),
            "features": [_format_allowance(allowances[key]) for key in ALLOWANCE_ORDER if key in allowances],
            "available": plan.customer_selectable,
            "featured": plan.code == "pro",
            "badge": "For professionals" if plan.code == "pro" else "",
        }
        if include_comparison:
            entitlements = {entry.code: entry.enabled for entry in plan._public_entitlements}
            item["comparison"] = {
                **{key: _format_allowance(allowances[key]) if key in allowances else "Not specified"
                   for key, _ in COMPARISON_ALLOWANCES},
                **{key: "Configured" if entitlements.get(key) else "Not configured"
                   for key, _ in COMPARISON_ENTITLEMENTS},
            }
        catalog.append(item)
    return catalog


@measure_public_phase("pricing")
def marketing_pricing(request):
    route = getattr(getattr(request, "resolver_match", None), "view_name", "") or ""
    include_comparison = route in {"core:index", "core:pricing"}
    # Only the two catalog pages in the premium public shell consume pricing.
    # Keep the legacy/non-premium contract for other templates; this is not
    # an authorization boundary and does not cache commercial data globally.
    if not include_comparison and (
        premium_navigation(request)["enabled"] or route == "photographers:public-theme-demo"
    ):
        return {"marketing_pricing_plans": [], "marketing_pricing_comparison": []}
    try:
        catalog = pricing_catalog(include_comparison=include_comparison, request=request)
    except DatabaseError:
        catalog = []
    rows = []
    if include_comparison and catalog:
        for key, label in (*COMPARISON_ALLOWANCES, *COMPARISON_ENTITLEMENTS):
            rows.append({"label": label, "values": [plan["comparison"][key] for plan in catalog]})
    return {"marketing_pricing_plans": catalog, "marketing_pricing_comparison": rows}


@measure_public_phase("workspace_navigation")
def studio_navigation(request):
    from django.urls import reverse
    from apps.dashboard.access import available_studio_accesses
    from apps.dashboard.studio_urls import studio_url
    from apps.dashboard.workspace_selection import preferred_access, studio_destination

    user = getattr(request, "user", None)
    if not user or not user.is_authenticated or not user.can_login:
        return {"studio_nav_access": False, "workspace_choices": []}

    from apps.dashboard.professional import professional_allowed
    snapshot = load_public_navigation(request)
    accesses = getattr(request, "professional_accesses", None)
    if accesses is None:
        accesses = available_studio_accesses(user)
    pending = snapshot["pending_invitation"] if snapshot is not None else None
    professional_url = reverse("accounts:professional-dashboard") if professional_allowed(
        user, accesses, pending_invitation=pending) else ""
    professional_active = bool(getattr(request, "professional_dashboard", False))
    active = getattr(request, "studio_access", None)
    selected = active or preferred_access(user, accesses) or (accesses[0] if accesses else None)
    personal = user.has_client_profile
    personal_active = not active and request.path_info.startswith("/client/")
    choices = []
    for access in accesses:
        studio = access.studio
        name = studio.business_name or studio.display_name or "Photography studio"
        membership = access.membership
        role = (membership.access_role.name if membership.access_role_id else membership.get_role_display()) if membership else "Owner"
        choices.append({
            "value": f"studio:{studio.pk}",
            "name": name,
            "role": role,
            "initials": "".join(word[:1] for word in name.split()[:2]).upper() or "LP",
            "logo": studio.business_logo.url if studio.business_logo else "",
            "url": studio_destination(access),
            "active": bool(active and active.studio.pk == studio.pk),
            "owned": membership is None,
            "kind": "studio",
        })
    if personal:
        choices.append({"value": "client", "name": "Client Dashboard", "role": "Personal photo space",
                        "initials": "", "logo": "", "url": reverse("clients:dashboard"),
                        "active": personal_active, "kind": "client", "owned": False})
    current = next((choice for choice in choices if choice["active"]), None)
    if current is None and choices:
        if user.last_active_workspace == user.Workspace.CLIENT and personal:
            current = choices[-1]
        elif selected:
            current = next((choice for choice in choices if choice["value"] == f"studio:{selected.studio.pk}"), None)
        current = current or choices[0]
    if professional_active:
        current = {"value": "professional", "name": "My Professional Space",
                   "role": "Personal workspace", "initials": "MP", "kind": "professional"}
    role = ""
    if selected:
        membership = selected.membership
        role = (membership.access_role.name if membership.access_role_id else membership.get_role_display()) if membership else "Owner"
    settings_allowed = bool(selected and selected.allows_view("settings"))
    return {
        "workspace_choices": choices, "workspace_current": current,
        "professional_url": professional_url, "professional_active": professional_active,
        "studio_nav_access": bool(accesses),
        "studio_nav_settings": settings_allowed,
        "studio_nav_billing": bool(selected and selected.allows_view("billing")),
        "studio_nav_owner": bool(selected and selected.membership is None),
        "studio_nav_role": role,
        "studio_nav_name": (selected.studio.business_name or selected.studio.display_name or "Photography studio") if selected else "",
        "studio_nav_dashboard_url": studio_destination(selected) if selected else "",
        "studio_nav_profile_url": studio_url(selected.studio, "photographer_workspace:profile") if selected else "",
        "studio_nav_settings_url": studio_url(selected.studio, "photographer_workspace:settings") if settings_allowed else "",
    }
