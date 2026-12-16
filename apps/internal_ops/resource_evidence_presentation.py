"""Presentation-only grouping of authorized resource evidence contracts.

The resource contract registry and authorization remain authoritative. A future
contract without presentation metadata is displayed under Other evidence.
"""
GROUPS = {
    "ai": (
        ("Processing & indexing", (
            ("Gallery-level jobs", "images", "Gallery AI processing records, separate from indexing jobs."),
            ("Face indexing jobs", "person-bounding-box", "Photo-level facial indexing records, not credit usage."),
            ("Semantic indexing jobs", "search", "Intelligent image search indexing records."),
        )),
        ("Performance & infrastructure", (
            ("Attempt execution time", "stopwatch", "Observed processing duration for individual attempts."),
            ("Worker availability", "hdd-stack", "Availability of responding processing workers."),
        )),
        ("Credit accounting", (
            ("Credit balance", "wallet2", "Current included allowance and purchased credit balances."),
            ("Credit movements", "arrow-left-right", "Credit grants, settlements, reservations and reversals."),
        )),
    ),
    "storage": (
        ("Storage capacity & quotas", (
            ("Logical gallery bytes", "images", "Logical storage recorded for retained galleries."),
            ("Committed quota bytes", "pie-chart", "Billed gallery bytes and active multipart reservations."),
        )),
        ("Provider inventory & operations", (
            ("Physical object bytes", "cloud", "Bounded provider inventory of current and retained objects."),
            ("Multipart and deletion observations", "arrow-down-up", "Upload and deletion operational records, not confirmed provider inventory."),
        )),
    ),
    "cost": (
        ("Storage & delivery costs", (
            ("Object storage cost", "cloud", "Reviewed storage cost imports and separately estimated rates."),
            ("Bandwidth and transfer cost", "arrow-left-right", "Billable network transfer quantities."),
            ("CDN and request cost", "globe", "Billable delivery and request charges."),
        )),
        ("Compute & platform costs", (
            ("Compute and AI cost", "cpu", "Shared compute cost pools, separate from credit usage."),
            ("Database cost", "database", "Provider-reported database charges."),
            ("Redis and background processing cost", "hdd-stack", "Cache and background processing costs without double counting."),
        )),
        ("Financial attribution & outcomes", (
            ("Allocated infrastructure cost", "diagram-3", "Estimated allocations reconciled to provider-reported cost pools."),
            ("Verified platform collections", "cash-coin", "Verified platform collections, separate from expected subscription value."),
            ("Profitability", "graph-up", "Requires sufficient verified revenue and expense evidence."),
        )),
    ),
}


# Visual metadata only; counts refer to definitions, never current observations.
SECTION_DETAILS = {
    "Processing & indexing": ("layers", "Evidence behind AI processing and image discovery."),
    "Performance & infrastructure": ("activity", "Processing duration and responding worker availability."),
    "Credit accounting": ("wallet2", "Definitions supporting AI credit balances and movements."),
    "Storage capacity & quotas": ("pie-chart", "Logical storage and committed workspace capacity."),
    "Provider inventory & operations": ("cloud", "Provider inventory and upload or deletion observations."),
    "Storage & delivery costs": ("cloud", "Object storage, network transfer and delivery cost definitions."),
    "Compute & platform costs": ("cpu", "Compute, database and background processing cost definitions."),
    "Financial attribution & outcomes": ("diagram-3", "Cost allocation, verified collections and profitability requirements."),
}


def _group(title, cards):
    icon, description = SECTION_DETAILS.get(
        title, ("database", "Additional resource measurement definitions."))
    return {"title": title, "cards": cards, "pair": len(cards) == 2,
            "icon": icon, "description": description}


def evidence_groups(rows, domain):
    remaining = {row["label"]: dict(row, display_id=i) for i, row in enumerate(rows, 1)}
    groups = []
    for title, definitions in GROUPS[domain]:
        cards = []
        for label, icon, summary in definitions:
            row = remaining.pop(label, None)
            if row is not None:
                cards.append(dict(row, icon=icon, summary=summary))
        if cards:
            groups.append(_group(title, cards))
    if remaining:
        groups.append(_group("Other evidence", [dict(row, icon="database", summary=row["basis"])
                                                for row in remaining.values()]))
    return groups
