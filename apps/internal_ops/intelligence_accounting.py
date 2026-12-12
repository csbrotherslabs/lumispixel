"""Read-only AI ledger balance diagnostic; no repair or grant execution.

Current balance equations assume zero opening balances and complete retained
ledger history. Unknown adjustment semantics explicitly prevent certification.
This diagnostic is separate from gross event-volume measures.
"""
from django.db.models import Count, F, Q, Sum, OuterRef, Subquery, DecimalField, Value
from django.db.models.functions import Coalesce
from apps.billing.models import AIUsageAccount, AIUsagePeriod, AIUsageTransaction
from .intelligence_contracts import authorize

K = AIUsageTransaction.Kind
NUMBER = DecimalField(max_digits=38, decimal_places=0)


def _sum(group, field, kinds, relation):
    rows = AIUsageTransaction.objects.filter(
        **{relation: OuterRef("pk")}, kind__in=kinds
    ).order_by().values(relation).annotate(total=Sum(field, output_field=NUMBER))
    return Coalesce(Subquery(rows.values("total")[:1], output_field=NUMBER),
                    Value(0, output_field=NUMBER), output_field=NUMBER)


def _diagnostic():
    periods = AIUsagePeriod.objects.annotate(
        ir=_sum("period", "included_units", [K.RESERVE], "period_id"),
        pr=_sum("period", "purchased_units", [K.RESERVE], "period_id"),
        isr=_sum("period", "included_units", [K.SETTLE, K.RELEASE], "period_id"),
        psr=_sum("period", "purchased_units", [K.SETTLE, K.RELEASE], "period_id"),
        settled=_sum("period", "included_units", [K.SETTLE], "period_id"),
        reversed_units=_sum("period", "included_units", [K.REVERSE], "period_id"),
    )
    period_counts = periods.aggregate(
        periods=Count("pk"),
        included_reserved_mismatch=Count("pk", filter=~Q(included_reserved=F("ir")-F("isr"))),
        purchased_reserved_mismatch=Count("pk", filter=~Q(purchased_reserved=F("pr")-F("psr"))),
        included_consumed_mismatch=Count("pk", filter=~Q(included_consumed=F("settled")-F("reversed_units"))),
    )
    accounts = AIUsageAccount.objects.annotate(
        grants=_sum("account", "purchased_units", [K.PURCHASE_GRANT], "account_id"),
        settled=_sum("account", "purchased_units", [K.SETTLE], "account_id"),
        reversed_units=_sum("account", "purchased_units", [K.REVERSE], "account_id"),
    )
    account_counts = accounts.aggregate(
        accounts=Count("pk"),
        purchased_balance_mismatch=Count("pk", filter=~Q(purchased_balance=F("grants")-F("settled")+F("reversed_units"))),
    )
    tx = AIUsageTransaction.objects.order_by()
    anomalies = tx.aggregate(
        unknown_adjustments=Count("pk", filter=Q(kind=K.ADJUSTMENT)),
        unknown_kinds=Count("pk", filter=~Q(kind__in=K.values)),
        invalid_grants=Count("pk", filter=Q(kind=K.PURCHASE_GRANT) & (
            ~Q(included_units=0) | Q(purchased_units=0) | Q(related_transaction__isnull=False))),
        invalid_period_links=Count("pk", filter=Q(kind__in=(K.RESERVE,K.SETTLE,K.RELEASE,K.REVERSE)) &
            (Q(period__isnull=True) | ~Q(account_id=F("period__account_id")))),
    )
    # Reuse the movement relationship checks across the entire ledger, not a
    # date-limited balance calculation. Diagnostic never mutates the accounts.
    from .intelligence_resources import _ledger_integrity
    result = {**period_counts, **account_counts, **anomalies,
              "movement_integrity": _ledger_integrity()}
    mismatches = any(v for k,v in result.items() if k not in ("periods","accounts","movement_integrity"))
    result["status"] = "unreconciled" if mismatches or not result["movement_integrity"] else "equations_match"
    # An equation match is not proof of complete ledger provenance.
    return result


def ai_accounting_diagnostic(user):
    authorize(user, "finance.issued_invoices")
    return _diagnostic()
