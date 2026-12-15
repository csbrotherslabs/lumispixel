"""Server-owned commercial terms. No provider calls, collection or paid activation."""
import re
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Count, F, Sum
from django.utils import timezone

from .models import PlanPrice, Subscription, SubscriptionCommercialTerms as Terms

# Current catalog uses USD. Accept configured two-decimal currencies only.
CURRENCIES = {"USD", "EUR", "GBP", "CAD", "AUD", "NZD"}
DURATIONS = {0, 1, 3, 6, 12, 24, 36}
MAX_CENTS = 2_147_483_647


def today():
    return timezone.now().date()


def _integer(value, label, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"Invalid {label}.")
    return value


def minor_units(value):
    try:
        text = str(value).strip()
        if len(text) > 16 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", text):
            raise ValueError
        number = Decimal(text)
        if not number.is_finite() or number < 0 or number > Decimal(MAX_CENTS) / 100:
            raise ValueError
        units = number * 100
        if units != units.to_integral_value():
            raise ValueError
        return int(units)
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError("Enter a nonnegative amount with at most two decimal places.") from None


def add_months(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def calculate(price, mode, interval, *, discount_bps=None, fixed_cents=None, custom_cents=None):
    if mode not in Terms.Mode.values or interval not in ("monthly", "annual"):
        raise ValueError("Choose a supported pricing arrangement and billing frequency.")
    if not price.is_active or not price.plan.is_active or price.currency not in CURRENCIES:
        raise ValueError("The selected catalog price is unavailable.")
    if price.billing_interval not in (interval, "custom"):
        raise ValueError("Catalog price does not match the selected billing frequency.")
    base = price.amount_cents
    if base is not None:
        _integer(base, "catalog price", MAX_CENTS)
    if price.billing_interval == "custom" and base is not None:
        raise ValueError("Invalid custom catalog price.")
    if price.billing_interval != "custom" and base is None:
        raise ValueError("The catalog price has no fixed amount.")
    if discount_bps is not None and mode != Terms.Mode.PERCENT or fixed_cents is not None and mode != Terms.Mode.FIXED or custom_cents is not None and mode != Terms.Mode.CUSTOM:
        raise ValueError("Unexpected discount or negotiated amount.")
    if mode in (Terms.Mode.STANDARD, Terms.Mode.PERCENT, Terms.Mode.FIXED) and base is None:
        raise ValueError("A fixed catalog amount is required for this arrangement.")
    if mode == Terms.Mode.STANDARD:
        amount = base
    elif mode == Terms.Mode.PERCENT:
        bps = _integer(discount_bps, "discount percentage", 9999)
        if not bps or not base:
            raise ValueError("A positive discount and catalog price are required.")
        amount = int((Decimal(base) * (10000 - bps) / 10000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    elif mode == Terms.Mode.FIXED:
        discount = _integer(fixed_cents, "fixed discount", MAX_CENTS)
        if not 0 < discount < base:
            raise ValueError("Fixed discount must be below the catalog price; use complimentary for zero.")
        amount = base - discount
    elif mode == Terms.Mode.CUSTOM:
        amount = _integer(custom_cents, "negotiated price", MAX_CENTS)
        if not amount:
            raise ValueError("Use complimentary for a zero negotiated price.")
    else:
        amount = 0
    if mode != Terms.Mode.COMPLIMENTARY and amount == 0 and price.plan.code != "free":
        raise ValueError("Use complimentary for a zero-cost paid plan.")
    if price.plan.code == "free" and amount != 0:
        raise ValueError("The Free plan cannot carry a charge.")
    return amount


def _latest_version(subscription):
    return Terms.objects.filter(subscription=subscription).order_by("-pk").values_list("pk", flat=True).first()


def build_request(subscription, plan, data):
    """Form data is a proposal; amounts and version tokens are server-owned."""
    try:
        interval = data.get("billing_interval", "")
        currency = data.get("currency", "")
        mode = data.get("pricing_mode", "")
        price = PlanPrice.objects.filter(plan=plan, currency=currency, is_active=True,
                                        billing_interval=interval).first()
        if price is None:
            price = PlanPrice.objects.get(plan=plan, currency=currency, is_active=True, billing_interval="custom")
        duration = int(data.get("duration_months", "0"))
        effective = data.get("effective_on", "").strip()
        if effective:
            effective = date.fromisoformat(effective).isoformat()
        bps = minor_units(data.get("discount_percent", "")) if mode == Terms.Mode.PERCENT else None
        fixed = minor_units(data.get("fixed_discount", "")) if mode == Terms.Mode.FIXED else None
        custom = minor_units(data.get("custom_price", "")) if mode == Terms.Mode.CUSTOM else None
        amount = calculate(price, mode, interval, discount_bps=bps, fixed_cents=fixed, custom_cents=custom)
    except (PlanPrice.DoesNotExist, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Invalid pricing arrangement. Check catalog, frequency, currency and amounts.") from exc
    changes = {
        "plan_code": plan.code, "previous_plan_code": subscription.plan.code,
        "commercial_terms": {
            "catalog_price_id": price.pk, "mode": mode, "currency": price.currency,
            "billing_interval": interval, "catalog_amount_cents": price.amount_cents,
            "agreed_amount_cents": amount, "discount_basis_points": bps,
            "fixed_discount_cents": fixed, "custom_amount_cents": custom,
            "duration_months": duration, "effective_on": effective or None,
            "previous_terms_id": _latest_version(subscription),
            "previous_subscription_updated_at": subscription.updated_at.isoformat(),
        },
    }
    validate_request_terms(subscription, changes)
    return changes


def validate_request_terms(subscription, changes, *, lock_price=False):
    from .services import is_provider_managed
    if is_provider_managed(subscription):
        raise ValueError("Provider-managed subscriptions require a dedicated billing workflow.")
    if subscription.plan.code != changes.get("previous_plan_code"):
        raise ValueError("The current plan has changed; submit a new request.")
    data = changes.get("commercial_terms")
    keys = {"catalog_price_id", "mode", "currency", "billing_interval", "catalog_amount_cents",
            "agreed_amount_cents", "discount_basis_points", "fixed_discount_cents", "custom_amount_cents",
            "duration_months", "effective_on", "previous_terms_id", "previous_subscription_updated_at"}
    if not isinstance(data, dict) or set(data) != keys:
        raise ValueError("Invalid commercial terms payload.")
    if data["previous_terms_id"] != _latest_version(subscription) or data["previous_subscription_updated_at"] != subscription.updated_at.isoformat():
        raise ValueError("Subscription or commercial terms have changed; submit a replacement request.")
    prices = PlanPrice.objects.select_related("plan")
    if lock_price:
        prices = prices.select_for_update(of=("self",))
    price_id = _integer(data["catalog_price_id"], "catalog price reference", 2**63 - 1)
    price = prices.filter(pk=price_id, plan__code=changes.get("plan_code"), is_active=True).first()
    if price is None or data["currency"] != price.currency or data["catalog_amount_cents"] != price.amount_cents:
        raise ValueError("Catalog price has changed; submit a replacement request.")
    interval = data["billing_interval"]
    duration = _integer(data["duration_months"], "duration", 36)
    if duration not in DURATIONS or (interval == "annual" and duration % 12):
        raise ValueError("Annual concessions require whole years; choose a supported duration.")
    # Dates are UTC. The request specifies earliest effective date, not a
    # backdated charge or guaranteed activation. A late execution starts now.
    raw_date = data["effective_on"]
    if raw_date is not None:
        if not isinstance(raw_date, str):
            raise ValueError("Invalid effective date.")
        effective = date.fromisoformat(raw_date)
        if effective > today() + timedelta(days=366):
            raise ValueError("Effective date must be within the next year.")
    else:
        effective = today()
    amount = calculate(price, data["mode"], interval, discount_bps=data["discount_basis_points"],
                       fixed_cents=data["fixed_discount_cents"], custom_cents=data["custom_amount_cents"])
    if _integer(data["agreed_amount_cents"], "agreed price", MAX_CENTS) != amount:
        raise ValueError("Agreed price does not match server calculation.")
    return price, effective


def execute_terms(subscription, changes, approval_reference):
    """Called only from the existing locked, authorized approval executor."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Commercial execution requires a transaction.")
    from .services import select_plan
    price, effective = validate_request_terms(subscription, changes, lock_price=True)
    data = changes["commercial_terms"]
    amount = data["agreed_amount_cents"]
    if amount == 0 and effective > today():
        raise ValueError("Complimentary activation is scheduled; execute on or after the effective date.")
    start = max(effective, today())
    current = Terms.objects.filter(subscription=subscription)
    replaced = current.filter(status=Terms.Status.PENDING_PAYMENT)
    if amount == 0:
        replaced = current.filter(status__in=(Terms.Status.ACTIVE, Terms.Status.PENDING_PAYMENT))
    replaced.update(status=Terms.Status.SUPERSEDED, superseded_at=timezone.now())
    terms = Terms.objects.create(
        subscription=subscription, plan=price.plan, catalog_price=price, mode=data["mode"],
        currency=data["currency"], billing_interval=data["billing_interval"],
        catalog_amount_cents=data["catalog_amount_cents"], agreed_amount_cents=amount,
        discount_basis_points=data["discount_basis_points"], fixed_discount_cents=data["fixed_discount_cents"],
        duration_months=data["duration_months"], starts_on=start,
        ends_on=add_months(start, data["duration_months"]) if amount == 0 and data["duration_months"] else None,
        status=Terms.Status.PENDING_PAYMENT if amount else Terms.Status.ACTIVE,
        approval_reference=approval_reference,
    )
    if amount == 0:
        subscription = select_plan(subscription.photographer, price.plan.code, enforce_customer_selectable=False,
                                   approval_reference=approval_reference)
    return subscription, terms


def current_terms(subscription):
    rows = Terms.objects.filter(subscription=subscription, status__in=(Terms.Status.ACTIVE, Terms.Status.PENDING_PAYMENT)).select_related("plan")
    return {row.status: row for row in rows}


def commercial_summary():
    """Approved quotes and active complimentary grants, not revenue."""
    active = Terms.objects.filter(status=Terms.Status.ACTIVE)
    pending = Terms.objects.filter(status=Terms.Status.PENDING_PAYMENT)
    day = today()
    pending_values = list(pending.order_by().values("currency", "billing_interval").annotate(total=Sum("agreed_amount_cents")).order_by("currency", "billing_interval"))
    for row in pending_values:
        row["display"] = f'{row["currency"]} {Decimal(row["total"]) / 100:,.2f}'
    distribution = list(pending.order_by().values("mode").annotate(total=Count("pk")).order_by("mode"))
    concessions = list(Terms.objects.filter(status__in=(Terms.Status.ACTIVE, Terms.Status.PENDING_PAYMENT),
        catalog_amount_cents__gt=F("agreed_amount_cents")).order_by().values("status", "currency", "billing_interval")
        .annotate(total=Sum(F("catalog_amount_cents") - F("agreed_amount_cents"))).order_by("status", "currency", "billing_interval"))
    for row in concessions:
        row["display"] = f'{row["currency"]} {Decimal(row["total"]) / 100:,.2f}'
        row["label"] = Terms.Status(row["status"]).label
    for row in distribution:
        row["label"] = Terms.Mode(row["mode"]).label
    return {
        "active_count": active.count(), "pending_count": pending.count(),
        "expiring_count": active.filter(ends_on__gt=day, ends_on__lte=day + timedelta(days=30)).count(),
        "expired_count": active.filter(ends_on__lte=day).count(),
        "distribution": distribution, "pending_values": pending_values, "concessions": concessions,
        "renewal_attention": active.filter(ends_on__lte=day + timedelta(days=30)).select_related("subscription", "plan").order_by("ends_on", "pk")[:30],
    }


def proposal_display(changes):
    """Read approved/requested snapshot without looking up mutable catalog prices."""
    if not isinstance(changes, dict) or not isinstance(changes.get("commercial_terms"), dict):
        return None
    data = changes["commercial_terms"]
    try:
        currency = data["currency"]
        if currency not in CURRENCIES:
            return None
        amount = _integer(data["agreed_amount_cents"], "agreed price", MAX_CENTS)
        base = data["catalog_amount_cents"]
        if base is not None:
            _integer(base, "catalog price", MAX_CENTS)
        return {"mode": Terms.Mode(data["mode"]).label, "target_plan": changes["plan_code"],
                "previous_plan": changes["previous_plan_code"], "interval": data["billing_interval"],
                "catalog": "Custom" if base is None else f"{currency} {Decimal(base) / 100:,.2f}",
                "agreed": f"{currency} {Decimal(amount) / 100:,.2f}",
                "duration": data["duration_months"], "effective": data["effective_on"],
                "requires_payment": amount > 0}
    except (ValueError, TypeError, KeyError):
        return None
