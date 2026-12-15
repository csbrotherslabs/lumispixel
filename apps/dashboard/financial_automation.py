"""Financial communications backed by the transactional outbox."""
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone
from django.template.loader import render_to_string

from apps.clients.models import ClientInvoice, ClientSession, InvoicePayment
from apps.notifications.email_delivery import queue_transactional_email
from apps.notifications.models import EmailDelivery


def receipt_content(payment):
    invoice = payment.invoice
    date = timezone.localtime(payment.paid_at).date().isoformat()
    reference = f"PAY-{payment.pk:06d}"
    return {
        "subject": f"Payment receipt for {invoice.invoice_number}",
        "plain_body": f"Payment received: {invoice.currency} {payment.amount:.2f}. Invoice: {invoice.invoice_number}. Receipt reference: {reference}. Date: {date}. Method: {payment.get_method_display()}.",
        "html_body": render_to_string("email/payment_receipt.html", {
            "invoice": invoice, "amount": format(payment.amount, ".2f"),
            "reference": reference, "date": date, "method": payment.get_method_display(),
        }),
    }


def queue_receipt(payment):
    invoice = payment.invoice
    if payment.status != InvoicePayment.Status.COMPLETED or not invoice.client.email:
        return None
    return queue_transactional_email(
        event_key=f"payment.receipt:{payment.pk}",
        **receipt_content(payment),
        recipients=[invoice.client.email],
        lifecycle_kind="payment.receipt",
        lifecycle_context={"payment_id": payment.pk, "studio_id": payment.photographer_id},
    )


def outstanding_booking(booking):
    from apps.clients.financial_ledger import ISSUED, with_cash_evidence, invalid_credits, invalid_refunds, over_refunded
    from apps.clients.models import InvoiceCredit, PaymentRefund
    from apps.clients.payment_terms import SUPPORTED_CURRENCIES
    from apps.dashboard.tenant_integrity import inconsistent
    linked = booking.invoices.exclude(status="void")
    if booking.payment_currency not in SUPPORTED_CURRENCIES or inconsistent(linked).exists() or linked.exclude(
            photographer_id=booking.photographer_id, client_id=booking.client_id, currency=booking.payment_currency).exists():
        return None
    invoices = with_cash_evidence(linked.filter(status__in=ISSUED))
    payments = InvoicePayment.objects.filter(invoice__in=linked)
    refunds = PaymentRefund.objects.filter(payment__invoice__in=linked)
    credits = InvoiceCredit.objects.filter(invoice__in=linked)
    if (any(inconsistent(rows).exists() for rows in (payments, refunds, credits))
            or payments.filter(status="completed").exclude(invoice__status__in=ISSUED).exists()
            or payments.filter(processor_fee__gt=F("amount")).exists()
            or invalid_refunds(refunds).exists() or over_refunded(payments).exists()
            or invalid_credits(credits).exists()
            or invoices.exclude(amount_paid=F("cash_total")-F("returned_total")).exists()
            or invoices.filter(total__lt=F("amount_paid")+F("credit_total")).exists()):
        return None
    settled = invoices.aggregate(value=Sum(F("amount_paid") + F("credit_total")))["value"] or Decimal("0")
    return max(Decimal("0"), booking.booking_value - settled)


def reminder_eligible(booking, day, *, balance=None):
    return (
        booking.event_kind == ClientSession.EventKind.BOOKING
        and booking.status in [ClientSession.Status.CONFIRMED, ClientSession.Status.COMPLETED]
        and booking.pricing_confirmed and booking.booking_value > 0
        and booking.client.photographer_id == booking.photographer_id
        and booking.photographer.user.can_login
        and timezone.localdate(booking.starts_at) in [day - timedelta(days=1), day + timedelta(days=1)]
        and (resolved := outstanding_booking(booking) if balance is None else balance) is not None
        and resolved > 0
    )


@transaction.atomic
def queue_booking_reminder(booking_id, day):
    # Serialize against the same workspace financial writers before booking lock.
    owner_id = ClientSession.objects.filter(pk=booking_id).values_list("photographer_id", flat=True).first()
    if owner_id is None:
        return False
    from apps.accounts.models import PhotographerProfile
    PhotographerProfile.objects.select_for_update().get(pk=owner_id)
    booking = ClientSession.objects.select_for_update(of=("self",)).select_related(
        "photographer__user", "client").get(pk=booking_id)
    balance = outstanding_booking(booking)
    if balance is None or not reminder_eligible(booking, day, balance=balance):
        return False
    key = f"booking.balance:{booking.pk}:{day.isoformat()}"
    if EmailDelivery.objects.filter(event_key=key).exists():
        return False
    return bool(queue_transactional_email(
        event_key=key, subject="Booking payment reminder",
        plain_body=f"Booking #{booking.pk} ({timezone.localdate(booking.starts_at)}): outstanding agreed balance {booking.payment_currency} {balance:.2f}. Please review your booking payments.",
        html_body=render_to_string("email/booking_balance.html", {
            "booking": booking, "date": timezone.localdate(booking.starts_at),
            "balance": format(balance, ".2f"),
        }),
        recipients=[booking.photographer.user.email], lifecycle_kind="booking.balance",
        lifecycle_context={"booking_id": booking.pk, "studio_id": booking.photographer_id,
                           "day": day.isoformat(), "starts_at": booking.starts_at.isoformat(),
                           "balance": str(balance), "currency": booking.payment_currency},
    ))


def scan_booking_reminders():
    day = timezone.localdate()
    ids = ClientSession.objects.filter(
        starts_at__date__in=[day - timedelta(days=1), day + timedelta(days=1)],
        pricing_confirmed=True, booking_value__gt=0, event_kind="booking",
        status__in=["confirmed", "completed"],
    ).values_list("pk", flat=True)
    return sum(queue_booking_reminder(pk, day) for pk in ids.iterator())


def financial_metrics():
    from django.db.models import Count, Q
    from apps.internal_ops.financial_operations import financial_scope, grouped_balances
    _, payments, _, _, _, completed, _, balances, checks = financial_scope()
    valid = not any(rows.exists() for _, rows in checks)
    grouped = grouped_balances(balances, timezone.localdate()) if valid else []
    emails = EmailDelivery.objects.filter(lifecycle_kind__in=["invoice.email", "payment.receipt", "booking.balance"])
    return {
        "upcoming_payments": sum(row["upcoming_count"] for row in grouped) if valid else None,
        "invoices_issued": sum(row["issued"] for row in grouped) if valid else None,
        "late_payments": sum(row["overdue_count"] for row in grouped) if valid else None,
        **emails.aggregate(
            invoices_sent=Count("pk", filter=Q(lifecycle_kind="invoice.email", lifecycle_context__purpose="issue", status="sent")),
            receipts_sent=Count("pk", filter=Q(lifecycle_kind="payment.receipt", status="sent")),
            failed_financial_emails=Count("pk", filter=Q(status__in=["dead", "failed", "uncertain"]))),
        "payments_processed": completed.count() if valid else None,
    }
