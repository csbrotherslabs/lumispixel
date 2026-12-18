"""Code-owned report definitions; metrics remain owned by the IW5 registry."""
from dataclasses import dataclass
from types import MappingProxyType

from ..access import Capability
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
    adapter: str = "history"
    capabilities: tuple[Capability, ...] = ()

    @property
    def available(self):
        return bool(self.metrics) or self.adapter == "customer_segments"

    @property
    def currency_required(self):
        return self.key == "IR05" or any(METRICS[key].unit == "currency" for key in self.metrics)

    @property
    def dependencies(self):
        keys = set(self.metrics)
        for key in self.metrics:
            keys.update(COHORT_FAMILY.get(key, ()))
            keys.update(WEIGHTED.get(key, ())[:2])
        return tuple(sorted(keys))

def _definition(key, title, domain, *metrics, sensitivity="internal", version=1,
                adapter="history", capabilities=()):
    return ReportDefinition(key, title, domain, metrics, version=version,
                            sensitivity=sensitivity, adapter=adapter, capabilities=capabilities)

# Planned definitions are not discoverable until a sanctioned source exists.
# No user-authored metric keys, dimensions, code or SQL.
_ROWS = (
    _definition("EX01", "Executive Performance Summary", "executive",
                "customer.registered", "customer.registrations", "subscription.active",
                "system.public_availability", "system.public_coverage",
                "growth.observed_active_workspaces_30d", "growth.activation_rate",
                "growth.activity_retention_rate", version=2, sensitivity="restricted"),
    _definition("EX02", "Monthly Business Review", "executive",
                "customer.registrations", "customer.new_photographers", "growth.observed_events",
                "subscription.active_entries", "subscription.active_exits", "growth.activation_rate",
                "growth.activity_retention_rate", "growth.observed_marketplace_bookings",
                version=2, sensitivity="restricted"),
    _definition("EX03", "Quarterly Business Review", "executive",
                "customer.registrations", "customer.new_photographers", "growth.observed_events",
                "subscription.active_entries", "subscription.active_exits", "growth.activation_rate",
                "growth.activity_retention_rate", "growth.observed_marketplace_bookings",
                version=2, sensitivity="restricted"),
    _definition("EX04", "Executive Risk & Exceptions Summary", "executive",
                "system.active_incidents", "finance_reconciliation.failed_checks"),
    _definition("GR01", "Customer Acquisition", "growth",
                "customer.registrations", "customer.new_photographers", "customer.new_clients",
                version=2),
    _definition("GR02", "Photographer Activation & Onboarding", "growth",
                "growth.activation_rate", "growth.activated_workspaces", "growth.activation_cohort_size",
                "growth.observed_signup_workspaces", "growth.observed_enabled_workspaces",
                "growth.observed_email_verifications", "growth.observed_onboarding_completions",
                "growth.observed_owner_onboarding_attention", "growth.paid_conversion_rate",
                version=2, sensitivity="restricted"),
    _definition("GR03", "Product Engagement & Adoption", "growth",
                "growth.observed_events", "growth.observed_workspace_days", "growth.active_workspaces_30d",
                "growth.observed_active_workspaces_30d", "growth.observed_gallery_workspaces",
                "growth.observed_upload_workspaces", "growth.observed_crm_workspaces",
                "growth.observed_finalized_uploads", version=2),
    _definition("GR04", "Customer Retention & Inactivity", "growth",
                "growth.activity_retention_rate", "growth.retained_workspaces", "growth.retention_cohort_size",
                "growth.observed_inactive_workspaces_30d", "growth.observed_owner_onboarding_attention",
                version=2, sensitivity="restricted"),
    _definition("GR05", "Customer Segmentation", "growth", version=2, adapter="customer_segments",
                sensitivity="restricted", capabilities=(Capability.CUSTOMER_READ, Capability.CUSTOMER_SEGMENTS_READ)),
    _definition("GR06", "Marketplace Performance", "growth",
                "growth.observed_marketplace_bookings", "growth.observed_marketplace_acknowledgements",
                "growth.marketplace_search_conversion_rate", "growth.observed_marketplace_booking_workspaces",
                "growth.marketplace_eligible_supply", "growth.marketplace_liquidity_rate", version=2),
    _definition("FN01", "Platform Revenue & Collections", "financial",
                "finance.platform_revenue", "subscription.collections", "subscription.mrr",
                "subscription.arr", version=2, sensitivity="restricted"),
    _definition("FN02", "Subscription Performance", "financial",
                "subscription.total", "subscription.active", "subscription.past_due",
                "subscription.free_interval", "subscription.cancel_scheduled",
                "subscription.provisioned", "subscription.active_entries", "subscription.active_exits",
                "subscription.paid_retention", "subscription.paid_churn", "subscription.mrr",
                "subscription.arr", "subscription.provider_health", version=2),
    _definition("FN03", "Plans & Commercial Performance", "financial",
                "subscription.active", "subscription.active_by_plan", "subscription.plan_changes",
                "subscription.checkout_flags", "subscription.provider_managed",
                "subscription.provider_missing_refs", "subscription.lifecycle_drift", version=2),
    _definition("FN04", "Photographer Financial Activity", "financial",
                "finance.issued_invoices", "finance.outstanding", "finance.overdue_value",
                "finance.upcoming_value", "finance.undated_value", "finance.completed_payments",
                "finance.gross_payments", "finance.completed_refunds", "finance.refund_volume",
                "finance.credit_applications", "finance.applied_credits", version=2, sensitivity="restricted"),
    _definition("FN05", "Financial Reconciliation", "financial",
                "finance_reconciliation.failed_checks", "finance_reconciliation.findings",
                "finance_reconciliation.email_uncertain", "finance_reconciliation.email_failed",
                "finance_reconciliation.missing_invoice_email", version=2),
    _definition("IR01", "Storage Utilization", "infrastructure", "storage.logical_bytes",
                "storage.galleries", "storage.average_bytes", "storage.excluded_galleries",
                "storage.quota_utilization", version=2),
    _definition("IR02", "Storage Capacity & Reconciliation", "infrastructure",
                "resource.committed_bytes", "resource.billed_bytes", "resource.reserved_bytes",
                "storage.logical_bytes", version=2),
    _definition("IR03", "AI Credits & Usage", "infrastructure", "ai.settled_units",
                "ai.reversed_units", version=2),
    _definition("IR04", "AI Processing Performance", "infrastructure",
                "resource.attempt_starts", "resource.attempt_ends", "resource.attempt_failures",
                "ai.submitted", "ai.processing_seconds", "ai.queue_seconds",
                "ai.success_rate", "ai.failure_rate", version=2),
    _definition("IR05", "Infrastructure Costs & Economics", "infrastructure",
                "resource.cost_pool_coverage", version=2, sensitivity="restricted"),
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
UNVERIFIED_PLATFORM_METRICS = frozenset((
    "finance.platform_revenue", "subscription.collections", "subscription.mrr", "subscription.arr",
    "subscription.paid_retention", "subscription.paid_churn", "subscription.provider_health",
))
REPORTS = MappingProxyType({r.key: r for r in _ROWS})
if len(REPORTS) != len(_ROWS) or any(
    len(set(r.metrics)) != len(r.metrics) or not set(r.dependencies) <= METRICS.keys()
    or r.adapter not in ("history", "customer_segments")
    or (r.adapter == "customer_segments" and (r.metrics or not r.capabilities))
    for r in _ROWS
):
    raise RuntimeError("Invalid report registry")
