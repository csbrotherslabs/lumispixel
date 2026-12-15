"""Server-side aggregation for the Financial Overview analytics panels."""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from apps.clients.models import ClientInvoice, CreditApplication, InvoiceCredit, InvoicePayment, PaymentRefund
from apps.clients.financial_ledger import with_balances
from apps.dashboard.financial import ZERO, date_window, format_currency

MONEY_FIELD = DecimalField(max_digits=14, decimal_places=2)


def _invoice_scope(profile, start, end, currency="USD"):
    invoices = ClientInvoice.objects.for_photographer(profile).filter(currency=currency).exclude(status=ClientInvoice.Status.VOID)
    if start:
        invoices = invoices.filter(created_at__date__gte=start)
    return invoices.filter(created_at__date__lte=end)


def _grouping(start, end):
    days = (end - start).days + 1
    if days <= 45:
        return "daily", TruncDate("created_at")
    if days <= 180:
        return "weekly", TruncWeek("created_at")
    return "monthly", TruncMonth("created_at")


def _advance(day, grouping):
    if grouping == "daily":
        return day + timedelta(days=1)
    if grouping == "weekly":
        return day + timedelta(days=7)
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def _bucket_start(day, grouping):
    if grouping == "weekly":
        return day - timedelta(days=day.weekday())
    if grouping == "monthly":
        return day.replace(day=1)
    return day


def _series(profile, start, end, grouping, truncator, currency="USD"):
    truncator = type(truncator)("paid_at")
    rows = (InvoicePayment.objects.for_photographer(profile).filter(
        invoice__currency=currency, invoice__status__in=("sent", "partially_paid", "paid"),
        status=InvoicePayment.Status.COMPLETED, paid_at__date__gte=start, paid_at__date__lte=end
    ).annotate(bucket=truncator).values("bucket").annotate(
        total=Coalesce(Sum("amount"), Value(ZERO), output_field=MONEY_FIELD)).order_by("bucket"))
    values = {(row["bucket"].date() if hasattr(row["bucket"], "date") else row["bucket"]): row["total"] for row in rows}
    refund_truncator = type(truncator)("refunded_at")
    refund_rows = (PaymentRefund.objects.for_photographer(profile).filter(
        payment__invoice__currency=currency, payment__invoice__status__in=("sent", "partially_paid", "paid"), payment__status=InvoicePayment.Status.COMPLETED,
        status=PaymentRefund.Status.COMPLETED, refunded_at__date__gte=start, refunded_at__date__lte=end
    ).annotate(bucket=refund_truncator).values("bucket").annotate(
        total=Coalesce(Sum("amount"), Value(ZERO), output_field=MONEY_FIELD)))
    for row in refund_rows:
        bucket = row["bucket"].date() if hasattr(row["bucket"], "date") else row["bucket"]
        values[bucket] = values.get(bucket, ZERO) - row["total"]
    cursor, result = _bucket_start(start, grouping), []
    final = _bucket_start(end, grouping)
    while cursor <= final:
        result.append(values.get(cursor, ZERO))
        cursor = _advance(cursor, grouping)
    return result


def _labels(start, count, grouping):
    labels, cursor = [], _bucket_start(start, grouping)
    for _ in range(count):
        # ``%-d`` is a POSIX extension and raises ValueError on Windows. Build
        # the unpadded day with ``date.day`` so dashboard rendering is portable.
        labels.append(cursor.strftime("%b %Y") if grouping == "monthly" else f"{cursor:%b} {cursor.day}")
        cursor = _advance(cursor, grouping)
    return labels


def _chart_points(values, maximum):
    """Return SVG-ready coordinates; templates never perform analytics math."""
    if not values:
        return ""
    step = 100 / max(len(values) - 1, 1)
    return " ".join(f"{index * step:.2f},{92 - (float(value) / float(maximum) * 78):.2f}"
                    for index, value in enumerate(values))


