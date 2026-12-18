"""IW5 versioned metric contracts; persisted metadata is never executable."""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone as utc_timezone
from decimal import Decimal
from types import MappingProxyType

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from .access import Capability, has_capability, can_enter_internal
from apps.automation.metric_contracts import automation_rows, email_rows

FINANCE_ADMIN = "superuser-only"


@dataclass(frozen=True)
class Contract:
    key: str
    label: str
    unit: str
    kind: str
    capability: str
    source: str
    description: str
    freshness_seconds: int = 3600
    version: int = 1

    def metadata(self):
        return {k: v for k, v in vars(self).items() if k not in ("key", "version")}


def _domain(prefix, capability, source, rows):
    return [Contract(prefix + "." + key, label, unit, kind, capability, source, description)
            for key, label, unit, kind, description in rows]


_contracts = [
    *_domain("customer", Capability.CUSTOMER_READ.value, "accounts.User and one-to-one customer profiles", [
        ("registered", "Registered customers", "count", "stock", "Distinct retained accounts with either customer profile."),
        ("enabled", "Login-eligible customers", "count", "stock", "Current customer accounts satisfying User.can_login; not engagement."),
        ("registrations", "Retained customer account registrations", "count", "flow", "Current customer population by account creation; not conversion or deleted-account history."),
        ("photographers", "Photographer profiles", "count", "stock", "Retained photographer profiles."),
        ("clients", "Client profiles", "count", "stock", "Retained registered client profiles, not photographer CRM contacts."),
        ("overlap", "Dual-profile customers", "count", "stock", "Accounts with both profiles."),
        ("new_photographers", "New retained photographer profiles", "count", "flow", "Profile created_at within the selected period; retained records only."),
        ("new_clients", "New retained client profiles", "count", "flow", "Profile created_at within the selected period; retained records only."),
        ("studio_classified", "Studio-classified profiles", "count", "stock", "Photographer profiles currently classified as studio; not studio formation history."),
    ]),
    *_domain("subscription", Capability.BILLING_READ.value, "billing.Subscription", [
        ("total", "Subscription records", "count", "stock", "All retained subscription records."),
        ("active", "Active subscriptions", "count", "stock", "Current active status, not proof of payment."),
        ("past_due", "Past-due subscriptions", "count", "stock", "Current past_due status."),
        ("free_interval", "Active free-interval subscriptions", "count", "stock", "Active subscription with free billing interval; not revenue."),
        ("active_by_plan", "Active subscriptions by plan", "count", "stock", "Active records grouped by stable plan ID."),
        ("by_provider_status", "Subscriptions by provider and status", "count", "stock", "Current records grouped by provider and status."),
    ]),
    *_domain("finance", FINANCE_ADMIN, "clients.ClientInvoice / InvoicePayment / PaymentRefund / InvoiceCredit", [
        ("issued_invoices", "Issued invoice records", "count", "stock", "Current sent, partially paid or paid invoices."),
        ("completed_payments", "Recorded completed payments", "count", "flow", "Completed retained payment records by paid_at; not provider settlements."),
        ("gross_payments", "Gross recorded payment volume", "currency", "flow", "Completed recorded payments by paid_at and invoice currency, before refunds."),
        ("completed_refunds", "Recorded completed refunds", "count", "flow", "Completed retained refund records by refunded_at."),
        ("refund_volume", "Recorded refund volume", "currency", "flow", "Completed recorded refunds by refunded_at and invoice currency."),
        ("applied_credits", "Recorded applied credit value", "currency", "flow", "Unavailable: credit application events and timing not reliably recorded; non-cash."),
        ("failed_payments", "Failed recorded payments", "count", "flow", "Currently failed payment records created in the period; not processor attempt count."),
        ("outstanding", "Outstanding invoice value", "currency", "stock", "Current issued balances reconciled against supported ledger components."),
        ("overdue", "Overdue invoice count", "count", "stock", "Issued positive balances with due_date before UTC today."),
        ("upcoming", "Current or future due invoices", "count", "stock", "Issued positive balances with due_date on or after UTC today."),
        ("undated", "Outstanding invoices without due date", "count", "stock", "Issued positive balances with no due date."),
        ("overdue_value", "Overdue invoice value", "currency", "stock", "Reconciled overdue balances by currency."),
        ("platform_revenue", "LumisPixel revenue", "currency", "flow", "Unavailable until authoritative platform revenue source is verified."),
    ]),
    *_domain("employee", Capability.EMPLOYEE_MANAGE.value, "internal_ops.EmployeeProfile / Department", [
        ("active", "Active employee profiles", "count", "stock", "Current active profile status."),
        ("eligible", "Eligible internal employees", "count", "stock", "Directory eligibility predicate."),
        ("departments", "Active departments", "count", "stock", "Current active departments."),
        ("by_department", "Eligible employees by department", "count", "stock", "Eligible employee counts by stable department ID."),
        ("assignment_exceptions", "Active profiles not eligible", "count", "stock", "Active profiles failing directory eligibility; not a security incident count."),
    ]),
    *_domain("support", Capability.SUPPORT_MANAGE.value, "internal_ops.SupportTicket / SupportTicketComment", [
        ("open", "open tickets", "count", "stock", "Current scoped ticket count: open. Backlog excludes resolved and closed."),
        ("in_progress", "in progress tickets", "count", "stock", "Current scoped ticket count: in_progress. Backlog excludes resolved and closed."),
        ("waiting_customer", "waiting customer tickets", "count", "stock", "Current scoped ticket count: waiting_customer. Backlog excludes resolved and closed."),
        ("backlog", "backlog tickets", "count", "stock", "Current scoped ticket count: backlog. Backlog excludes resolved and closed."),
        ("overdue", "overdue tickets", "count", "stock", "Current scoped ticket count: overdue. Backlog excludes resolved and closed."),
        ("urgent", "urgent tickets", "count", "stock", "Current scoped ticket count: urgent. Backlog excludes resolved and closed."),
        ("unassigned", "unassigned tickets", "count", "stock", "Current scoped ticket count: unassigned. Backlog excludes resolved and closed."),
        ("urgent_unassigned", "urgent unassigned tickets", "count", "stock", "Current scoped ticket count: urgent_unassigned. Backlog excludes resolved and closed."),
        ("created", "Retained tickets created", "count", "flow", "Retained tickets created within period."),
        ("response_seconds", "Average first public staff response seconds", "seconds", "flow", "Creation cohort; first attributable public staff reply as observed now, valid timestamps only."),
        ("response_count", "Response observations", "count", "flow", "Creation cohort with valid first public staff reply."),
        ("response_total_seconds", "Total first response seconds", "seconds", "flow", "Sum over valid response observations."),
        ("resolution_seconds", "Average recorded resolution seconds", "seconds", "flow", "Currently final tickets with valid resolved_at in period; not immutable lifecycle history."),
        ("resolution_count", "Resolution observations", "count", "flow", "Valid currently final resolution records in period."),
        ("resolution_total_seconds", "Total resolution seconds", "seconds", "flow", "Sum over valid resolution observations."),
        ("sla_compliance", "SLA compliance", "percent", "flow", "Unavailable: mutable deadlines and reopen history do not establish SLA compliance."),
    ]),
    *_domain("ai", Capability.AI_READ.value, "ai_engine.AIJob / billing.AIUsageTransaction", [
        ("submitted", "Retained AI jobs submitted", "count", "flow", "Queued_at in period; one job, not attempt."),
        ("queued", "AI jobs queued", "count", "stock", "Current retained job status."),
        ("running", "AI jobs running", "count", "stock", "Current retained job status."),
        ("completed", "AI jobs completed", "count", "stock", "Current retained job status."),
        ("failed", "AI jobs failed", "count", "stock", "Current retained job status."),
        ("cancelled", "AI jobs cancelled", "count", "stock", "Current retained job status."),
        ("success_rate", "Current terminal job success rate", "percent", "stock", "Completed / (completed + failed); excludes cancellation, not attempt rate."),
        ("failure_rate", "Current terminal job failure rate", "percent", "stock", "Failed / (completed + failed)."),
        ("processing_seconds", "Average recorded execution seconds", "seconds", "flow", "Currently completed jobs with valid completion in period; mutable attempt timestamps, not CPU time."),
        ("processing_count", "Execution observations", "count", "flow", "Valid completed-job timestamp pairs."),
        ("processing_total_seconds", "Total recorded execution seconds", "seconds", "flow", "Sum of valid completed-job timestamp differences."),
        ("queue_seconds", "Average recorded queue-to-start seconds", "seconds", "flow", "Jobs with valid start in period; original queued_at to recorded start, not per-attempt wait."),
        ("queue_count", "Queue timing observations", "count", "flow", "Valid queue/start pairs."),
        ("queue_total_seconds", "Total recorded queue-to-start seconds", "seconds", "flow", "Sum of valid queue/start differences."),
        ("settled_units", "Gross settled AI units", "count", "flow", "Validated settlement events in period; excludes reserves, releases and grants."),
        ("reversed_units", "Reversed AI units", "count", "flow", "Validated reversal events in period; can refer to earlier settlements."),
        ("processing_cost", "AI processing cost", "currency", "flow", "Unavailable: no verified cost ledger."),
    ]),
    *_domain("storage", Capability.STORAGE_READ.value, "galleries.Gallery / tenant_integrity.consistent", [
        ("logical_bytes", "Logical gallery bytes", "bytes", "stock", "All retained ownership-consistent galleries, including archived and soft-deleted; not physical provider bytes."),
        ("galleries", "Retained consistent galleries", "count", "stock", "Same population as logical bytes."),
        ("average_bytes", "Average logical bytes per gallery", "bytes", "stock", "Logical bytes divided by gallery count."),
        ("excluded_galleries", "Ownership-inconsistent galleries", "count", "stock", "Excluded from logical storage population."),
        ("quota_utilization", "Storage quota utilization", "percent", "stock", "Unavailable pending quota/allowance coverage reconciliation."),
        ("provider_cost", "Storage provider cost", "currency", "flow", "Unavailable: no verified provider bill."),
    ]),
    *_domain("system", Capability.SYSTEM_ALERT_ANY.value, "internal_ops.SystemAlert", [
        ("active", "Unresolved alerts", "count", "stock", "Open and acknowledged alerts in authorized scope."),
        ("critical", "Critical unresolved alerts", "count", "stock", "Unresolved critical alerts."),
        ("warning", "Warning unresolved alerts", "count", "stock", "Unresolved warning alerts."),
        ("dependency_health", "Dependency health", "count", "stock", "Unavailable: no complete persisted check evidence."),
    ]),
    *_domain("approval", Capability.APPROVAL_READ_ALL.value, "internal_ops.ApprovalRequest", [
        ("pending", "Pending approvals", "count", "stock", "Visible pending requests."),
        ("approved_resource", "Approved resource requests", "count", "stock", "Visible approved typed resource requests; not proof of execution eligibility."),
    ]),
    *_domain("automation", Capability.AUTOMATION_READ.value, "automation.monitoring.snapshot", [
        ("failed", "Failed automation jobs", "count", "stock", "Current failed job records."),
        ("overdue", "Overdue automation jobs", "count", "stock", "Pending/retry available more than 15 minutes ago."),
    ]),
    *_domain("email", Capability.EMAIL_READ.value, "notifications.EmailDelivery / automation.email_monitoring", [
        ("dead", "Dead or failed email records", "count", "stock", "Current dead and legacy failed outbox records."),
        ("uncertain", "Uncertain email records", "count", "stock", "Current uncertain outbox records."),
        ("overdue", "Overdue email records", "count", "stock", "Existing monitoring backlog predicate."),
        ("exceptions", "Dead, failed or uncertain emails", "count", "stock", "Distinct outbox records in these statuses."),
        ("accepted", "Accepted email records", "count", "flow", "Currently sent records created in period; not delivery proof."),
        ("provider_accepted", "Brevo accepted records", "count", "flow", "Current attempt provider evidence denominator."),
        ("provider_delivered", "Accepted records with full delivery evidence", "count", "flow", "Accepted current Brevo attempts with all recipients evidenced delivered."),
        ("delivery_rate", "Delivery evidence rate", "percent", "flow", "Full delivery evidence / Brevo accepted; not general deliverability."),
        ("financial_accepted", "Accepted financial emails", "count", "flow", "Currently sent invoice issue and receipt records created in period."),
    ]),
]
# IW9 changes the source/availability contract. Keep historical v1 definitions
# intact; never compare v1 observations to v2.
_finance_v2 = {
    "issued_invoices": "Current retained issued records; unavailable on shared financial integrity failure.",
    "completed_payments": "Completed retained payment records by paid_at; only reconciled data, not provider settlement.",
    "gross_payments": "Reconciled completed recorded cash by paid_at and invoice currency, before refunds.",
    "completed_refunds": "Completed retained refunds by refunded_at; only reconciled data.",
    "refund_volume": "Reconciled completed recorded refunds by refunded_at and invoice currency.",
    "applied_credits": "Dated CreditApplication evidence in period; non-cash; no inferred legacy dates.",
    "failed_payments": "Currently failed payment records created in period; not provider attempts.",
    "outstanding": "Current issued total less reconciled net cash and applied credits; observed stock.",
    "overdue": "Current positive reconciled issued balances due before UTC today.",
    "upcoming": "Current positive reconciled issued balances due on or after UTC today.",
    "undated": "Current positive reconciled issued balances with no due date.",
    "overdue_value": "Current reconciled overdue balances by currency.",
}
_contracts = [replace(c, version=2,
    source="IW9 shared financial_scope / ClientInvoice / InvoicePayment / PaymentRefund / CreditApplication",
    description=_finance_v2[c.key.split(".", 1)[1]] + (
        " Zero only for a currency observed on a retained issued invoice; otherwise unavailable."
        if c.unit == "currency" and c.kind == "flow" else ""))
    if c.key.startswith("finance.") and c.key.split(".", 1)[1] in _finance_v2 else c
    for c in _contracts]
