from django.db import DatabaseError

from apps.billing.models import Plan, PlanAllowance, PlanPrice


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


def _monthly_text(price):
    if price is None or price.amount_cents is None:
        return "Custom"
    if price.amount_cents == 0:
        return "$0"
    return f"${price.amount_cents / 100:,.0f} / month"


def _annual_text(price):
    if price is None or price.amount_cents is None:
        return "Custom"
    if price.amount_cents == 0:
        return "$0"
    monthly_equivalent = price.amount_cents / 12 / 100
    return f"${monthly_equivalent:,.0f} / month · billed annually at ${price.amount_cents / 100:,.0f}"


def pricing_catalog():
    plans = (
        Plan.objects.filter(is_active=True, is_public=True)
        .prefetch_related("prices", "allowances")
        .order_by("sort_order", "pk")
    )
    catalog = []
    for plan in plans:
        prices = {item.billing_interval: item for item in plan.prices.all() if item.is_active}
        allowances = {item.key: item for item in plan.allowances.all()}
        catalog.append({
            "code": plan.code,
            "name": plan.name,
            "audience": AUDIENCE.get(plan.code, plan.description),
            "monthly": _monthly_text(prices.get(PlanPrice.BillingInterval.MONTHLY)),
            "annual": _annual_text(prices.get(PlanPrice.BillingInterval.ANNUAL)),
            "features": [_format_allowance(allowances[key]) for key in ALLOWANCE_ORDER if key in allowances],
            "available": plan.customer_selectable,
            "featured": plan.code == "pro",
            "badge": "Most Popular" if plan.code == "pro" else "",
        })
    return catalog


def marketing_pricing(request):
    try:
        catalog = pricing_catalog()
    except DatabaseError:
        catalog = []
    return {"marketing_pricing_plans": catalog}


def studio_navigation(request):
    from django.urls import reverse
    from apps.dashboard.access import available_studio_accesses
    from apps.dashboard.studio_urls import studio_url
    from apps.dashboard.workspace_selection import preferred_access, studio_destination

    user = getattr(request, "user", None)
    if not user or not user.is_authenticated or not user.can_login:
        return {"studio_nav_access": False, "workspace_choices": []}

    from apps.dashboard.professional import professional_allowed
    accesses = getattr(request, "professional_accesses", None)
    if accesses is None:
        accesses = available_studio_accesses(user)
    professional_url = reverse("accounts:professional-dashboard") if professional_allowed(user, accesses) else ""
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
    return {
        "workspace_choices": choices, "workspace_current": current,
        "professional_url": professional_url, "professional_active": professional_active,
        "studio_nav_access": bool(accesses),
        "studio_nav_settings": bool(selected and selected.allows_view("settings")),
        "studio_nav_billing": bool(selected and selected.allows_view("billing")),
        "studio_nav_owner": bool(selected and selected.membership is None),
        "studio_nav_role": role,
        "studio_nav_name": (selected.studio.business_name or selected.studio.display_name or "Photography studio") if selected else "",
        "studio_nav_dashboard_url": studio_destination(selected) if selected else "",
        "studio_nav_profile_url": studio_url(selected.studio, "photographer_workspace:profile") if selected else "",
        "studio_nav_settings_url": studio_url(selected.studio, "photographer_workspace:settings") if selected and selected.allows_view("settings") else "",
    }
