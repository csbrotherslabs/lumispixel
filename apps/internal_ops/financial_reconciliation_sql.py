"""Set-based PostgreSQL global evidence projection, private trusted readers only.

All fifteen checks reproduce financial_scope() semantics. Preaggregate
each ledger at its own grain before joining, so multiple payments, refunds,
credits or applications cannot multiply amounts. No writes or persisted cache.
The ORM reference remains in financial_operations for other databases and parity.
Parent context is materialized before exception predicates to prevent repeated
primary-key probes for rare or empty exception sets. Compatible checks share
one findings scan per evidence grain; a row may emit multiple independent findings.
"""
from django.db import connection
from apps.clients.models import Client, ClientSession, ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit, CreditApplication
from apps.clients.payment_terms import SUPPORTED_CURRENCIES

CHECK_LABELS = (
    "Payment over-refunded",
    "Credit application evidence mismatch",
    "Cash ledger differs from invoice",
    "Invoice over-settled",
    "Paid invoice with remaining balance",
    "Invoice ownership mismatch",
    "Payment ownership mismatch",
    "Refund ownership mismatch",
    "Credit ownership mismatch",
    "Invalid invoice currency",
    "Booking / invoice currency mismatch",
    "Completed payment on non-issued invoice",
    "Payment fee exceeds amount",
    "Refund without completed payment",
    "Consumed credit on non-issued invoice",
)

BALANCE_FIELDS = ("currency", "issued", "outstanding", "overdue", "upcoming", "undated",
                  "overdue_count", "upcoming_count", "undated_count")


