"""Database-backed selectors for the Financial Overview.

Money concepts intentionally remain separate: invoice value is billed value, payments
are cash receipts, refunds are cash outflows, credits are non-cash adjustments, and
booking value is the value agreed for confirmed sessions.
"""
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import DecimalField, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from apps.clients.models import ClientInvoice, ClientSession, CreditApplication, InvoiceCredit, InvoicePayment, PaymentRefund
from apps.clients.financial_ledger import with_balances
from apps.clients.payment_terms import SUPPORTED_CURRENCIES

ZERO = Decimal("0.00")
MONEY_FIELD = DecimalField(max_digits=14, decimal_places=2)


def format_currency(value, currency="USD"):
    if value is None:
        return "—"
    amount = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    prefix = {"USD": "$", "CAD": "CA$", "AUD": "A$", "GBP": "£", "EUR": "€"}.get(currency, f"{currency} ")
    return f"{'-' if amount < ZERO else ''}{prefix}{abs(amount):,.2f}"


@dataclass(frozen=True)
class DateWindow:
    start: date | None
    end: date
    previous_start: date | None
    previous_end: date | None
    label: str


def _shift_month(day, months):
    index = day.year * 12 + day.month - 1 + months
    year, month_zero = divmod(index, 12)
    month = month_zero + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def date_window(range_key, today=None):
    today = today or timezone.localdate()
    if range_key == "last_month":
        end = today.replace(day=1) - timedelta(days=1)
        start, previous_end = end.replace(day=1), end.replace(day=1) - timedelta(days=1)
        return DateWindow(start, end, previous_end.replace(day=1), previous_end, "vs previous month")
    if range_key == "this_quarter":
        start = date(today.year, ((today.month - 1) // 3) * 3 + 1, 1)
        elapsed = (today - start).days
        previous_start = _shift_month(start, -3)
        return DateWindow(start, today, previous_start, previous_start + timedelta(days=elapsed), "vs previous quarter")
    if range_key == "this_year":
        start = date(today.year, 1, 1)
        prior_day = min(today.day, monthrange(today.year - 1, today.month)[1])
        return DateWindow(start, today, date(today.year - 1, 1, 1), date(today.year - 1, today.month, prior_day), "vs previous year")
    if range_key == "all_time":
        return DateWindow(None, today, None, None, "all-time total")
    start = today.replace(day=1)
    previous_end = start - timedelta(days=1)
    # Compare equal elapsed days, rather than a partial month to a complete month.
    previous_start = previous_end.replace(day=1)
    previous_end = min(previous_start + timedelta(days=(today - start).days), previous_end)
    return DateWindow(start, today, previous_start, previous_end, "vs previous month")


def _dated(queryset, field, start, end):
    filters = {f"{field}__date__lte": end}
    if start:
        filters[f"{field}__date__gte"] = start
    return queryset.filter(**filters)


def scoped_financial_records(profile, start, end, today=None, currency="USD"):
    """Selected-currency recorded flows; current outstanding across all issue dates."""
    # Filter the stored code exactly, including legacy workspace defaults.
    # Writers and internal reconciled reports validate supported currencies.
    today = today or timezone.localdate()
    invoices = ClientInvoice.objects.for_photographer(profile).filter(currency=currency,
        status__in=("sent", "partially_paid", "paid"))
    period_invoices = _dated(invoices, "created_at", start, end)
    invoice_rows = with_balances(invoices)
    def total(rows, field):
        return rows.aggregate(value=Coalesce(Sum(field), Value(ZERO), output_field=MONEY_FIELD))["value"]
    invoice_values = {"invoice_value": total(period_invoices, "total"),
        "outstanding": total(invoice_rows, "balance_due")}
    overdue = total(invoice_rows.filter(due_date__lt=today), "balance_due")
    payments = _dated(InvoicePayment.objects.for_photographer(profile).filter(
        invoice__in=invoices, status=InvoicePayment.Status.COMPLETED), "paid_at", start, end)
    refunds = _dated(PaymentRefund.objects.for_photographer(profile).filter(
        payment__invoice__in=invoices, payment__status=InvoicePayment.Status.COMPLETED,
        status=PaymentRefund.Status.COMPLETED), "refunded_at", start, end)
    credits = _dated(CreditApplication.objects.filter(credit__in=InvoiceCredit.objects.for_photographer(profile).filter(
        invoice__in=invoices).exclude(status=InvoiceCredit.Status.VOID), currency=currency), "applied_at", start, end)
    bookings = ClientSession.objects.for_photographer(profile).filter(payment_currency=currency,
        status__in=(ClientSession.Status.CONFIRMED, ClientSession.Status.COMPLETED), starts_at__date__lte=end)
    if start:
        bookings = bookings.filter(starts_at__date__gte=start)
    collected, refund_total = total(payments, "amount"), total(refunds, "amount")
    return {**invoice_values, "collected": collected, "refunds": refund_total,
            "credits": total(credits, "amount"), "net_revenue": collected - refund_total,
            "overdue": overdue, "booking_value": total(bookings, "booking_value"),
            "has_activity": invoices.exists() or payments.exists() or refunds.exists() or credits.exists() or bookings.exists()}


def _comparison(current, previous):
    if previous is None or previous == ZERO:
        return None, "neutral"
    percentage = ((current - previous) / abs(previous) * Decimal("100")).quantize(Decimal("0.1"))
    return percentage, "positive" if percentage > 0 else "negative" if percentage < 0 else "neutral"


def financial_summary(profile, range_key, currency="USD", today=None):
    window = date_window(range_key, today)
    current = scoped_financial_records(profile, window.start, window.end, today, currency)
    previous = scoped_financial_records(profile, window.previous_start, window.previous_end, today, currency) if window.previous_end else None
    definitions = [
        ("Total Revenue", "net_revenue", "bi-graph-up-arrow", "Recorded completed payments less recorded completed refunds; not accounting profit."),
        ("Payments Received", "collected", "bi-cash-coin", "Completed payments received in the selected period."),
        ("Total Refunded", "refunds", "bi-arrow-counterclockwise", "Completed refunds issued in the selected period."),
    ]
    cards = []
    for title, key, icon, tooltip in definitions:
        value = current[key]
        percentage, trend = _comparison(value, previous[key] if previous else None)
        direction = "increase" if trend == "positive" else "decrease" if trend == "negative" else "neutral"
        if key == "refunds":
            change_variant = "danger" if trend == "positive" else "success" if trend == "negative" else "neutral"
        else:
            change_variant = "success" if trend == "positive" else "danger" if trend == "negative" else "neutral"
        cards.append({"title": title, "value": value, "formatted_value": format_currency(value, currency), "percentage": percentage,
                      "trend": trend, "period_label": window.label if percentage is not None else "", "tooltip": tooltip,
                      "icon": icon, "supporting_text": tooltip,
                      "change": f"{abs(percentage)}%" if percentage is not None else "",
                      "display_trend": direction, "change_variant": change_variant})
    return {"cards": cards, "has_activity": current["has_activity"], "window": window, "values": current}
