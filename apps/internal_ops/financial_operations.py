"""Current photographer financial exceptions and currency-specific recorded flows.

No platform prices, provider settlement claims or cross-currency aggregation.
Aggregate access only; bounded record identifiers are restricted to superusers.
"""
from datetime import timedelta
from django.db.models import Count, F, Q, Sum
from django.db import connection, transaction
from django.utils import timezone
from apps.clients.financial_ledger import (ISSUED, ZERO, invalid_credits, invalid_refunds,
    over_refunded, with_cash_evidence)
from apps.clients.models import ClientInvoice, CreditApplication, InvoiceCredit, InvoicePayment, PaymentRefund
from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from apps.dashboard.tenant_integrity import inconsistent
from .access import Capability, fresh_capability_actor


def financial_scope():
    """Shared Batch B source predicates; caller controls authorization and transaction."""
    invoices = ClientInvoice.objects.order_by()
    payments = InvoicePayment.objects.order_by()
    refunds = PaymentRefund.objects.order_by()
    credits = InvoiceCredit.objects.order_by()
    issued = invoices.filter(status__in=ISSUED)
    completed = payments.filter(status=InvoicePayment.Status.COMPLETED)
    returned = refunds.filter(status=PaymentRefund.Status.COMPLETED)
    balances = with_cash_evidence(issued)
    checks = [
        ("Invoice ownership mismatch", inconsistent(invoices)),
        ("Payment ownership mismatch", inconsistent(payments)),
        ("Refund ownership mismatch", inconsistent(refunds)),
        ("Credit ownership mismatch", inconsistent(credits)),
        ("Invalid invoice currency", invoices.exclude(currency__in=SUPPORTED_CURRENCIES)),
        ("Booking / invoice currency mismatch", invoices.filter(booking__isnull=False).exclude(currency=F("booking__payment_currency"))),
        ("Completed payment on non-issued invoice", completed.exclude(invoice__status__in=ISSUED)),
        ("Payment fee exceeds amount", payments.filter(processor_fee__gt=F("amount"))),
        ("Refund without completed payment", invalid_refunds(refunds)),
        ("Payment over-refunded", over_refunded(payments)),
        ("Credit application evidence mismatch", invalid_credits(credits)),
        ("Consumed credit on non-issued invoice", credits.exclude(invoice__status__in=ISSUED).exclude(status=InvoiceCredit.Status.VOID).filter(Q(status=InvoiceCredit.Status.APPLIED) | Q(remaining_amount__lt=F("original_amount")))),
        ("Cash ledger differs from invoice", balances.exclude(amount_paid=F("cash_total")-F("returned_total"))),
        ("Invoice over-settled", balances.filter(total__lt=F("amount_paid")+F("credit_total"))),
        ("Paid invoice with remaining balance", balances.filter(status=ClientInvoice.Status.PAID, balance_due__gt=0)),
    ]
    return invoices, payments, refunds, credits, issued, completed, returned, balances, checks


def grouped_balances(balances, today):
    """One currency-grain scan for amounts and disjoint due-date counts."""
    overdue = Q(due_date__lt=today)
    upcoming = Q(due_date__gte=today)
    undated = Q(due_date__isnull=True)
    open_balance = Q(balance_due__gt=0)
    return list(balances.order_by().values("currency").annotate(
        issued=Count("pk"), outstanding=Sum("balance_due", default=ZERO),
        overdue=Sum("balance_due", filter=overdue, default=ZERO),
        upcoming=Sum("balance_due", filter=upcoming, default=ZERO),
        undated=Sum("balance_due", filter=undated, default=ZERO),
        overdue_count=Count("pk", filter=open_balance & overdue),
        upcoming_count=Count("pk", filter=open_balance & upcoming),
        undated_count=Count("pk", filter=open_balance & undated)))


