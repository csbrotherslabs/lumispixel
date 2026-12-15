"""Atomic, owner-scoped mutations for manual financial activity."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.clients.models import Client, ClientInvoice, CreditApplication, InvoiceActivity, InvoiceCredit, InvoicePayment, PaymentRefund
from apps.clients.financial_ledger import require_reconciled_invoice

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value, field="amount"):
    try:
        result = Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({field: "Enter a valid monetary amount."})
    if not result.is_finite() or result <= ZERO or result >= Decimal("10000000000"):
        raise ValidationError({field: "Amount must be greater than zero."})
    return result


def _fee(value):
    try:
        fee = Decimal(str(value or "0")).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({"processor_fee": "Enter a valid processor fee."})
    if not fee.is_finite() or fee < ZERO or fee >= Decimal("10000000000"):
        raise ValidationError({"processor_fee": "Enter a valid nonnegative processor fee."})
    return fee


def _invoice_status(invoice):
    remaining = invoice.balance
    if remaining == ZERO:
        return ClientInvoice.Status.PAID
    return ClientInvoice.Status.SENT if remaining == invoice.total else ClientInvoice.Status.PARTIALLY_PAID


def _duplicate(model, profile, key):
    if len(key) > 64:
        raise ValidationError("Invalid submission key.")
    return model.objects.for_photographer(profile).filter(submission_key=key).first() if key else None


@transaction.atomic
def record_payment(profile, data, *, send_receipt=True):
    """Record a complete payment and update its invoice under row locks."""
    key = str(data.get("submission_key", "")).strip()
    # Serialize submission identities across all invoices in this studio.
    type(profile).objects.select_for_update().get(pk=profile.pk)
    duplicate = _duplicate(InvoicePayment, profile, key)
    if duplicate:
        if (str(duplicate.invoice_id) != str(data.get("invoice")) or duplicate.amount != money(data.get("amount"))
                or str(duplicate.invoice.client_id) != str(data.get("client")) or duplicate.method != data.get("method")
                or duplicate.processor_fee != _fee(data.get("processor_fee"))):
            raise ValidationError("Submission key already belongs to a different transaction.")
        if duplicate.status != InvoicePayment.Status.COMPLETED:
            raise ValidationError("Confirm this payment through its review page.")
        return duplicate, True
    client = Client.objects.for_photographer(profile).filter(pk=data.get("client")).first()
    if not client:
        raise ValidationError({"client": "Select a client in this workspace."})
    invoice = ClientInvoice.objects.select_for_update().for_photographer(profile).filter(pk=data.get("invoice"), client=client).first()
    if not invoice:
        raise ValidationError({"invoice": "Select an invoice belonging to this client."})
    if invoice.status in {ClientInvoice.Status.DRAFT, ClientInvoice.Status.VOID}:
        raise ValidationError({"invoice": "Payments cannot be recorded against this invoice."})
    amount, fee = money(data.get("amount")), _fee(data.get("processor_fee"))
    if amount > require_reconciled_invoice(invoice):
        raise ValidationError({"amount": "Payment cannot exceed the invoice balance."})
    if fee > amount:
        raise ValidationError({"processor_fee": "Processor fee cannot exceed the payment."})
    method = data.get("method")
    if method not in dict(InvoicePayment.Method.choices):
        raise ValidationError({"method": "Select a supported payment method."})
    paid_at = data.get("paid_at") or timezone.now()
    payment = InvoicePayment.objects.create(
        photographer=profile, invoice=invoice, amount=amount, method=method, paid_at=paid_at,
        external_reference=str(data.get("external_reference", "")).strip(), processor_fee=fee,
        internal_note=str(data.get("internal_note", "")).strip(), submission_key=key,
    )
    invoice.amount_paid += amount
    invoice.status = _invoice_status(invoice)
    invoice.save(update_fields=["amount_paid", "status"])
    InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="payment_received",
                                   description=f"Payment PAY-{payment.pk:06d} of {amount} recorded.")
    from .financial_automation import queue_receipt
    if send_receipt:
        queue_receipt(payment)
    return payment, False


@transaction.atomic
def issue_refund(profile, data):
    """Refund no more than the locked payment's unrefunded completed value."""
    key = str(data.get("submission_key", "")).strip()
    # Serialize submission identities across all invoices in this studio.
    type(profile).objects.select_for_update().get(pk=profile.pk)
    duplicate = _duplicate(PaymentRefund, profile, key)
    if duplicate:
        if str(duplicate.payment_id) != str(data.get("payment")) or duplicate.amount != money(data.get("amount")):
            raise ValidationError("Submission key already belongs to a different refund.")
        if duplicate.status != PaymentRefund.Status.COMPLETED:
            raise ValidationError("The existing refund is not completed; reconcile its status first.")
        return duplicate, True
    payment = (InvoicePayment.objects.select_for_update().for_photographer(profile)
               .select_related("invoice").filter(pk=data.get("payment"), status=InvoicePayment.Status.COMPLETED).first())
    if not payment:
        raise ValidationError({"payment": "Select an eligible completed payment."})
    reason = str(data.get("reason", "")).strip()
    if not reason:
        raise ValidationError({"reason": "A refund reason is required."})
    amount = money(data.get("amount"))
    refunded = payment.refunds.filter(status=PaymentRefund.Status.COMPLETED).aggregate(total=Sum("amount"))["total"] or ZERO
    if amount > payment.amount - refunded:
        raise ValidationError({"amount": "Refund cannot exceed the remaining refundable amount."})
    invoice = ClientInvoice.objects.select_for_update().for_photographer(profile).get(pk=payment.invoice_id)
    if invoice.status not in ("sent", "partially_paid", "paid"):
        raise ValidationError("Refunds require an issued invoice.")
    require_reconciled_invoice(invoice)
    refund = PaymentRefund.objects.create(photographer=profile, payment=payment, amount=amount, reason=reason,
        internal_note=str(data.get("internal_note", "")).strip(), submission_key=key)
    if amount > invoice.amount_paid:
        raise ValidationError("Refund exceeds recorded invoice payments; reconcile the ledger first.")
    invoice.amount_paid -= amount
    invoice.status = _invoice_status(invoice)
    invoice.save(update_fields=["amount_paid", "status"])
    # Keep the original cash receipt completed: reporting subtracts this refund
    # once, rather than dropping the receipt and then subtracting it again.
    InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="refund_completed",
                                   description=f"Refund REF-{refund.pk:06d} of {amount} completed: {reason}")
    return refund, False


