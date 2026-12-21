"""Owner-scoped presentation data for the shared financial record drawer."""
from decimal import Decimal

from apps.dashboard.workspace_links import reverse

from apps.clients.models import ClientActivity, ClientInvoice, ClientSession, InvoiceCredit, InvoicePayment, PaymentRefund
from apps.dashboard.financial import format_currency


RECORD_MODELS = {"invoice": ClientInvoice, "payment": InvoicePayment, "refund": PaymentRefund, "credit": InvoiceCredit}
PREFIXES = {"invoice": "INV", "payment": "PAY", "refund": "REF", "credit": "CRD"}


def financial_record_detail(profile, kind, pk, currency="USD"):
    """Fetch one record through its owner scope and return common drawer sections."""
    model = RECORD_MODELS.get(kind)
    if not model:
        return None
    related = "client" if kind == "invoice" else "payment__invoice__client" if kind == "refund" else "invoice__client"
    item = model.objects.for_photographer(profile).select_related(related).filter(pk=pk).first()
    if not item:
        return None
    invoice = item if kind == "invoice" else item.payment.invoice if kind == "refund" else item.invoice
    currency = invoice.currency
    client = invoice.client
    booking = invoice.booking
    payments = list(invoice.payments.for_photographer(profile))
    credits = list(invoice.credits.for_photographer(profile))
    paid = sum((p.amount for p in payments if p.status == InvoicePayment.Status.COMPLETED), Decimal("0"))
    from apps.clients.financial_ledger import credit_applied
    credited = sum((credit_applied(c) for c in credits), Decimal("0"))

    if kind == "invoice":
        amount, occurred = item.total, item.created_at
        summary = [("Subtotal", format_currency(item.total, currency)), ("Discount", format_currency(0, currency)),
                   ("Tax", format_currency(0, currency)), ("Total", format_currency(item.total, currency)),
                   ("Amount paid", format_currency(item.amount_paid, currency)), ("Credits applied", format_currency(credited, currency)),
                   ("Balance due", format_currency(item.balance, currency))]
        details = [("Issue date", item.created_at), ("Due date", item.due_date or "Not set"), ("Payment terms", "Due on receipt" if not item.due_date else "Due by stated date")]
        notes = item.internal_notes
    elif kind == "payment":
        amount, occurred = item.amount, item.paid_at
        summary = [("Gross amount", format_currency(item.amount, currency)), ("Processing fee", format_currency(item.processor_fee, currency)), ("Net amount", format_currency(item.amount - item.processor_fee, currency))]
        details = [("Payment date", item.paid_at), ("Payment method", item.get_method_display()), ("Source", "External" if item.method == InvoicePayment.Method.EXTERNAL else "Manual entry"),
                   ("External reference", item.external_reference or "Not recorded")]
        notes = item.internal_note
    elif kind == "refund":
        amount, occurred = item.amount, item.refunded_at
        summary = [("Refund amount", format_currency(item.amount, currency))]
        details = [("Original payment", f"PAY-{item.payment_id:06d}"), ("Refund reason", item.reason or "Not recorded"),
                   ("Refund date", item.refunded_at), ("Status", item.get_status_display())]
        notes = item.internal_note
    else:
        amount, occurred = item.amount, item.created_at
        remaining = item.remaining_amount if item.status == InvoiceCredit.Status.DRAFT else Decimal("0")
        summary = [("Original amount", format_currency(item.amount, currency)), ("Remaining amount", format_currency(remaining, currency))]
        details = [("Reason", item.reason or "Not recorded"), ("Expiration date", item.expires_at or "No expiration"), ("Issued date", item.created_at)]
        notes = item.internal_note

    related_records = [{"label": f"Payment PAY-{p.pk:06d}", "url": reverse("photographer_workspace:financial_record_detail", args=["payment", p.pk])} for p in payments if kind != "payment" or p.pk != item.pk]
    related_records += [{"label": f"Credit CRD-{c.pk:06d}", "url": reverse("photographer_workspace:financial_record_detail", args=["credit", c.pk])} for c in credits if kind != "credit" or c.pk != item.pk]
    related_records += [{"label": f"Refund REF-{r.pk:06d}", "url": reverse("photographer_workspace:financial_record_detail", args=["refund", r.pk])} for p in payments for r in p.refunds.for_photographer(profile) if kind != "refund" or r.pk != item.pk]
    activities = list(ClientActivity.objects.for_photographer(profile).filter(client=client).order_by("-occurred_at")[:8])
    timeline = [{"label": a.get_event_type_display(), "detail": a.description, "at": a.occurred_at} for a in activities]
    timeline.append({"label": "Created", "detail": f"{kind.title()} record created", "at": item.created_at})
    from uuid import uuid4
    from django.utils import timezone
    can_apply = kind == "credit" and item.status == InvoiceCredit.Status.DRAFT and item.remaining_amount > 0 and invoice.balance > 0 and invoice.status in ("sent", "partially_paid") and (not item.expires_at or item.expires_at >= timezone.localdate())
    applications = list(item.applications.order_by("-applied_at", "-pk")[:50]) if kind == "credit" else []
    return {"record_id": item.pk, "can_apply": can_apply, "application_key": uuid4().hex if can_apply else "",
            "application_limit": min(item.remaining_amount, invoice.balance) if can_apply else None,
            "currency": currency, "applications": applications, "kind": kind, "type_label": kind.title(), "reference": f"{PREFIXES[kind]}-{item.pk:06d}",
            "detail_url": reverse("photographer_workspace:financial_record_detail", args=[kind, item.pk]),
            "status": item.status, "status_label": item.get_status_display(), "amount": format_currency(amount, currency),
            "payment_method": item.get_method_display() if kind == "payment" else "",
            "invoice_number": invoice.invoice_number or f"INV-{invoice.pk:06d}",
            "summary": summary, "details": details, "client": client, "client_url": reverse("photographer_workspace:client_detail", args=[client.pk]),
            "booking": booking, "booking_url": reverse("photographer_workspace:booking_detail", args=[booking.pk]) if booking else "",
            "invoice_reference": f"INV-{invoice.pk:06d}", "invoice_url": reverse("photographer_workspace:invoice_view", args=[invoice.pk]),
            "related_records": related_records, "timeline": sorted(timeline, key=lambda event: event["at"], reverse=True), "notes": notes,
            "occurred": occurred}
