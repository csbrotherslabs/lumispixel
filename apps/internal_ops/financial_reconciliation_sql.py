"""Set-based PostgreSQL global evidence projection, private trusted readers only.

The five expensive checks reproduce financial_scope() semantics. Preaggregate
each ledger at its own grain before joining, so multiple payments, refunds,
credits or applications cannot multiply amounts. No writes or persisted cache.
The ORM reference remains in financial_operations for other databases and parity.
"""
from django.db import connection
from apps.clients.models import ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit, CreditApplication

CHECK_LABELS = (
    "Payment over-refunded",
    "Credit application evidence mismatch",
    "Cash ledger differs from invoice",
    "Invoice over-settled",
    "Paid invoice with remaining balance",
)

BALANCE_FIELDS = ("currency", "issued", "outstanding", "overdue", "upcoming", "undated",
                  "overdue_count", "upcoming_count", "undated_count")


def ledger_projection(today, *, samples=False):
    """Return counts/samples and currency stock from a single database statement."""
    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL projection requires PostgreSQL.")
    invoice, payment, refund, credit, application = (
        connection.ops.quote_name(model._meta.db_table)
        for model in (ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit, CreditApplication))
    # All identifiers are trusted model metadata, never request parameters.
    sql = f"""
    /* iw9_ledger_projection */
    WITH refund_by_payment_owner AS MATERIALIZED (
        SELECT payment_id, photographer_id, SUM(amount) AS amount
        FROM {refund} WHERE status = 'completed'
        GROUP BY payment_id, photographer_id
    ), refund_by_payment AS (
        SELECT payment_id, SUM(amount) AS amount
        FROM refund_by_payment_owner GROUP BY payment_id
    ), cash_by_invoice AS (
        SELECT p.invoice_id, p.photographer_id,
            SUM(p.amount) FILTER (WHERE p.status = 'completed') AS cash,
            SUM(r.amount) AS returned
        FROM {payment} p
        LEFT JOIN refund_by_payment_owner r
            ON r.payment_id = p.id AND r.photographer_id = p.photographer_id
        GROUP BY p.invoice_id, p.photographer_id
    ), applications AS (
        SELECT a.credit_id, SUM(a.amount) AS observed,
            BOOL_OR(a.currency <> i.currency) AS wrong_currency
        FROM {application} a
        JOIN {credit} c ON c.id = a.credit_id
        JOIN {invoice} i ON i.id = c.invoice_id
        GROUP BY a.credit_id
    ), credit_evidence AS MATERIALIZED (
        SELECT c.id, c.invoice_id, c.photographer_id, c.status,
            c.original_amount, c.remaining_amount, c.amount,
            CASE WHEN c.status = 'void' THEN 0
                 WHEN c.original_amount > 0 THEN c.original_amount - c.remaining_amount
                 WHEN c.status = 'applied' THEN c.amount ELSE 0 END AS consumed,
            COALESCE(a.observed, 0) AS observed,
            COALESCE(a.wrong_currency, FALSE) AS wrong_currency
        FROM {credit} c LEFT JOIN applications a ON a.credit_id = c.id
    ), credit_by_invoice AS (
        SELECT invoice_id, photographer_id, SUM(consumed) AS consumed
        FROM credit_evidence GROUP BY invoice_id, photographer_id
    ), invoice_evidence AS MATERIALIZED (
        SELECT i.id, i.currency, i.status, i.due_date, i.total, i.amount_paid,
            COALESCE(p.cash, 0) AS cash, COALESCE(p.returned, 0) AS returned,
            COALESCE(c.consumed, 0) AS consumed,
            GREATEST(0, i.total - i.amount_paid - COALESCE(c.consumed, 0)) AS balance
        FROM {invoice} i
        LEFT JOIN cash_by_invoice p ON p.invoice_id = i.id AND p.photographer_id = i.photographer_id
        LEFT JOIN credit_by_invoice c ON c.invoice_id = i.id AND c.photographer_id = i.photographer_id
        WHERE i.status IN ('sent', 'partially_paid', 'paid')
    ), findings AS (
        SELECT 0 AS check_id, p.id FROM {payment} p
        JOIN refund_by_payment r ON r.payment_id = p.id
        WHERE r.amount > p.amount
        UNION ALL
        SELECT 1, c.id FROM credit_evidence c
        WHERE c.consumed <> c.observed
           OR (c.original_amount > 0 AND c.original_amount <> c.amount)
           OR (c.status = 'draft' AND c.original_amount = 0)
           OR (c.status = 'applied' AND c.remaining_amount > 0)
           OR (c.status = 'draft' AND c.original_amount > 0 AND c.remaining_amount = 0)
           OR c.wrong_currency OR c.status NOT IN ('draft', 'applied', 'void')
        UNION ALL
        SELECT f.check_id, i.id FROM invoice_evidence i
        CROSS JOIN LATERAL (VALUES
            (2, i.amount_paid <> i.cash - i.returned),
            (3, i.total < i.amount_paid + i.consumed),
            (4, i.status = 'paid' AND i.balance > 0)
        ) AS f(check_id, invalid) WHERE f.invalid
    ), ranked AS (
        SELECT check_id, id, ROW_NUMBER() OVER (PARTITION BY check_id ORDER BY id) AS rn
        FROM findings
    ), counts AS (
        SELECT check_id, COUNT(*) AS n,
            ARRAY_AGG(id ORDER BY id) FILTER (WHERE %s AND rn <= 10) AS sample
        FROM ranked GROUP BY check_id
    ), due AS (SELECT %s::date AS today)
    SELECT 'check', check_id::text, n, sample,
        NULL::numeric, NULL::numeric, NULL::numeric, NULL::numeric,
        NULL::bigint, NULL::bigint, NULL::bigint
    FROM counts
    UNION ALL
    SELECT 'balance', currency, COUNT(*), NULL::bigint[],
        SUM(balance),
        COALESCE(SUM(balance) FILTER (WHERE due_date < today), 0),
        COALESCE(SUM(balance) FILTER (WHERE due_date >= today), 0),
        COALESCE(SUM(balance) FILTER (WHERE due_date IS NULL), 0),
        COUNT(*) FILTER (WHERE balance > 0 AND due_date < today),
        COUNT(*) FILTER (WHERE balance > 0 AND due_date >= today),
        COUNT(*) FILTER (WHERE balance > 0 AND due_date IS NULL)
    FROM invoice_evidence CROSS JOIN due GROUP BY currency
    """
    counts = {label: (0, []) for label in CHECK_LABELS}
    grouped = []
    with connection.cursor() as cursor:
        cursor.execute(sql, (samples, today))
        for kind, key, n, ids, *amounts in cursor.fetchall():
            if kind == "check":
                counts[CHECK_LABELS[int(key)]] = (n, ids or [])
            else:
                grouped.append(dict(zip(BALANCE_FIELDS, (key, n, *amounts))))
    return counts, sorted(grouped, key=lambda row: row["currency"])
