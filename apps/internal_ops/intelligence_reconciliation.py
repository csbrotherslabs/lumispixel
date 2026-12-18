"""Reconcile coupled measures before publication; fail closed by metric family.

This checks identities in the observed aggregates, not independent certification
of source completeness. The domain collectors retain their source integrity checks.
"""
from decimal import Decimal
from .intelligence_contracts import Reading


WEIGHTED = {
    "growth.activity_retention_rate": ("growth.retained_workspaces", "growth.retention_cohort_size", 100),
    "growth.activation_rate": ("growth.activated_workspaces", "growth.activation_cohort_size", 100),
    "system.public_availability": ("system.public_healthy_minutes", "system.public_observed_minutes", 100),
    "system.public_coverage": ("system.public_observed_minutes", "system.public_expected_minutes", 100),
    "system.mttd_seconds": ("system.mttd_total_seconds", "system.mttd_count", 1),
    "system.mtta_seconds": ("system.mtta_total_seconds", "system.mtta_count", 1),
    "system.mttr_seconds": ("system.mttr_total_seconds", "system.mttr_count", 1),
    "support.response_seconds": ("support.response_total_seconds", "support.response_count", 1),
    "support.resolution_seconds": ("support.resolution_total_seconds", "support.resolution_count", 1),
    "ai.processing_seconds": ("ai.processing_total_seconds", "ai.processing_count", 1),
    "ai.queue_seconds": ("ai.queue_total_seconds", "ai.queue_count", 1),
    "automation.platform_attempt_success_rate": ("automation.platform_attempt_succeeded", "automation.platform_attempt_ends", 100),
    "automation.workflow_attempt_success_rate": ("automation.workflow_attempt_succeeded", "automation.workflow_attempt_ends", 100),
    "automation.platform_attempt_seconds": ("automation.platform_attempt_total_seconds", "automation.platform_attempt_ends", 1),
    "automation.workflow_attempt_seconds": ("automation.workflow_attempt_total_seconds", "automation.workflow_attempt_ends", 1),
    "email.attempt_seconds": ("email.attempt_total_seconds", "email.attempt_ends", 1),
    "email.delivery_rate": ("email.provider_delivered", "email.provider_accepted", 100),
    "storage.average_bytes": ("storage.logical_bytes", "storage.galleries", 1),
}