@transaction.atomic
def add_credit(profile, data):
    """Issue client credit, retaining original and spendable values."""
    key = str(data.get("submission_key", "")).strip()
    # Serialize submission identities across all invoices in this studio.
    type(profile).objects.select_for_update().get(pk=profile.pk)
    duplicate = _duplicate(InvoiceCredit, profile, key)
    if duplicate:
        if (str(duplicate.invoice_id) != str(data.get("invoice"))
                or str(duplicate.invoice.client_id) != str(data.get("client"))
                or duplicate.original_amount != money(data.get("amount"))):
            raise ValidationError("Submission key already belongs to a different credit.")
        return duplicate, True
    client = Client.objects.for_photographer(profile).filter(pk=data.get("client")).first()
    if not client:
        raise ValidationError({"client": "Select a client in this workspace."})
    invoice = ClientInvoice.objects.select_for_update().for_photographer(profile).filter(pk=data.get("invoice"), client=client).first()
    if not invoice:
        raise ValidationError({"invoice": "Select an invoice belonging to this client."})
    reason = str(data.get("reason", "")).strip()
    if not reason:
        raise ValidationError({"reason": "A credit reason is required."})
    if invoice.status not in ("sent", "partially_paid"):
        raise ValidationError("Credits require an open issued invoice.")
    require_reconciled_invoice(invoice)
    amount = money(data.get("amount"))
    credit = InvoiceCredit.objects.create(photographer=profile, invoice=invoice, amount=amount,
        original_amount=amount, remaining_amount=amount, status=InvoiceCredit.Status.DRAFT, reason=reason,
        expires_at=data.get("expires_at") or None, internal_note=str(data.get("internal_note", "")).strip(), submission_key=key)
    InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="credit_issued",
                                   description=f"Credit CRD-{credit.pk:06d} of {amount} issued: {reason}")
    return credit, False


