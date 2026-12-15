"""Set-based PostgreSQL global evidence projection, private trusted readers only.

All fifteen checks reproduce financial_scope() semantics. Preaggregate
each ledger at its own grain before joining, so multiple payments, refunds,
credits or applications cannot multiply amounts. No writes or persisted cache.
The ORM reference remains in financial_operations for other databases and parity.
Parent context is materialized before exception predicates to prevent repeated
primary-key probes for rare or empty exception sets. Compatible checks share
one findings scan per evidence grain; a row may emit multiple independent findings.
"""
from django.conf import settings
from django.db import connection, transaction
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


def _execute_projection(sql, params):
    """Bound the work_mem increase to this SELECT, never the whole connection."""
    mb = getattr(settings, "IW9_LEDGER_WORK_MEM_MB", 16)
    if mb not in (0, 4, 16, 32, 64):
        raise ValueError("IW9_LEDGER_WORK_MEM_MB must be 0, 4, 16, 32 or 64.")
    if not mb:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    # A savepoint also restores local GUCs on failure inside an outer transaction.
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('work_mem'), pg_size_bytes(current_setting('work_mem'))")
            previous, previous_bytes = cursor.fetchone()
            changed = previous_bytes < mb * 1024 * 1024
            if changed:
                cursor.execute("SELECT set_config('work_mem', %s, true)", [f"{mb}MB"])
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            if changed:
                cursor.execute("SELECT set_config('work_mem', %s, true)", [previous])
            return rows


def _findings_branch(source, predicates):
    """Filter clean rows before expanding independent check IDs.

    All callers pass fixed internal SQL predicates, never request input.
    """
    cases = ", ".join(f"CASE WHEN {predicate} THEN {check_id} END"
                      for check_id, predicate in predicates)
    condition = " OR ".join(f"({predicate})" for _, predicate in predicates)
    return (f"SELECT unnest(array_remove(ARRAY[{cases}], NULL)) AS check_id, id "
            f"FROM {source} WHERE {condition}")