_contracts += _domain("finance", FINANCE_ADMIN, "IW9 reconciled financial evidence", [
    ("credit_applications", "Recorded credit applications", "count", "flow", "Dated retained non-cash applications in period."),
    ("upcoming_value", "Upcoming outstanding value", "currency", "stock", "Current reconciled balances due on or after UTC today."),
    ("undated_value", "Undated outstanding value", "currency", "stock", "Current reconciled balances without a due date."),
])
_contracts += _domain("finance_reconciliation", Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ.value,
    "IW9 shared financial_scope / existing notification reconciliation", [
    ("failed_checks", "Financial integrity checks with findings", "count", "stock", "Number of failed check categories, not distinct affected records."),
    ("findings", "Financial integrity findings", "count", "stock", "Sum of affected records across checks; records can appear more than once."),
    ("email_uncertain", "Financial email outcomes uncertain", "count", "stock", "Current invoice, receipt and booking-balance outbox records; not payment provider outcomes."),
    ("email_failed", "Financial email failures", "count", "stock", "Current dead or failed financial email records."),
    ("missing_invoice_email", "Missing invoice issue evidence", "count", "stock", "Existing business-to-outbox invoice issue check; unavailable without configured cutoff."),
])
_contracts += _domain("subscription", Capability.FINANCE_PLATFORM_READ.value,
    "billing.Subscription / SubscriptionLifecycleEvent / PlanPrice (readiness flags only)", [
    ("provider_managed", "Provider-managed or referenced subscriptions", "count", "stock", "Provider non-none or external identifiers present; not proof of payment."),
    ("provider_none_with_refs", "Unmanaged subscriptions with provider references", "count", "stock", "Provider none with either external identifier."),
    ("provider_missing_refs", "Provider subscriptions with missing references", "count", "stock", "Non-none provider lacking either external identifier."),
    ("duplicate_provider_refs", "Subscriptions sharing a provider subscription reference", "count", "stock", "Affected subscription records, not distinct duplicate keys."),
    ("invalid_provider", "Unrecognized subscription providers", "count", "stock", "Provider outside configured choices."),
    ("invalid_period", "Invalid subscription period order", "count", "stock", "Both boundaries present and end is not later than start."),
    ("cancel_scheduled", "Subscriptions flagged for end-of-period cancellation", "count", "stock", "Current flag only; not observed churn."),
    ("without_lifecycle", "Subscriptions without lifecycle evidence", "count", "stock", "Retained subscriptions with no local observed event; pre-IW9 coverage may be absent."),
    ("lifecycle_drift", "Latest lifecycle state differs from current state", "count", "stock", "Compares recorded plan, status, interval, provider and cancel flag only; not a provider reconciliation."),
    ("checkout_flags", "Active paid-price checkout flags", "count", "stock", "Catalog flags on non-Free plans; hard launch restriction remains independent."),
    ("provisioned", "Observed subscription provisioning events", "count", "flow", "Retained local provision events; not total customer acquisition."),
    ("plan_changes", "Observed local plan-change events", "count", "flow", "Retained local events with a changed plan; repeated changes count separately."),
    ("active_exits", "Observed transitions out of active", "count", "flow", "Retained local transitions from active to another status; not paid churn."),
    ("active_entries", "Observed transitions into active", "count", "flow", "Retained non-provision local transitions into active; not paid acquisition."),
    ("invalid_events", "Invalid lifecycle event records", "count", "flow", "Events failing local state/source contract in period; no raw payload exposed."),
    ("mrr", "Monthly recurring revenue", "currency", "stock", "Unavailable until authoritative recurring charge evidence exists."),
    ("arr", "Annual recurring revenue", "currency", "stock", "Unavailable until verified MRR exists."),
    ("collections", "Platform collections", "currency", "flow", "Unavailable: no authoritative platform payment ledger."),
    ("paid_retention", "Paid subscription retention", "percent", "flow", "Unavailable: no verified paid cohort and complete provider lifecycle."),
    ("paid_churn", "Paid subscription churn", "percent", "flow", "Unavailable: no verified paid cohort and complete provider lifecycle."),
    ("provider_health", "Payment provider health", "count", "stock", "Unavailable: no verified live payment provider probe or settlement feed."),
])
_contracts += [
    *_domain("resource", Capability.STORAGE_READ.value, "IW10 quota admission population", [
        ("billed_bytes","Billed gallery bytes","bytes","stock","All retained gallery counters used in quota admission."),
        ("reserved_bytes","Active multipart reserved bytes","bytes","stock","Declared bytes in active multipart reservations."),
        ("committed_bytes","Committed storage bytes","bytes","stock","Billed gallery bytes plus active multipart reservations."),
    ]),
    *_domain("resource", Capability.AI_READ.value, "ai_engine.ProcessingAttempt", [
        ("attempt_starts","Observed attempt starts","count","flow","Retained ownership-consistent attempts started in the period; no legacy backfill."),
        ("attempt_ends","Observed attempt ends","count","flow","Retained ownership-consistent attempts with recorded end in the period."),
        ("attempt_failures","Observed failed attempts","count","flow","Failed attempts with recorded end in the period."),
    ]),
    *_domain("resource", Capability.INFRASTRUCTURE_COST_READ.value, "internal_ops.InfrastructureCostRecord", [
        ("cost_pool_coverage","Reported cost pools for previous closed month","count","stock","Number of imported reported pools in previous closed UTC month; not expense completeness or collected revenue."),
    ]),
]
# IW11: new semantics are versioned; v1 remains immutable in storage.
_contracts = [replace(c, version=2, label="Verified healthy critical dependencies",
    source="IW11 latest dependency evidence", description="Count of fresh healthy critical dependency checks; unavailable without definitive evidence.")
    if c.key == "system.dependency_health" else c for c in _contracts]
