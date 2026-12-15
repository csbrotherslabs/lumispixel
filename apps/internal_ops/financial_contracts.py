"""IW9 read contracts. Platform billing is not photographer transaction volume."""
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType

from django.db.models import Count, Q
from django.utils import timezone

from apps.billing.models import Subscription
from .access import Capability, fresh_capability_actor
from .intelligence_contracts import REGISTRY
from .intelligence_snapshots import _current_day
from .models import MetricSnapshot


@dataclass(frozen=True)
class FinancialContract:
    domain: str
    label: str
    source: str
    basis: str
    unit: str
    availability: str
    capability: Capability
    version: int = 1


P = Capability.FINANCE_PLATFORM_READ
F = Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ
CONTRACTS = MappingProxyType({
    "active": FinancialContract("platform", "Active subscriptions", "billing.Subscription", "Current active state; not payment proof", "count", "measured", P),
    "past_due": FinancialContract("platform", "Past-due subscriptions", "billing.Subscription", "Current past_due status, not a monetary balance", "count", "measured", P),
    "unmanaged": FinancialContract("platform", "Unmanaged subscriptions", "billing.Subscription", "No provider or provider identifiers; includes Free", "count", "measured", P),
    "mrr": FinancialContract("platform", "Monthly recurring revenue", "Verified recurring billing source required", "Recurring contractual charges by currency at observation time", "currency", "unavailable", P),
    "arr": FinancialContract("platform", "Annual recurring revenue", "Verified recurring billing source required", "Twelve times verified MRR in the same currency", "currency", "unavailable", P),
    "platform_collections": FinancialContract("platform", "Platform collections", "Verified platform payment source required", "Completed platform payments by currency and period", "currency", "unavailable", P),
    "issued_invoices": FinancialContract("photographer", "Issued photographer invoices", "IW5 finance.issued_invoices snapshot", "Current retained issued records; UTC daily observation", "count", "snapshot", F),
})


def platform_summary(user):
    fresh_capability_actor(user, P)
    return Subscription.objects.aggregate(
        active_count=Count("pk", filter=Q(status=Subscription.Status.ACTIVE)),
        past_due_count=Count("pk", filter=Q(status=Subscription.Status.PAST_DUE)),
        provider_none_count=Count("pk", filter=Q(provider=Subscription.Provider.NONE,
                                                 provider_customer_id="", provider_subscription_id="")),
    )


def platform_money(user):
    fresh_capability_actor(user, P)
    # Never substitute catalog prices, AI units or photographer payments.
    return tuple({"label": c.label, "value": None, "reason": c.source}
                 for c in CONTRACTS.values() if c.domain == "platform" and c.availability == "unavailable")


def photographer_invoice_snapshot(user):
    """Deliberate, narrow aggregate grant; no existing superuser-only API is widened."""
    fresh_capability_actor(user, F)
    now = timezone.now()
    period = _current_day(now)
    contract = REGISTRY["finance.issued_invoices"]
    row = MetricSnapshot.objects.filter(definition__key=contract.key, definition__version=contract.version,
        dimension="", period_start=period.start, period_end=period.end, status="measured",
        run__status__in=("succeeded", "partial"),
        **{"definition__" + field: value for field, value in contract.metadata().items()},
        refresh_failed_at__isnull=True, calculated_at__lte=now).values("value", "calculated_at").first()
    if row is None or (now - row["calculated_at"]).total_seconds() > contract.freshness_seconds:
        return {"value": None, "as_of": None}
    value = row["value"]
    if value is None or value < 0 or value != int(value):
        return {"value": None, "as_of": None}
    return {"value": int(value), "as_of": row["calculated_at"]}


def catalog_prices(plan):
    return [{"label": price.get_billing_interval_display(),
             "amount": None if price.amount_cents is None else f"{price.currency} {Decimal(price.amount_cents) / Decimal(100):,.2f}",
             "active": price.is_active, "checkout": price.checkout_enabled}
            for price in plan.prices.all()]