def _status_rows(profile, start, end, currency, today):
    invoices = with_balances(_invoice_scope(profile, start, end, currency).filter(
        status__in=("sent", "partially_paid", "paid")))
    open_rows = invoices.filter(balance_due__gt=0)
    not_overdue = Q(due_date__gte=today) | Q(due_date=None)
    groups = [
        ("paid", "Settled", invoices.filter(balance_due=0), F("total")),
        ("partial", "Partially settled", open_rows.filter(not_overdue, status=ClientInvoice.Status.PARTIALLY_PAID), F("balance_due")),
        ("awaiting", "Awaiting payment", open_rows.filter(not_overdue).exclude(status=ClientInvoice.Status.PARTIALLY_PAID), F("balance_due")),
        ("overdue", "Overdue", open_rows.filter(due_date__lt=today), F("balance_due")),
    ]
    raw = []
    for key, label, queryset, amount in groups:
        total = queryset.aggregate(value=Coalesce(Sum(amount), Value(ZERO), output_field=MONEY_FIELD))["value"]
        raw.append((key, label, queryset.count(), total))
    count_total = sum(item[2] for item in raw)
    return [{"key": key, "label": label, "count": count, "total": total,
             "formatted_total": format_currency(total, currency),
             "percentage": int((Decimal(count) / count_total * 100).quantize(Decimal("1"))) if count_total else 0}
            for key, label, count, total in raw]


def _adjustments(profile, start, end, currency):
    refunds = PaymentRefund.objects.for_photographer(profile).filter(
        payment__invoice__currency=currency, payment__invoice__status__in=("sent", "partially_paid", "paid"),
        payment__status=InvoicePayment.Status.COMPLETED, status=PaymentRefund.Status.COMPLETED,
        refunded_at__date__gte=start, refunded_at__date__lte=end)
    credits = CreditApplication.objects.filter(credit__in=InvoiceCredit.objects.for_photographer(profile).filter(
        invoice__currency=currency, invoice__status__in=("sent", "partially_paid", "paid")).exclude(status=InvoiceCredit.Status.VOID),
        currency=currency, applied_at__date__gte=start, applied_at__date__lte=end)
    return [{"view": view, "label": label, "count": rows.count(), "formatted_total": format_currency(
        rows.aggregate(value=Coalesce(Sum("amount"), Value(ZERO), output_field=MONEY_FIELD))["value"], currency)}
        for view, label, rows in (("refunds", "Recorded refunds (cash)", refunds), ("credits", "Recorded credit applications (non-cash)", credits))]


def financial_analytics(profile, range_key, currency="USD", today=None):
    """Build display-ready revenue comparison and payment-status analytics."""
    today = today or timezone.localdate()
    window = date_window(range_key, today)
    start = window.start or (_invoice_scope(profile, None, window.end, currency).order_by("created_at")
                             .values_list("created_at__date", flat=True).first()) or today
    grouping, truncator = _grouping(start, window.end)
    current = _series(profile, start, window.end, grouping, truncator, currency)
    previous = []
    if window.previous_start and window.previous_end:
        previous = _series(profile, window.previous_start, window.previous_end, grouping, truncator, currency)
    maximum = max(current + previous + [Decimal("1")])
    current_total, previous_total = sum(current, ZERO), sum(previous, ZERO)
    labels = _labels(start, len(current), grouping)
    summary = (f"Revenue for the selected period totals {format_currency(current_total, currency)}. "
               + (f"The previous equivalent period totals {format_currency(previous_total, currency)}. " if previous else "No previous period comparison is available. ")
               + f"Values are grouped {grouping}.")
    return {"grouping": grouping, "labels": labels, "first_label": labels[0], "last_label": labels[-1],
            "current_points": _chart_points(current, maximum), "previous_points": _chart_points(previous, maximum),
            "current_total": format_currency(current_total, currency), "previous_total": format_currency(previous_total, currency),
            "has_revenue": any(current) or any(previous), "summary": summary,
            "statuses": _status_rows(profile, start, window.end, currency, today),
            "adjustments": _adjustments(profile, start, window.end, currency)}