_contracts += _domain("system", Capability.SYSTEM_ALERT_ANY.value, "IW11 reliability rollups and current incident evidence", [
    ("critical_dependencies_unknown", "Critical dependencies unverified", "count", "stock", "Configured or unconfigured critical contracts without fresh definitive evidence."),
    ("active_incidents", "Active infrastructure incidents", "count", "stock", "Recorded incidents not resolved or closed; includes recovery verification."),
    ("critical_incidents", "Active SEV1 incidents", "count", "stock", "Recorded unresolved SEV1 incidents."),
    ("capabilities_at_risk", "Potentially affected capabilities", "count", "stock", "Distinct registered capabilities linked to active incidents; not affected customers."),
    ("public_availability", "Observed public availability", "percent", "flow", "Healthy public liveness minute bins / definitive bins; not time-weighted uptime."),
    ("public_coverage", "Public monitoring coverage", "percent", "flow", "Definitive public liveness minute bins / nominal 1440 minutes per UTC day."),
    ("public_healthy_minutes", "Healthy public minute bins", "count", "flow", "Definitive healthy bins; failure takes precedence within a minute."),
    ("public_observed_minutes", "Definitive public minute bins", "count", "flow", "Healthy or failed bins; missing evidence excluded."),
    ("public_expected_minutes", "Nominal public monitoring minutes", "count", "flow", "1440 per represented complete UTC day; not evidence of historical configuration."),
    ("incident_count", "Recorded detected incidents", "count", "flow", "Detection event cohort, not total actual outages."),
    ("incident_recurrences", "Recorded recurrent incidents", "count", "flow", "Detected incidents with a prior closed occurrence on same dependency."),
    ("incident_relapses", "Recorded incident relapses", "count", "flow", "Relapse events in period."),
    ("mttd_seconds", "Mean detection time", "seconds", "flow", "First failing evidence to detection; event cohort with valid timestamps."),
    ("mttd_count", "MTTD valid samples", "count", "flow", "Valid timing event count."),
    ("mttd_total_seconds", "MTTD total seconds", "seconds", "flow", "Sum of valid timing event durations."),
    ("mtta_seconds", "Mean acknowledgement time", "seconds", "flow", "Response cycle start to acknowledgement; event cohort with valid timestamps."),
    ("mtta_count", "MTTA valid samples", "count", "flow", "Valid timing event count."),
    ("mtta_total_seconds", "MTTA total seconds", "seconds", "flow", "Sum of valid timing event durations."),
    ("mttr_seconds", "Mean verified recovery time", "seconds", "flow", "Response cycle start to verified recovery; event cohort with valid timestamps."),
    ("mttr_count", "MTTR valid samples", "count", "flow", "Valid timing event count."),
    ("mttr_total_seconds", "MTTR total seconds", "seconds", "flow", "Sum of valid timing event durations."),
])
# IW12 additions use new metric keys; previously published definitions stay immutable.
_contracts += _domain("automation", Capability.AUTOMATION_READ.value,
    "IW12 execution records / attempts / operational exceptions", automation_rows())