def ledger_projection(today, *, samples=False, flow_period=None):
    """Return checks and stock; optionally include period flows from shared evidence."""

    if connection.vendor != "postgresql":
        raise RuntimeError("PostgreSQL projection requires PostgreSQL.")
    invoice, payment, refund, credit, application, client, booking = (
        connection.ops.quote_name(model._meta.db_table)
        for model in (ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit, CreditApplication, Client, ClientSession))
    # Only fixed SQL fragments and trusted model metadata enter the statement.
    # Snapshot callers do not need flow dates or the additional aggregations.
    payment_flow_columns = ", p.paid_at, i.currency AS invoice_currency" if flow_period is not None else ""
    refund_flow_columns = ", r.refunded_at, p.invoice_currency" if flow_period is not None else ""
    period_columns = ", %s::timestamptz AS period_start, %s::timestamptz AS period_end" if flow_period is not None else ""
    flow_sql = f"""
    UNION ALL
    SELECT 'received', invoice_currency, COUNT(*), NULL::bigint[], SUM(amount),
        NULL::numeric, NULL::numeric, NULL::numeric, NULL::bigint, NULL::bigint, NULL::bigint
    FROM payment_context CROSS JOIN due
    WHERE status = 'completed' AND paid_at >= period_start AND paid_at < period_end
        AND NOT EXISTS (SELECT 1 FROM counts)
    GROUP BY invoice_currency
    UNION ALL
    SELECT 'refunded', invoice_currency, COUNT(*), NULL::bigint[], SUM(amount),
        NULL::numeric, NULL::numeric, NULL::numeric, NULL::bigint, NULL::bigint, NULL::bigint
    FROM refund_context CROSS JOIN due
    WHERE status = 'completed' AND refunded_at >= period_start AND refunded_at < period_end
        AND NOT EXISTS (SELECT 1 FROM counts)
    GROUP BY invoice_currency
    UNION ALL
    SELECT 'applied', currency, COUNT(*), NULL::bigint[], SUM(amount),
        NULL::numeric, NULL::numeric, NULL::numeric, NULL::bigint, NULL::bigint, NULL::bigint
    FROM {application} CROSS JOIN due
    WHERE applied_at >= period_start AND applied_at < period_end
        AND NOT EXISTS (SELECT 1 FROM counts)
    GROUP BY currency
    """ if flow_period is not None else ""
    findings_sql = "\\n        UNION ALL\\n        ".join((
        _findings_branch("payment_evidence", (
            (0, "returned_all > amount"),
            (6, "owner_mismatch"),
            (11, "status = 'completed' AND invoice_status NOT IN ('sent', 'partially_paid', 'paid')"),
            (12, "processor_fee > amount"),
        )),
        _findings_branch("credit_evidence", (
            (1, "evidence_mismatch"),
            (8, "owner_mismatch"),
            (14, "consumed_on_nonissued"),
        )),
        _findings_branch("invoice_evidence", (
            (2, "amount_paid <> cash - returned"),
            (3, "total < amount_paid + consumed"),
            (4, "status = 'paid' AND balance > 0"),
        )),
        _findings_branch("invoice_context", (
            (5, "owner_mismatch"),
            (9, "invalid_currency"),
            (10, "booking_currency_mismatch"),
        )),
        _findings_branch("refund_context", (
            (7, "owner_mismatch"),
            (13, "invalid_parent"),
        )),
    ))
    sql = f"""
    /* iw9_ledger_projection */
    WITH invoice_context AS MATERIALIZED (
        SELECT i.id, i.photographer_id, i.currency, i.status, i.due_date,
            i.total, i.amount_paid, c.photographer_id AS client_owner,
            c.photographer_id <> i.photographer_id OR
                (i.booking_id IS NOT NULL AND
                    (b.photographer_id <> i.photographer_id OR b.client_id <> i.client_id)) AS owner_mismatch,
            NOT (i.currency = ANY(%s)) AS invalid_currency,
            i.booking_id IS NOT NULL AND i.currency <> b.payment_currency AS booking_currency_mismatch
        FROM {invoice} i
        JOIN {client} c ON c.id = i.client_id
        LEFT JOIN {booking} b ON b.id = i.booking_id
    ), payment_context AS MATERIALIZED (
        SELECT p.id, p.invoice_id, p.photographer_id, p.amount, p.status, p.processor_fee,
            i.status AS invoice_status, i.photographer_id AS invoice_owner, i.client_owner{payment_flow_columns}
        FROM {payment} p JOIN invoice_context i ON i.id = p.invoice_id
    ), refund_context AS MATERIALIZED (
        SELECT r.id, r.amount, r.status,
            r.photographer_id <> p.photographer_id OR r.photographer_id <> p.invoice_owner
                OR r.photographer_id <> p.client_owner AS owner_mismatch,
            r.status = 'completed' AND p.status <> 'completed' AS invalid_parent{refund_flow_columns}
        FROM {refund} r JOIN payment_context p ON p.id = r.payment_id
    ), refund_by_payment AS (
        -- Cap checks include ALL completed refunds, even corrupt owners.
        -- Invoice cash evidence includes only same-owner completed refunds.
        -- Aggregate directly from narrow base rows rather than the wide
        -- refund context and its upstream invoice/customer ownership joins.
        SELECT r.payment_id, SUM(r.amount) AS returned_all,
            SUM(r.amount) FILTER (WHERE r.photographer_id = p.photographer_id) AS returned_owner
        FROM {refund} r JOIN {payment} p ON p.id = r.payment_id
        WHERE r.status = 'completed'
        GROUP BY r.payment_id
    ), payment_evidence AS MATERIALIZED (
        SELECT p.id, p.invoice_id, p.amount, p.status, p.processor_fee, p.invoice_status,
            p.photographer_id = p.invoice_owner AS invoice_owned,
            p.invoice_owner <> p.photographer_id OR p.client_owner <> p.photographer_id AS owner_mismatch,
            COALESCE(r.returned_all, 0) AS returned_all,
            COALESCE(r.returned_owner, 0) AS returned_owner
        FROM payment_context p LEFT JOIN refund_by_payment r ON r.payment_id = p.id
    ), cash_by_invoice AS (
        -- The old owner-key join admitted only the invoice owner's evidence.
        SELECT invoice_id, SUM(amount) FILTER (WHERE status = 'completed') AS cash,
            SUM(returned_owner) AS returned
        FROM payment_evidence WHERE invoice_owned GROUP BY invoice_id
    ), credit_context AS (
        SELECT c.id, c.invoice_id, c.photographer_id, c.status,
            c.original_amount, c.remaining_amount, c.amount,
            i.currency AS invoice_currency, i.status AS invoice_status,
            i.photographer_id AS invoice_owner, i.client_owner,
            CASE WHEN c.status = 'void' THEN 0
                 WHEN c.original_amount > 0 THEN c.original_amount - c.remaining_amount
                 WHEN c.status = 'applied' THEN c.amount ELSE 0 END AS consumed
        FROM {credit} c JOIN invoice_context i ON i.id = c.invoice_id
    ), applications AS (
        -- Currency is a non-null CharField. Every application matches the
        -- invoice currency iff both extrema match it (empty groups are absent).
        SELECT credit_id, SUM(amount) AS observed,
            MIN(currency) AS min_currency, MAX(currency) AS max_currency
        FROM {application} GROUP BY credit_id
    ), credit_evidence AS MATERIALIZED (
        SELECT c.id, c.invoice_id, c.consumed,
            c.photographer_id = c.invoice_owner AS invoice_owned,
            c.invoice_owner <> c.photographer_id OR c.client_owner <> c.photographer_id AS owner_mismatch,
            c.consumed <> COALESCE(a.observed, 0)
                OR (c.original_amount > 0 AND c.original_amount <> c.amount)
                OR (c.status = 'draft' AND c.original_amount = 0)
                OR (c.status = 'applied' AND c.remaining_amount > 0)
                OR (c.status = 'draft' AND c.original_amount > 0 AND c.remaining_amount = 0)
                OR COALESCE(a.min_currency <> c.invoice_currency OR a.max_currency <> c.invoice_currency, FALSE)
                OR c.status NOT IN ('draft', 'applied', 'void') AS evidence_mismatch,
            c.invoice_status NOT IN ('sent', 'partially_paid', 'paid') AND c.status <> 'void'
                AND (c.status = 'applied' OR c.remaining_amount < c.original_amount) AS consumed_on_nonissued
        FROM credit_context c LEFT JOIN applications a ON a.credit_id = c.id
    ), credit_by_invoice AS (
        SELECT invoice_id, SUM(consumed) AS consumed
        FROM credit_evidence WHERE invoice_owned GROUP BY invoice_id
    ), invoice_evidence AS MATERIALIZED (
        SELECT i.id, i.currency, i.status, i.due_date, i.total, i.amount_paid,
            COALESCE(p.cash, 0) AS cash, COALESCE(p.returned, 0) AS returned,
            COALESCE(c.consumed, 0) AS consumed,
            GREATEST(0, i.total - i.amount_paid - COALESCE(c.consumed, 0)) AS balance
        FROM invoice_context i
        LEFT JOIN cash_by_invoice p ON p.invoice_id = i.id
        LEFT JOIN credit_by_invoice c ON c.invoice_id = i.id
        WHERE i.status IN ('sent', 'partially_paid', 'paid')
    ), findings AS (
        {findings_sql}
    ), ranked AS (
        SELECT check_id, id, ROW_NUMBER() OVER (PARTITION BY check_id ORDER BY id) AS rn
        FROM findings
    ), counts AS (
        SELECT check_id, COUNT(*) AS n,
            ARRAY_AGG(id::bigint ORDER BY id) FILTER (WHERE %s AND rn <= 10) AS sample
        FROM ranked GROUP BY check_id
    ), due AS (SELECT %s::date AS today{period_columns})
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
    {flow_sql}
    """
    counts = {label: (0, []) for label in CHECK_LABELS}
    grouped = []
    flows = {}
    flow_counts = {"received": "payment_count", "refunded": "refund_count", "applied": "application_count"}
    params = (sorted(SUPPORTED_CURRENCIES), samples, today)
    if flow_period is not None:
        params += tuple(flow_period)
    for kind, key, n, ids, *amounts in _execute_projection(sql, params):
        if kind == "check":
            counts[CHECK_LABELS[int(key)]] = (n, ids or [])
        elif kind == "balance":
            grouped.append(dict(zip(BALANCE_FIELDS, (key, n, *amounts))))
        else:
            row = flows.setdefault(key, {"currency": key})
            row[kind], row[flow_counts[kind]] = amounts[0], n
    result = counts, sorted(grouped, key=lambda row: row["currency"])
    return (*result, [flows[k] for k in sorted(flows)]) if flow_period is not None else result