def reconcile_readings(readings):
    groups = {}
    for reading in readings:
        groups.setdefault(reading.key, []).append(reading)
    def value(key):
        rows = groups[key]
        return rows[0].value if len(rows) == 1 and rows[0].dimension == "" else None
    def group_sum(key):
        rows = groups[key]
        return sum(r.value for r in rows) if all(r.status == "measured" for r in rows) else None
    invalid = set()
    def identity(target, parts, *, grouped=False):
        keys = [target, *parts]
        data = [value(target)] + [(group_sum(k) if grouped else value(k)) for k in parts]
        if any(v is None for v in data):
            return
        expected = sum(data[1:])
        if data[0] != expected:
            invalid.update(keys)
    keys = ["customer.registered", "customer.photographers", "customer.clients", "customer.overlap"]
    v = [value(k) for k in keys]
    if all(x is not None for x in v) and (v[0] != v[1]+v[2]-v[3] or v[3]>min(v[1],v[2])):
        invalid.update(keys)
    if all(k in groups for k in ("resource.committed_bytes","resource.billed_bytes","resource.reserved_bytes")):
        identity("resource.committed_bytes", ["resource.billed_bytes","resource.reserved_bytes"])
    if all(k in groups for k in ("resource.attempt_failures","resource.attempt_ends")):
        failed,ended=value("resource.attempt_failures"),value("resource.attempt_ends")
        if failed is not None and ended is not None and failed>ended:
            invalid.update(("resource.attempt_failures","resource.attempt_ends"))
    identity("subscription.total", ["subscription.by_provider_status"], grouped=True)
    identity("subscription.active", ["subscription.active_by_plan"], grouped=True)
    identity("employee.active", ["employee.eligible", "employee.assignment_exceptions"])
    identity("employee.eligible", ["employee.by_department"], grouped=True)
    identity("support.backlog", ["support.open", "support.in_progress", "support.waiting_customer"])
    identity("email.exceptions", ["email.dead", "email.uncertain"])
    for child, parent in (
        ("customer.enabled","customer.registered"), ("subscription.active","subscription.total"),
        ("subscription.free_interval","subscription.active"), ("support.overdue","support.backlog"),
        ("support.urgent","support.backlog"), ("support.unassigned","support.backlog"),
        ("support.urgent_unassigned","support.urgent"), ("support.urgent_unassigned","support.unassigned"),
        ("support.response_count","support.created"), ("system.critical","system.active"),
        ("system.warning","system.active"), ("email.provider_accepted","email.accepted"),
        ("email.provider_delivered","email.provider_accepted"), ("email.financial_accepted","email.accepted")):
        a,b=value(child),value(parent)
        if a is not None and b is not None and a>b:
            invalid.update((child,parent))
    # IW12 contracts: subsets of the same grain only. Missing readings remain
    # unavailable; no identity is inferred from a missing pre-IW12 metric.
    for child, parent in (
        ("automation.exceptions_unavailable", "automation.exceptions_active"),
        ("automation.exceptions_unassigned", "automation.exceptions_active"),
        ("automation.exception_sources_complete", "automation.exception_sources_expected"),
        ("automation.platform_stale", "automation.platform_running"),
        ("automation.workflow_stale", "automation.workflow_running"),
        ("email.blocked", "email.retrying"),
        ("email.events_unmatched", "email.events_received"),
        ("email.partial_delivery", "email.created"),
        ("email.provider_failure", "email.created"),
        ("email.complaint", "email.created"),
        ("email.accepted", "email.created"),
    ):
        if child in groups and parent in groups:
            a,b=value(child),value(parent)
            if a is not None and b is not None and a>b:
                invalid.update((child,parent))
    for prefix, parts in (
        ("automation.platform_", ("succeeded","failed","retry","interrupted")),
        ("automation.workflow_", ("succeeded","failed","retry","interrupted")),
        ("email.", ("sent","uncertain","dead","retry")),
    ):
        keys=[prefix+"attempt_"+part for part in parts]
        end=prefix+"attempt_ends"
        if all(k in groups for k in [end,*keys]):
            counts=[value(k) for k in [end,*keys]]
            if all(v is not None for v in counts) and sum(counts[1:])>counts[0]:
                invalid.update([end,*keys])
    for key,(num,den,scale) in WEIGHTED.items():
        if key.startswith("growth.") and key not in groups:
            continue
        n,d,m=value(num),value(den),value(key)
        if n is None or d is None:
            invalid.add(key)
        elif (key.startswith("growth.") and n > d) or (d == 0 and (m is not None or n != 0)) or (d and (
            m is None or abs(m-Decimal(n)*scale/d)>Decimal("0.000001"))):
            invalid.update((key,num,den))
    completed,failed=value("ai.completed"),value("ai.failed")
    if completed is not None and failed is not None:
        terminal=completed+failed
        for key,n in (("ai.success_rate",completed),("ai.failure_rate",failed)):
            m=value(key)
            if (not terminal and m is not None) or (terminal and (m is None or
                abs(m-Decimal(n)*100/terminal)>Decimal("0.000001"))):
                invalid.update((key,"ai.completed","ai.failed"))
    # Monetary stock identity is dimension-specific, never a sum across currencies.
    balance_keys = ("finance.outstanding", "finance.overdue_value", "finance.upcoming_value", "finance.undated_value")
    if all(key in groups for key in balance_keys):
        dimensions = [{r.dimension: r.value for r in groups[key] if r.status == "measured"} for key in balance_keys]
        if all(dimensions) and (any(set(d) != set(dimensions[0]) for d in dimensions[1:]) or
                any(dimensions[0][code] != sum(d[code] for d in dimensions[1:])
                    for code in dimensions[0] if all(code in d for d in dimensions[1:]))):
            invalid.update(balance_keys)
    # Propagate invalid components to dependent ratios.
    for key,(num,den,_) in WEIGHTED.items():
        if num in invalid or den in invalid:
            invalid.add(key)
    if invalid.intersection(("ai.completed","ai.failed")):
        invalid.update(("ai.success_rate","ai.failure_rate"))
    return tuple(r for r in readings if r.key not in invalid) + tuple(
        Reading(k,None,status="unavailable") for k in sorted(invalid))