_contracts += _domain("email", Capability.EMAIL_READ.value,
    "IW12 outbox / attempt / provider / suppression / intent evidence", email_rows())
from .iw14_contracts import GROWTH_ROWS
_contracts += _domain("growth", Capability.GROWTH_READ.value,
    "IW14 product event evidence / governed cohort definitions", GROWTH_ROWS)
from .iw14_contracts import MARKETING_FINANCE_ROWS
_contracts += _domain("finance", FINANCE_ADMIN, "IW14 governed marketing evidence", MARKETING_FINANCE_ROWS)
REGISTRY = MappingProxyType({contract.key: contract for contract in _contracts})
if len(REGISTRY) != len(_contracts):
    raise RuntimeError("Duplicate metric contract")


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime

    def __post_init__(self):
        if not all(isinstance(x, datetime) and timezone.is_aware(x) for x in (self.start, self.end)):
            raise ValidationError("Timezone-aware period required.")
        start = self.start.astimezone(utc_timezone.utc)
        end = self.end.astimezone(utc_timezone.utc)
        if start >= end or end - start > timedelta(days=366):
            raise ValidationError("Invalid or excessively large reporting period.")
        object.__setattr__(self, "start", start)
        object.__setattr__(self, "end", end)

    def previous(self):
        return Period(self.start - (self.end - self.start), self.start)