@transaction.atomic
def use_credit(profile, credit_id, amount, *, submission_key=""):
    """Apply non-cash credit to its own invoice and append dated evidence atomically."""
    key = str(submission_key or "").strip()
    if len(key) > 64:
        raise ValidationError("Invalid submission key.")
    value = money(amount)
    type(profile).objects.select_for_update().get(pk=profile.pk)
    credit = InvoiceCredit.objects.select_for_update().for_photographer(profile).filter(pk=credit_id).first()
    if not credit:
        raise ValidationError({"credit": "Credit was not found."})
    invoice = ClientInvoice.objects.select_for_update().for_photographer(profile).get(pk=credit.invoice_id)
    if key:
        existing = credit.applications.filter(submission_key=key).first()
        if existing:
            if existing.amount != value or existing.currency != invoice.currency:
                raise ValidationError("Submission key already belongs to a different application.")
            return credit
    if (credit.status != InvoiceCredit.Status.DRAFT or
            (credit.expires_at and credit.expires_at < timezone.localdate()) or
            invoice.status not in ("sent", "partially_paid")):
        raise ValidationError("Credit is not eligible for application.")
    if value > credit.remaining_amount or value > require_reconciled_invoice(invoice):
        raise ValidationError({"amount": "Credit use cannot exceed the remaining credit or invoice balance."})
    credit.remaining_amount -= value
    credit.status = InvoiceCredit.Status.APPLIED if credit.remaining_amount == ZERO else InvoiceCredit.Status.DRAFT
    credit.save(update_fields=["remaining_amount", "status"])
    CreditApplication.objects.create(credit=credit, amount=value, currency=invoice.currency, submission_key=key)
    invoice.status = _invoice_status(invoice)
    invoice.save(update_fields=["status"])
    InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="credit_applied",
        description=f"Credit CRD-{credit.pk:06d}: {invoice.currency} {value} applied.")
    return credit


@transaction.atomic
def save_payment_draft(profile, invoice_id, data):
    from uuid import uuid4
    from django.utils.dateparse import parse_date
    from datetime import datetime, time
    type(profile).objects.select_for_update().get(pk=profile.pk)
    invoice = ClientInvoice.objects.select_for_update().for_photographer(profile).filter(pk=invoice_id).first()
    amount = money(data.get("amount"))
    if not invoice or invoice.status not in ("sent", "partially_paid") or amount > require_reconciled_invoice(invoice):
        raise ValidationError("Payment exceeds the available invoice balance.")
    method = data.get("method", InvoicePayment.Method.OTHER)
    if method not in dict(InvoicePayment.Method.choices):
        raise ValidationError("Select a supported payment method.")
    try:
        day = parse_date(data.get("payment_date") or data.get("paid_at") or timezone.localdate().isoformat())
        if not day or day > timezone.localdate():
            raise ValueError()
    except (ValueError, TypeError):
        raise ValidationError("Enter a valid payment date no later than today.")
    reference = str(data.get("external_reference", "")).strip()
    if len(reference) > 120:
        raise ValidationError("Payment reference must be at most 120 characters.")
    key = str(data.get("submission_key") or uuid4().hex)
    if len(key) > 64:
        raise ValidationError("Invalid submission key.")
    draft = _duplicate(InvoicePayment, profile, key)
    if draft and (draft.invoice_id != invoice.pk or draft.status != InvoicePayment.Status.PENDING):
        raise ValidationError("This payment is no longer editable.")
    try:
        fee = Decimal(str(data.get("processor_fee") or "0")).quantize(CENT)
        if not fee.is_finite() or fee < ZERO or fee > amount:
            raise ValueError()
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError("Enter a valid nonnegative processor fee no greater than the payment.")
    values = dict(amount=amount, method=method, external_reference=reference,
                  processor_fee=fee, internal_note=str(data.get("internal_note", "")),
                  paid_at=timezone.make_aware(datetime.combine(day, time.min)))
    if draft:
        for field, value in values.items():
            setattr(draft, field, value)
        draft.save(update_fields=list(values))
    else:
        draft = InvoicePayment.objects.create(photographer=profile, invoice=invoice,
            submission_key=key, status=InvoicePayment.Status.PENDING, **values)
    return draft


