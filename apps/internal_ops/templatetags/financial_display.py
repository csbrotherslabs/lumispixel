"""Presentation-only formatting for financial operations."""
from decimal import Decimal

from django import template
from django.contrib.humanize.templatetags.humanize import intcomma

register = template.Library()


@register.filter
def allowance_display(allowance):
    if allowance.limit_type != "numeric":
        return allowance.get_limit_type_display()
    if allowance.value is None:
        return "Unavailable"
    if allowance.unit == "bytes":
        value = Decimal(allowance.value)
        for unit, factor in (("TB", 1024**4), ("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)):
            if value >= factor:
                return f"{value / factor:,.2f}".rstrip("0").rstrip(".") + f" {unit}"
        return f"{value:,.0f} B"
    return f"{intcomma(allowance.value)} {allowance.unit}".strip()


@register.filter
def money_display(value):
    if value is None:
        return "Unavailable"
    return f"{value:,.2f}"