@dataclass(frozen=True)
class Reading:
    key: str
    value: Decimal | int | None
    dimension: str = ""
    status: str = "measured"

    def __post_init__(self):
        if self.key not in REGISTRY or self.status not in ("measured", "unavailable"):
            raise ValidationError("Invalid reading contract.")
        if self.status == "unavailable":
            if self.value is not None:
                raise ValidationError("Unavailable readings cannot contain values.")
        elif (isinstance(self.value, bool) or not isinstance(self.value, (Decimal, int))
              or not Decimal(self.value).is_finite() or self.value < 0):
            raise ValidationError("Measured values must be finite nonnegative exact numbers.")
        if self.status == "measured" and REGISTRY[self.key].unit == "percent" and self.value > 100:
            raise ValidationError("Percent exceeds 100.")
        if self.status == "measured" and REGISTRY[self.key].unit == "count" and self.value != int(self.value):
            raise ValidationError("Counts must be integral.")
        if not isinstance(self.dimension, str) or len(self.dimension) > 100:
            raise ValidationError("Invalid dimension.")


def fresh_actor(user):
    """Reload current identity and assignment; never trust cached role state."""
    if not getattr(user, "is_authenticated", False):
        raise PermissionDenied
    actor = get_user_model().objects.filter(pk=user.pk).select_related(
        "employee_profile__role", "employee_profile__department").first()
    if actor is None or not can_enter_internal(actor, getattr(actor, "employee_profile", None)):
        raise PermissionDenied
    return actor


