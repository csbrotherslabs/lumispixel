"""Prices are in list currency. No FX, settlement, tax or payment side effects."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from django.core.exceptions import ValidationError


def selling_price(method, value, cost):
    if value is None or not value.is_finite() or value < 0:
        raise ValidationError("Enter a nonnegative amount.")
    if method == "manual":
        result = value
    elif cost is None or cost < 0:
        raise ValidationError("Enter a production cost first.")
    elif method == "fixed":
        result = cost + value
    elif method == "percent":
        result = cost * (1 + value / 100)
    elif method == "margin" and value < 100:
        result = cost / (1 - value / 100)
    else:
        raise ValidationError("Target margin must be below 100%.")
    rounded = result.quantize(Decimal("0.01"), rounding=ROUND_CEILING if method == "margin" else ROUND_HALF_UP)
    if not 0 < rounded <= Decimal("99999999.99"):
        raise ValidationError("Selling price must be between 0.01 and 99,999,999.99.")
    return rounded


def estimate(price, cost):
    if cost is None:
        return None, None
    profit = price - cost
    return profit, (100 * profit / price).quantize(Decimal("0.1")) if price else None
