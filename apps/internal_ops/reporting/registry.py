"""Code-owned report definitions; metrics remain owned by the IW5 registry."""
from dataclasses import dataclass
from types import MappingProxyType

from ..intelligence_contracts import REGISTRY as METRICS
from ..intelligence_reconciliation import WEIGHTED
from ..iw14_privacy import COHORT_FAMILY

@dataclass(frozen=True)
class ReportDefinition:
    key: str
    title: str
    domain: str
    metrics: tuple[str, ...]
    version: int = 1
    sensitivity: str = "internal"
    # Empty metrics are explicit pending source adapters, never an empty report.
    formats: tuple[str, ...] = ("pdf", "xlsx", "csv")

    @property
    def dependencies(self):
        keys = set(self.metrics)
        for key in self.metrics:
            keys.update(COHORT_FAMILY.get(key, ()))
            keys.update(WEIGHTED.get(key, ())[:2])
        return tuple(sorted(keys))

def _definition(key, title, domain, *metrics, sensitivity="internal"):
    return ReportDefinition(key, title, domain, metrics, sensitivity=sensitivity)

# Planned definitions are not discoverable until a sanctioned source exists.
# No user-authored metric keys, dimensions, code or SQL.
_ROWS = (
    _definition("EX01", "Executive Performance Summary", "executive", "customer.registered", "customer.registrations", "subscription.active", "system.public_availability"),
    _definition("EX02", "Monthly Business Review", "executive", "customer.registrations", "growth.observed_events", "subscription.active_entries"),
    _definition("EX03", "Quarterly Business Review", "executive", "customer.registrations", "growth.observed_events", "subscription.active_entries"),
    _definition("EX04", "Executive Risk & Exceptions Summary", "executive", "system.active_incidents", "finance_reconciliation.failed_checks"),
    _definition("GR01", "Customer Acquisition", "growth", "customer.registrations", "customer.new_photographers"),
    _definition("GR02", "Photographer Activation & Onboarding", "growth", "growth.activation_rate", "growth.activated_workspaces", "growth.activation_cohort_size", sensitivity="restricted"),
    _definition("GR03", "Product Engagement & Adoption", "growth", "growth.observed_events", "growth.observed_workspace_days", "growth.active_workspaces_30d"),
    _definition("GR04", "Customer Retention & Inactivity", "growth", "growth.activity_retention_rate", "growth.retained_workspaces", "growth.retention_cohort_size", "growth.observed_inactive_workspaces_30d", sensitivity="restricted"),
    _definition("GR05", "Customer Segmentation", "growth"),
    _definition("GR06", "Marketplace Performance", "growth", "growth.observed_marketplace_bookings", "growth.observed_marketplace_acknowledgements", "growth.marketplace_search_conversion_rate"),
    _definition("FN01", "Platform Revenue & Collections", "financial", "finance.platform_revenue", "subscription.collections", sensitivity="restricted"),
    _definition("FN02", "Subscription Performance", "financial", "subscription.active", "subscription.active_exits", "subscription.mrr", "subscription.arr", "subscription.paid_churn"),
    _definition("FN03", "Plans & Commercial Performance", "financial"),
    _definition("FN04", "Photographer Financial Activity", "financial", "finance.issued_invoices", "finance.gross_payments", "finance.refund_volume", sensitivity="restricted"),
    _definition("FN05", "Financial Reconciliation", "financial", "finance_reconciliation.failed_checks", "finance_reconciliation.findings"),
    _definition("IR01", "Storage Utilization", "infrastructure", "storage.logical_bytes", "storage.quota_utilization"),
    _definition("IR02", "Storage Capacity & Reconciliation", "infrastructure", "resource.committed_bytes", "resource.billed_bytes", "resource.reserved_bytes"),
    _definition("IR03", "AI Credits & Usage", "infrastructure", "ai.settled_units", "ai.reversed_units"),
    _definition("IR04", "AI Processing Performance", "infrastructure", "resource.attempt_starts", "resource.attempt_ends", "resource.attempt_failures"),
    _definition("IR05", "Infrastructure Costs & Economics", "infrastructure", "resource.cost_pool_coverage"),
    _definition("OP01", "Platform Reliability", "operations", "system.public_availability", "system.public_coverage"),
    _definition("OP02", "Incident Management", "operations", "system.incident_count", "system.active_incidents"),
    _definition("OP03", "Workers & Queues", "operations"),
    _definition("OP04", "Automation Performance", "operations", "automation.failed", "automation.overdue"),
    _definition("OP05", "Email Delivery Performance", "operations", "email.delivery_rate", "email.exceptions"),
    _definition("OP06", "Customer Support & SLA", "operations", "support.created", "support.backlog", "support.sla_compliance"),
    _definition("OP07", "Operational Exceptions", "operations", "automation.exceptions_active"),
    _definition("TS01", "Security Incident Summary", "governance", sensitivity="restricted"),
    _definition("TS02", "Trust & Safety Case Summary", "governance", sensitivity="restricted"),
    _definition("TS03", "Privacy Request Summary", "governance", sensitivity="restricted"),
    _definition("TS04", "Compliance & Retention Review", "governance", sensitivity="restricted"),
    _definition("TS05", "Remediation & Governance Review", "governance", sensitivity="restricted"),
)
REPORTS = MappingProxyType({r.key: r for r in _ROWS})
if len(REPORTS) != len(_ROWS) or any(
    len(set(r.metrics)) != len(r.metrics) or not set(r.dependencies) <= METRICS.keys()
    for r in _ROWS
):
    raise RuntimeError("Invalid report registry")