def authorize(user, key):
    """Global snapshot authorization; limited record scopes use live selectors."""
    if key not in REGISTRY:
        raise PermissionDenied
    return authorize_actor(fresh_actor(user), key)


def authorize_actor(actor, key):
    """Private read helper for a freshly loaded actor; no caller-supplied role."""
    contract = REGISTRY.get(key)
    if contract is None:
        raise PermissionDenied
    if contract.capability == Capability.GROWTH_READ.value:
        if (not actor.can_login or actor.account_status != actor.AccountStatus.ACTIVE
                or not actor.email_verified or actor.required_password_reset
                or not all(has_capability(actor, cap, getattr(actor, "employee_profile", None))
                           for cap in (Capability.GROWTH_READ, Capability.CUSTOMER_READ, Capability.PHOTOGRAPHER_READ))):
            raise PermissionDenied
    elif contract.capability == FINANCE_ADMIN:
        if not actor.is_superuser:
            raise PermissionDenied
    elif not has_capability(actor, contract.capability, getattr(actor, "employee_profile", None)):
        raise PermissionDenied
    return contract


def require_elapsed_period(period):
    if not isinstance(period, Period) or period.end > timezone.now():
        raise ValidationError("A bounded reporting period ending no later than now is required.")
    return period


def growth_percent(current, previous):
    if current is None or previous is None or previous == 0:
        return None
    return (Decimal(current) - Decimal(previous)) * 100 / Decimal(previous)
