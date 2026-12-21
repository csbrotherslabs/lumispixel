"""IW9 reconciled photographer intelligence; no platform revenue inference."""
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.clients.financial_ledger import ZERO
from apps.clients.models import CreditApplication, InvoicePayment
from apps.notifications.models import EmailDelivery
from apps.notifications.business_reconciliation import missing_email_queries
from .financial_operations import financial_scope, reconciliation_projection
from .intelligence_contracts import REGISTRY, Reading, authorize, require_elapsed_period


def _in_period(query, field, period):
    return query.filter(**{field + "__gte": period.start, field + "__lt": period.end})


def _currency_readings(query, key, currency_field, value_field="amount", condition=None, currencies=()):
    observed = {row[currency_field]: row["value"] for row in query.order_by().values(currency_field).annotate(
        value=Sum(value_field, filter=condition, default=ZERO))}
    for currency in currencies:
        observed.setdefault(currency, ZERO)
    return [Reading(key, value, code) for code, value in sorted(observed.items())] or [
        Reading(key, None, status="unavailable")]


def _financial_readings(period, *, include_reconciliation=False):
    invoices, payments, refunds, credits, issued, completed, returned, balances, checks = financial_scope()
    counts, _, grouped = reconciliation_projection(checks, balances, timezone.now().date())
    invalid = any(counts)
    if invalid:
        result = [Reading(key, None, status="unavailable") for key in REGISTRY if key.startswith("finance.")]
    else:
        currencies = tuple(row["currency"] for row in grouped)
        period_payments = _in_period(completed, "paid_at", period)
        period_refunds = _in_period(returned, "refunded_at", period)
        applications = _in_period(CreditApplication.objects.filter(
            credit__invoice__in=issued).exclude(credit__status="void"), "applied_at", period)
        failed = _in_period(payments.filter(status=InvoicePayment.Status.FAILED), "created_at", period)
        result = [Reading("finance.issued_invoices", sum(row["issued"] for row in grouped)),
            Reading("finance.completed_payments", period_payments.count()),
            Reading("finance.completed_refunds", period_refunds.count()),
            Reading("finance.failed_payments", failed.count()),
            Reading("finance.credit_applications", applications.count()),
            Reading("finance.platform_revenue", None, status="unavailable")]
        for query, key, field in ((period_payments, "gross_payments", "invoice__currency"),
                (period_refunds, "refund_volume", "payment__invoice__currency"),
                (applications, "applied_credits", "currency")):
            result.extend(_currency_readings(query, "finance."+key, field, currencies=currencies))
        for key in ("overdue", "upcoming", "undated"):
            result.append(Reading("finance."+key, sum(row[key+"_count"] for row in grouped)))
        for key, field in (("outstanding", "outstanding"), ("overdue_value", "overdue"),
                           ("upcoming_value", "upcoming"), ("undated_value", "undated")):
            result.extend([Reading("finance."+key, row[field], row["currency"]) for row in grouped] or
                [Reading("finance."+key, None, status="unavailable")])
    if not invalid:
        from .iw14_contracts import MARKETING_FINANCE_KEYS
        result.extend(Reading(key, None, status="unavailable") for key in MARKETING_FINANCE_KEYS)
    if include_reconciliation:
        email = EmailDelivery.objects.filter(lifecycle_kind__in=("invoice.email", "payment.receipt", "booking.balance"))
        metrics = email.aggregate(email_uncertain=Count("pk", filter=Q(status="uncertain")),
            email_failed=Count("pk", filter=Q(status__in=("dead", "failed"))))
        missing = missing_email_queries().get("invoice_issue")
        result.extend([Reading("finance_reconciliation.failed_checks", sum(n > 0 for n in counts)),
            Reading("finance_reconciliation.findings", sum(counts)),
            Reading("finance_reconciliation.missing_invoice_email", missing.count() if missing is not None else None,
                status="measured" if missing is not None else "unavailable")])
        result.extend(Reading("finance_reconciliation."+key, value) for key, value in metrics.items())
    return tuple(result)


def financial_readings(user, period):
    authorize(user, "finance.issued_invoices")
    return _financial_readings(require_elapsed_period(period))
