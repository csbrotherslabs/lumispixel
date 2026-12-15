"""Shared cash and non-cash balance expressions. Legacy states do not prove timing."""
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db.models import Case, DecimalField, Exists, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce, Greatest
from .models import ClientInvoice, CreditApplication, InvoiceCredit, InvoicePayment, PaymentRefund
from .payment_terms import SUPPORTED_CURRENCIES

ZERO = Decimal("0.00")
MONEY = DecimalField(max_digits=30, decimal_places=2)
ISSUED = ("sent", "partially_paid", "paid")


def credit_applied(credit):
    if credit.status == InvoiceCredit.Status.VOID:
        return ZERO
    if credit.original_amount > ZERO:
        return max(ZERO, credit.original_amount - credit.remaining_amount)
    return credit.amount if credit.status == InvoiceCredit.Status.APPLIED else ZERO


def credit_expression():
    return Case(
        When(status=InvoiceCredit.Status.VOID, then=Value(ZERO)),
        When(original_amount__gt=0, then=F("original_amount") - F("remaining_amount")),
        When(status=InvoiceCredit.Status.APPLIED, then=F("amount")),
        default=Value(ZERO), output_field=MONEY)


def money_sum(queryset, group, value="amount"):
    return Coalesce(Subquery(queryset.order_by().values(group).annotate(
        amount_sum=Sum(value)).values("amount_sum")[:1], output_field=MONEY),
        Value(ZERO), output_field=MONEY)


def with_balances(invoices):
    credits = InvoiceCredit.objects.filter(invoice_id=OuterRef("pk"),
        photographer_id=OuterRef("photographer_id")).annotate(consumed=credit_expression())
    return invoices.annotate(credit_total=money_sum(credits, "invoice_id", "consumed")).annotate(
        balance_due=Greatest(Value(ZERO), F("total") - F("amount_paid") - F("credit_total"), output_field=MONEY))


def with_cash_evidence(invoices):
    payments = InvoicePayment.objects.filter(invoice_id=OuterRef("pk"),
        photographer_id=OuterRef("photographer_id"), status=InvoicePayment.Status.COMPLETED)
    refunds = PaymentRefund.objects.filter(payment__invoice_id=OuterRef("pk"),
        payment__photographer_id=OuterRef("photographer_id"), photographer_id=OuterRef("photographer_id"),
        status=PaymentRefund.Status.COMPLETED)
    return with_balances(invoices).annotate(cash_total=money_sum(payments, "invoice_id"),
        returned_total=money_sum(refunds, "payment__invoice_id"))


def invalid_credits(credits):
    applications = CreditApplication.objects.filter(credit_id=OuterRef("pk"))
    return credits.annotate(consumed=credit_expression(), observed=money_sum(applications, "credit_id"),
        wrong_currency=Exists(applications.exclude(currency=F("credit__invoice__currency")))).filter(
        ~Q(consumed=F("observed"))
        | (Q(original_amount__gt=0) & ~Q(original_amount=F("amount")))
        | Q(status=InvoiceCredit.Status.DRAFT, original_amount=0)
        | Q(status=InvoiceCredit.Status.APPLIED, remaining_amount__gt=0)
        | Q(status=InvoiceCredit.Status.DRAFT, original_amount__gt=0, remaining_amount=0)
        | Q(wrong_currency=True) | ~Q(status__in=InvoiceCredit.Status.values))


def invalid_refunds(refunds):
    return refunds.filter(status=PaymentRefund.Status.COMPLETED).exclude(payment__status=InvoicePayment.Status.COMPLETED)


def over_refunded(payments):
    return payments.annotate(returned=money_sum(PaymentRefund.objects.filter(
        payment_id=OuterRef("pk"), status=PaymentRefund.Status.COMPLETED), "payment_id")).filter(returned__gt=F("amount"))


def require_reconciled_invoice(invoice):
    from apps.dashboard.tenant_integrity import inconsistent
    if inconsistent(ClientInvoice.objects.filter(pk=invoice.pk)).exists():
        raise ValidationError("Reconcile invoice ownership before recording activity.")
    if invoice.currency not in SUPPORTED_CURRENCIES or (
            invoice.booking_id and invoice.booking.payment_currency != invoice.currency):
        raise ValidationError("Reconcile the invoice currency before recording activity.")
    payments = InvoicePayment.objects.filter(invoice_id=invoice.pk)
    refunds = PaymentRefund.objects.filter(payment__invoice_id=invoice.pk)
    credits = InvoiceCredit.objects.filter(invoice_id=invoice.pk)
    if (any(inconsistent(q).exists() for q in (payments, refunds, credits))
            or invalid_refunds(refunds).exists() or over_refunded(payments).exists()
            or payments.filter(processor_fee__gt=F("amount")).exists()
            or invalid_credits(credits).exists()):
        raise ValidationError("Reconcile the invoice ledger before recording activity.")
    row = with_cash_evidence(ClientInvoice.objects.filter(pk=invoice.pk)).get()
    if row.amount_paid != row.cash_total - row.returned_total or row.amount_paid + row.credit_total > row.total:
        raise ValidationError("Reconcile the invoice ledger before recording activity.")
    return row.balance_due