@transaction.atomic
def confirm_payment_draft(profile, invoice_id, draft_id, snapshot, *, send_receipt):
    type(profile).objects.select_for_update().get(pk=profile.pk)
    invoice = ClientInvoice.objects.select_for_update().for_photographer(profile).filter(pk=invoice_id).first()
    if not invoice:
        raise ValidationError("Invoice not found in this workspace.")
    draft = InvoicePayment.objects.select_for_update().for_photographer(profile).filter(pk=draft_id, invoice=invoice).first()
    if not draft or payment_draft_snapshot(draft) != snapshot:
        raise ValidationError("Payment changed. Review it again.")
    if draft.status == InvoicePayment.Status.COMPLETED:
        return draft, True
    if draft.status != InvoicePayment.Status.PENDING or invoice.status not in ("sent", "partially_paid") or draft.amount > require_reconciled_invoice(invoice):
        raise ValidationError("Payment is no longer eligible for confirmation.")
    draft.status = InvoicePayment.Status.COMPLETED
    draft.save(update_fields=["status"])
    invoice.amount_paid += draft.amount
    invoice.status = _invoice_status(invoice)
    invoice.save(update_fields=["amount_paid", "status"])
    InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="payment_received",
        description=f"Payment PAY-{draft.pk:06d} of {draft.amount} recorded.")
    if send_receipt:
        from .financial_automation import queue_receipt
        if not queue_receipt(draft):
            raise ValidationError("Receipt could not be queued. Confirm without sending or check the client email.")
    return draft, False


def payment_draft_snapshot(draft):
    return {"id": draft.pk, "amount": str(draft.amount), "method": draft.method,
            "external_reference": draft.external_reference, "paid_at": draft.paid_at.isoformat(),
            "processor_fee": str(draft.processor_fee), "internal_note": draft.internal_note}


@transaction.atomic
def reverse_payment(profile, invoice_id, payment_id, reason, actor):
    """Correct a mistaken manual ledger entry; never move external funds."""
    reason = str(reason or "").strip()
    if not reason or len(reason) > 140:
        raise ValidationError("Enter a reversal reason of 1–140 characters.")
    type(profile).objects.select_for_update().get(pk=profile.pk)
    invoice = ClientInvoice.objects.select_for_update().for_photographer(profile).filter(pk=invoice_id).first()
    payment = InvoicePayment.objects.select_for_update().for_photographer(profile).filter(pk=payment_id, invoice=invoice).first()
    if not invoice or not payment or payment.status != InvoicePayment.Status.COMPLETED:
        raise ValidationError("Select a completed payment on this invoice.")
    if payment.refunds.exists():
        raise ValidationError("Payments with refund records require ledger reconciliation.")
    if payment.method not in {InvoicePayment.Method.CASH, InvoicePayment.Method.CHECK, InvoicePayment.Method.BANK_TRANSFER, InvoicePayment.Method.OTHER}:
        raise ValidationError("Externally processed payments require reconciliation before reversal.")
    if invoice.amount_paid < payment.amount or invoice.status == ClientInvoice.Status.VOID:
        raise ValidationError("Reconcile the invoice ledger before reversal.")
    require_reconciled_invoice(invoice)
    from apps.notifications.models import EmailDelivery
    deliveries = EmailDelivery.objects.select_for_update().filter(event_key=f"payment.receipt:{payment.pk}")
    if deliveries.filter(status__in=["sending", "uncertain"]).exists():
        raise ValidationError("Receipt delivery is in progress or uncertain. Reconcile it before reversing.")
    deliveries.filter(status__in=["pending", "retry"]).update(status="cancelled", next_attempt_at=None)
    payment.status = InvoicePayment.Status.CANCELED
    payment.save(update_fields=["status"])
    invoice.amount_paid -= payment.amount
    invoice.status = _invoice_status(invoice)
    invoice.save(update_fields=["amount_paid", "status"])
    InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="payment_reversed",
        description=f"PAY-{payment.pk:06d} reversed by user {actor.pk}: {reason}"[:255])
    return payment