def reconciliation_projection(checks, balances, today, *, samples=False, reference=False, flow_period=None):
    """Preserve all 15 check categories and bounded authorized samples.

    All fifteen checks and stock share one set-based PostgreSQL statement.
    The canonical ORM predicates remain the reference and portable fallback.
    """
    from .financial_reconciliation_sql import CHECK_LABELS, ledger_projection
    optimized = connection.vendor == "postgresql" and not reference
    flows = None
    if optimized:
        projected = ledger_projection(today, samples=samples, flow_period=flow_period)
        ledger, grouped = projected[:2]
        if flow_period is not None:
            flows = projected[2]
    else:
        ledger, grouped = {}, []
    if optimized and set(ledger) != {label for label, _ in checks}:
        raise RuntimeError("Financial reconciliation check catalog mismatch.")
    exceptions = []
    counts = []
    for label, rows in checks:
        if label in ledger:
            count, ids = ledger[label]
        else:
            count = rows.count()
            ids = list(rows.order_by("pk").values_list("pk", flat=True)[:10]) if count and samples else []
        counts.append(count)
        if count:
            exceptions.append({"label": label, "count": count, "model": rows.model._meta.label_lower,
                               "sample": ids})
    if any(counts):
        grouped = []
    elif not optimized:
        grouped = grouped_balances(balances, today)
    result = counts, exceptions, sorted(grouped, key=lambda row: row["currency"])
    return (*result, flows) if flow_period is not None else result


def financial_report(user, days="30"):
    # Normal PostgreSQL requests observe one coherent database snapshot.
    # Existing outer test/worker transactions own their isolation level.
    if connection.vendor == "postgresql" and not connection.in_atomic_block:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            return _financial_report(user, days)
    return _financial_report(user, days)


def _financial_report(user, days="30"):
    actor = fresh_capability_actor(user, Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ)
    days = int(days) if days in ("7", "30", "90") else 30
    now = timezone.now()
    start = now - timedelta(days=days)
    today = timezone.localdate()
    invoices, payments, refunds, credits, issued, completed, returned, balances, checks = financial_scope()
    counts, exceptions, grouped, flows = reconciliation_projection(
        checks, balances, today, samples=actor.is_superuser, flow_period=(start, now))
    valid = not exceptions
    currency_rows = []
    if valid:
        groups = {row["currency"]: row.copy() for row in grouped}
        if flows is not None:
            for flow in flows:
                groups.setdefault(flow["currency"], {"currency": flow["currency"]}).update(flow)
        else:
            # Keep the independent ORM reference and portable fallback.
            def merge(rows, field, metrics):
                for row in rows.order_by().values(field).annotate(**metrics):
                    code = row.pop(field)
                    groups.setdefault(code, {"currency": code}).update(row)
            merge(completed.filter(paid_at__gte=start, paid_at__lt=now), "invoice__currency",
                {"received": Sum("amount"), "payment_count": Count("pk")})
            merge(returned.filter(refunded_at__gte=start, refunded_at__lt=now), "payment__invoice__currency",
                {"refunded": Sum("amount"), "refund_count": Count("pk")})
            merge(CreditApplication.objects.filter(applied_at__gte=start, applied_at__lt=now), "currency",
                {"applied": Sum("amount"), "application_count": Count("pk")})
        for code in sorted(groups):
            row = groups[code]
            for key in ("received", "refunded", "applied", "outstanding", "overdue", "upcoming", "undated"):
                row.setdefault(key, ZERO)
            for key in ("issued", "payment_count", "refund_count", "application_count"):
                row.setdefault(key, 0)
            row["net_cash"] = row["received"] - row["refunded"]
            currency_rows.append(row)
    payment_status = payments.aggregate(failed_payments=Count("pk", filter=Q(status=InvoicePayment.Status.FAILED)),
        pending_payments=Count("pk", filter=Q(status=InvoicePayment.Status.PENDING)))
    refund_status = refunds.aggregate(failed_refunds=Count("pk", filter=Q(status=PaymentRefund.Status.FAILED)),
        pending_refunds=Count("pk", filter=Q(status=PaymentRefund.Status.PENDING)))
    return {"days": days, "start": start, "as_of": now, "valid": valid, "currencies": currency_rows,
        "exceptions": exceptions, **payment_status, **refund_status,
        "overdue_count": sum(row["overdue_count"] for row in grouped) if valid else None,
        "upcoming_count": sum(row["upcoming_count"] for row in grouped) if valid else None,
        "undated_count": sum(row["undated_count"] for row in grouped) if valid else None}
