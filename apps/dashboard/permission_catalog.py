"""Versioned permission vocabulary. Unknown permissions always deny."""
MODULES = frozenset({"business_data", "clients", "galleries", "bookings", "schedule",
    "team", "financials", "growth", "analytics", "settings", "billing", "ai",
    "manage_members", "assignments", "delivery", "personal_performance",
    "assign_owner", "ownership_transfer"})
ACTIONS = frozenset(f"{module}.{action}" for module in
    ("clients", "galleries", "bookings", "schedule", "financials", "ai", "team")
    for action in ("view", "create", "update", "delete"))
PERMISSIONS = MODULES | ACTIONS
PROTECTED = frozenset({"assign_owner", "ownership_transfer", "business_data"})
SCOPES = ("none", "own", "assigned", "all")
LEGACY = {
    "owner": frozenset({"business_data", "clients", "galleries", "bookings", "schedule",
        "team", "financials", "growth", "analytics", "settings", "billing", "ai",
        "manage_members", "assign_owner", "ownership_transfer"}),
    "studio_manager": frozenset({"clients", "galleries", "bookings", "schedule",
        "team", "analytics", "ai", "manage_members", "assignments"}),
    "photographer": frozenset({"clients", "galleries", "bookings", "schedule",
        "ai", "delivery", "personal_performance"}),
}
TEMPLATES = {
    "owner": ("Owner", LEGACY["owner"], "all"),
    "studio_manager": ("Studio Manager", LEGACY["studio_manager"], "all"),
    "photographer": ("Photographer", LEGACY["photographer"], "assigned"),
    "lead_photographer": ("Lead Photographer", {"clients", "galleries", "bookings", "schedule", "ai", "delivery", "assignments"}, "assigned"),
    "contract_photographer": ("Contract Photographer", {"galleries", "bookings", "schedule"}, "assigned"),
    "photo_editor": ("Photo Editor", {"galleries", "ai"}, "assigned"),
    "accountant": ("Accountant", {"financials"}, "all"),
    "studio_assistant": ("Studio Assistant", {"clients", "bookings", "schedule"}, "assigned"),
}

# Independent, tenant-scoped modules audited for owner-approved delegation.
# Finance is inherently studio-wide; an assigned financial scope is not valid.
DELEGABLE_SCOPES = {
    "clients": frozenset({"assigned", "all"}),
    "galleries": frozenset({"assigned", "all"}),
    "bookings": frozenset({"assigned", "all"}),
    "schedule": frozenset({"assigned", "all"}),
    "financials": frozenset({"all"}),
}
