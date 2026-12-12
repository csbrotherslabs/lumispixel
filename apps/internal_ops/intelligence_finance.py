"""IW5 photographer financial records, never platform revenue.

Existing financial_actions writers increment/decrement invoice.amount_paid for
completed cash payments/refunds. Credits are issued as draft and consumption
changes remaining_amount/status, not invoice.amount_paid. Do not silently net
credits against cash or infer historical credit-use events.
"""
from decimal import Decimal

from django.db.models import Count, DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.clients.models import ClientInvoice, InvoicePayment, InvoiceCredit, PaymentRefund
from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from apps.dashboard.tenant_integrity import inconsistent
from .intelligence_contracts import Reading, authorize, require_elapsed_period

ZERO = Decimal("0.00")
MONEY = DecimalField(max_digits=30, decimal_places=2)
ISSUED = (ClientInvoice.Status.SENT, ClientInvoice.Status.PARTIALLY_PAID, ClientInvoice.Status.PAID)


def _money_sum(query, group):
    return Coalesce(Subquery(query.order_by().values(group).annotate(
        value=Sum("amount")).values("value")[:1], output_field=MONEY),
        Value(ZERO), output_field=MONEY)


def _in_period(query, field, period):
    return query.filter(**{field + "__gte": period.start, field + "__lt": period.end})


def _currency_readings(query, key, currency_field, value_field="amount", condition=None):
    result = []
    for row in query.order_by().values(currency_field).annotate(value=Sum(value_field, filter=condition, default=ZERO)):
        currency = row[currency_field]
        if currency not in SUPPORTED_CURRENCIES:
            return [Reading(key, None, status="unavailable")]
        result.append(Reading(key, row["value"], currency))
    # No currency was observed. Do not invent a USD total.
    return result or [Reading(key, None, status="unavailable")]


def _financial_readings(period):
    invoices = ClientInvoice.objects.order_by()
    payments = InvoicePayment.objects.order_by()
    refunds = PaymentRefund.objects.order_by()
    credits = InvoiceCredit.objects.order_by()
    # Cross-record clean() checks are not guaranteed for bulk/legacy writers.
    invalid = (
        any(inconsistent(rows).exists() for rows in (invoices, payments, refunds, credits))
        or invoices.filter(booking__isnull=False).exclude(booking__payment_currency=F("currency")).exists()
        or invoices.exclude(currency__in=SUPPORTED_CURRENCIES).exists()
        or payments.filter(status=InvoicePayment.Status.COMPLETED, invoice__status=ClientInvoice.Status.DRAFT).exists()
    )
    keys = ("issued_invoices", "completed_payments", "gross_payments", "completed_refunds",
            "refund_volume", "applied_credits", "failed_payments", "outstanding",
            "overdue", "upcoming", "undated", "overdue_value", "platform_revenue")
    if invalid:
        return tuple(Reading("finance." + key, None, status="unavailable") for key in keys)

    issued = invoices.filter(status__in=ISSUED)
    completed = payments.filter(status=InvoicePayment.Status.COMPLETED)
    returned = refunds.filter(status=PaymentRefund.Status.COMPLETED)
    period_payments = _in_period(completed, "paid_at", period)
    period_refunds = _in_period(returned, "refunded_at", period)
    failed = _in_period(payments.filter(status=InvoicePayment.Status.FAILED), "created_at", period)
    # Refunds must reconcile to their original completed payment, never exceed it.
    refund_total = _money_sum(returned.filter(payment_id=OuterRef("pk")), "payment_id")
    refund_invalid = (returned.exclude(payment__status=InvoicePayment.Status.COMPLETED).exists()
                      or completed.annotate(returned_total=refund_total).filter(
                          returned_total__gt=F("amount")).exists())
    result = [
        Reading("finance.issued_invoices", issued.count()),
        Reading("finance.completed_payments", period_payments.count()),
        Reading("finance.failed_payments", failed.count()),
        Reading("finance.platform_revenue", None, status="unavailable"),
        # applied_at is initialized on issuance; use_credit does not update it.
        # Partial consumption is still draft. No valid period application series.
        Reading("finance.applied_credits", None, status="unavailable"),
    ]
    result.extend(_currency_readings(period_payments, "finance.gross_payments", "invoice__currency"))
    if refund_invalid:
        result.extend(Reading("finance." + key, None, status="unavailable")
                      for key in ("completed_refunds", "refund_volume"))
    else:
        result.append(Reading("finance.completed_refunds", period_refunds.count()))
        result.extend(_currency_readings(period_refunds, "finance.refund_volume", "payment__invoice__currency"))

    cash = _money_sum(completed.filter(invoice_id=OuterRef("pk")), "invoice_id")
    returned_cash = _money_sum(returned.filter(payment__invoice_id=OuterRef("pk")), "payment__invoice_id")
    reconciled = issued.annotate(cash_total=cash, returned_total=returned_cash)
    # Existing writer leaves credits separate from amount_paid. The photographer
    # overview can subtract applied credit amounts; partial-credit treatment and
    # legacy balances need a unified approved contract before reporting these.
    balance_keys = ("outstanding", "overdue", "upcoming", "undated", "overdue_value")
    if (refund_invalid or reconciled.exclude(amount_paid=F("cash_total") - F("returned_total")).exists()
            or credits.filter(invoice__status__in=ISSUED).exclude(status=InvoiceCredit.Status.VOID).exists()):
        result.extend(Reading("finance." + key, None, status="unavailable") for key in balance_keys)
    else:
        today = timezone.now().date()
        balances = reconciled.annotate(balance=F("total") - F("amount_paid"))
        counts = balances.filter(total__gt=F("amount_paid")).aggregate(
            overdue=Count("pk", filter=Q(due_date__lt=today)),
            upcoming=Count("pk", filter=Q(due_date__gte=today)),
            undated=Count("pk", filter=Q(due_date__isnull=True)),
        )
        result.extend(Reading("finance." + key, value) for key, value in counts.items())
        result.extend(_currency_readings(balances, "finance.outstanding", "currency", "balance"))
        result.extend(_currency_readings(balances, "finance.overdue_value", "currency", "balance", Q(due_date__lt=today)))
    return tuple(result)


def financial_readings(user, period):
    authorize(user, "finance.issued_invoices")
    return _financial_readings(require_elapsed_period(period))