def ledger_projection(today, *, samples=False):
    """Return counts/samples and currency stock from a single database statement."""
    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL projection requires PostgreSQL.")
    invoice, payment, refund, credit, application, client, booking = (
        connection.ops.quote_name(model._meta.db_table)
        for model in (ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit, CreditApplication, Client, ClientSession))
    # All identifiers are trusted model metadata, never request parameters.
    sql = f"""
    /* iw9_ledger_projection */
    WITH invoice_context AS MATERIALIZED (
        SELECT i.id, i.photographer_id, i.currency, i.status, i.due_date,
            i.total, i.amount_paid, i.client_id, i.booking_id,
            c.photographer_id AS client_owner,
            b.photographer_id AS booking_owner, b.client_id AS booking_client,
            b.payment_currency AS booking_currency
        FROM {invoice} i
        JOIN {client} c ON c.id = i.client_id
        LEFT JOIN {booking} b ON b.id = i.booking_id
    ), payment_context AS MATERIALIZED (
        SELECT p.id, p.invoice_id, p.photographer_id, p.amount, p.status, p.processor_fee,
            i.status AS invoice_status, i.photographer_id AS invoice_owner, i.client_owner
        FROM {payment} p JOIN invoice_context i ON i.id = p.invoice_id
    ), refund_context AS MATERIALIZED (
        SELECT r.id, r.payment_id, r.photographer_id, r.amount, r.status,
            p.status AS payment_status, p.photographer_id AS payment_owner,
            p.invoice_owner, p.client_owner
        FROM {refund} r JOIN payment_context p ON p.id = r.payment_id
    ), refund_by_payment AS (
        -- Cap checks include ALL completed refunds, even corrupt owners.
        -- Invoice cash evidence includes only same-owner completed refunds.
        SELECT payment_id, SUM(amount) AS returned_all,
            SUM(amount) FILTER (WHERE photographer_id = payment_owner) AS returned_owner
        FROM refund_context WHERE status = 'completed'
        GROUP BY payment_id
    ), payment_evidence AS MATERIALIZED (
        SELECT p.*, COALESCE(r.returned_all, 0) AS returned_all,
            COALESCE(r.returned_owner, 0) AS returned_owner
        FROM payment_context p LEFT JOIN refund_by_payment r ON r.payment_id = p.id
    ), cash_by_invoice AS (
        SELECT invoice_id, photographer_id,
            SUM(amount) FILTER (WHERE status = 'completed') AS cash,
            SUM(returned_owner) AS returned
        FROM payment_evidence GROUP BY invoice_id, photographer_id
    ), credit_context AS MATERIALIZED (
        SELECT c.id, c.invoice_id, c.photographer_id, c.status,
            c.original_amount, c.remaining_amount, c.amount,
            i.currency AS invoice_currency, i.status AS invoice_status,
            i.photographer_id AS invoice_owner, i.client_owner
        FROM {credit} c JOIN invoice_context i ON i.id = c.invoice_id
    ), applications AS (
        SELECT a.credit_id, SUM(a.amount) AS observed,
            BOOL_OR(a.currency <> c.invoice_currency) AS wrong_currency
        FROM {application} a JOIN credit_context c ON c.id = a.credit_id
        GROUP BY a.credit_id
    ), credit_evidence AS MATERIALIZED (
        SELECT c.*,
            CASE WHEN c.status = 'void' THEN 0
                 WHEN c.original_amount > 0 THEN c.original_amount - c.remaining_amount
                 WHEN c.status = 'applied' THEN c.amount ELSE 0 END AS consumed,
            COALESCE(a.observed, 0) AS observed,
            COALESCE(a.wrong_currency, FALSE) AS wrong_currency
        FROM credit_context c LEFT JOIN applications a ON a.credit_id = c.id
    ), credit_by_invoice AS (
        SELECT invoice_id, photographer_id, SUM(consumed) AS consumed
        FROM credit_evidence GROUP BY invoice_id, photographer_id
    ), invoice_evidence AS MATERIALIZED (
        SELECT i.id, i.currency, i.status, i.due_date, i.total, i.amount_paid,
            COALESCE(p.cash, 0) AS cash, COALESCE(p.returned, 0) AS returned,
            COALESCE(c.consumed, 0) AS consumed,
            GREATEST(0, i.total - i.amount_paid - COALESCE(c.consumed, 0)) AS balance
        FROM invoice_context i
        LEFT JOIN cash_by_invoice p ON p.invoice_id = i.id AND p.photographer_id = i.photographer_id
        LEFT JOIN credit_by_invoice c ON c.invoice_id = i.id AND c.photographer_id = i.photographer_id
        WHERE i.status IN ('sent', 'partially_paid', 'paid')
    ), findings AS (
        -- Evaluate each evidence grain once. ProjectSet expands only actual
        -- violations, retaining independent checks on the same record.
        SELECT unnest(array_remove(ARRAY[
            CASE WHEN returned_all > amount THEN 0 END,
            CASE WHEN invoice_owner <> photographer_id OR client_owner <> photographer_id THEN 6 END,
            CASE WHEN status = 'completed' AND invoice_status NOT IN ('sent', 'partially_paid', 'paid') THEN 11 END,
            CASE WHEN processor_fee > amount THEN 12 END
        ], NULL)) AS check_id, id
        FROM payment_evidence
        UNION ALL
        SELECT unnest(array_remove(ARRAY[
            CASE WHEN consumed <> observed
                OR (original_amount > 0 AND original_amount <> amount)
                OR (status = 'draft' AND original_amount = 0)
                OR (status = 'applied' AND remaining_amount > 0)
                OR (status = 'draft' AND original_amount > 0 AND remaining_amount = 0)
                OR wrong_currency OR status NOT IN ('draft', 'applied', 'void') THEN 1 END,
            CASE WHEN invoice_owner <> photographer_id OR client_owner <> photographer_id THEN 8 END,
            CASE WHEN invoice_status NOT IN ('sent', 'partially_paid', 'paid') AND status <> 'void'
                AND (status = 'applied' OR remaining_amount < original_amount) THEN 14 END
        ], NULL)), id
        FROM credit_evidence
        UNION ALL
        SELECT unnest(array_remove(ARRAY[
            CASE WHEN amount_paid <> cash - returned THEN 2 END,
            CASE WHEN total < amount_paid + consumed THEN 3 END,
            CASE WHEN status = 'paid' AND balance > 0 THEN 4 END
        ], NULL)), id
        FROM invoice_evidence
        UNION ALL
        SELECT unnest(array_remove(ARRAY[
            CASE WHEN client_owner <> photographer_id OR
                (booking_id IS NOT NULL AND (booking_owner <> photographer_id OR booking_client <> client_id)) THEN 5 END,
            CASE WHEN NOT (currency = ANY(%s)) THEN 9 END,
            CASE WHEN booking_id IS NOT NULL AND currency <> booking_currency THEN 10 END
        ], NULL)), id
        FROM invoice_context
        UNION ALL
        SELECT unnest(array_remove(ARRAY[
            CASE WHEN payment_owner <> photographer_id OR invoice_owner <> photographer_id
                OR client_owner <> photographer_id THEN 7 END,
            CASE WHEN status = 'completed' AND payment_status <> 'completed' THEN 13 END
        ], NULL)), id
        FROM refund_context
    ), ranked AS (
        SELECT check_id, id, ROW_NUMBER() OVER (PARTITION BY check_id ORDER BY id) AS rn
        FROM findings
    ), counts AS (
        SELECT check_id, COUNT(*) AS n,
            ARRAY_AGG(id::bigint ORDER BY id) FILTER (WHERE %s AND rn <= 10) AS sample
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
        cursor.execute(sql, (sorted(SUPPORTED_CURRENCIES), samples, today))
        for kind, key, n, ids, *amounts in cursor.fetchall():
            if kind == "check":
                counts[CHECK_LABELS[int(key)]] = (n, ids or [])
            else:
                grouped.append(dict(zip(BALANCE_FIELDS, (key, n, *amounts))))
    return counts, sorted(grouped, key=lambda row: row["currency"])
