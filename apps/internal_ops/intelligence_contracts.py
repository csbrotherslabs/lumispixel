"""IW5 versioned metric contracts; persisted metadata is never executable."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as utc_timezone
from decimal import Decimal
from types import MappingProxyType

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from .access import Capability, has_capability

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
]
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
        if self.status == "measured" and REGISTRY[self.key].unit == "count" and self.value != int(self.value):
            raise ValidationError("Counts must be integral.")
        if not isinstance(self.dimension, str) or len(self.dimension) > 100:
            raise ValidationError("Invalid dimension.")


def authorize(user, key):
    """Fresh identity/assignment on every public read; deny unknown keys."""
    contract = REGISTRY.get(key)
    if contract is None or not getattr(user, "is_authenticated", False):
        raise PermissionDenied
    actor = get_user_model().objects.filter(pk=user.pk).select_related(
        "employee_profile__role", "employee_profile__department").first()
    if actor is None or not actor.is_active:
        raise PermissionDenied
    if contract.capability == FINANCE_ADMIN:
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
