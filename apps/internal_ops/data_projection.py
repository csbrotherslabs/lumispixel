"""Read-only, purpose-specific operational display records.

Identifiers are correlation keys, not authorization credentials. Do not
serialize ORM objects, arbitrary worker messages, or customer contact fields
into AI/storage display rows.
"""
from django.utils import timezone

from apps.billing.models import AIUsagePeriod


def workspace_label(pk):
    return f"Workspace {pk}"


def read_ai_balances(photographer_ids, *, now=None):
    """One bounded read of current periods, including their account balances."""
    ids = list(photographer_ids)
    if not ids:
        return {}
    now = now or timezone.now()
    periods = AIUsagePeriod.objects.filter(account__photographer_id__in=ids,
        starts_at__lte=now, ends_at__gt=now).select_related("account").order_by("-starts_at", "-pk")
    balances = {}
    for period in periods:
        # Preserve the latest active period if legacy periods overlap.
        key = period.account.photographer_id
        if key in balances:
            continue
        balances[key] = {
            "included_allowance": period.included_allowance,
            "included_consumed": period.included_consumed,
            "included_reserved": period.included_reserved,
            "included_remaining": period.included_remaining,
            "purchased_available": max(period.account.purchased_balance - period.purchased_reserved, 0),
            "allowance_limit_type": period.allowance_limit_type,
            "period_ends_at": period.ends_at,
        }
    return balances


def read_ai_balance(photographer_id):
    """Existing persisted usage only; missing data is unknown, not zero."""
    return read_ai_balances([photographer_id]).get(photographer_id)


def job_display(row):
    from apps.ai_engine.models import AIJob
    return {"workspace": workspace_label(row["photographer_id"]),
            "gallery_id": row["gallery_id"], "task": dict(AIJob.TaskType.choices).get(row["task_type"], "Unknown"),
            "status": row["status"], "status_label": dict(AIJob.Status.choices).get(row["status"], "Unknown"),
            "attempts": row["attempts"], "queued_at": row["queued_at"],
            "error_label": "Processing failed — see authorized diagnostics" if row["status"] == AIJob.Status.FAILED else "—"}


def ledger_display(row):
    from apps.billing.models import AIUsageTransaction
    return {"workspace": workspace_label(row["account__photographer_id"]),
            "kind": dict(AIUsageTransaction.Kind.choices).get(row["kind"], "Unknown"),
            "included_units": row["included_units"], "purchased_units": row["purchased_units"],
            "operation": row["operation__name"], "transaction_id": row["pk"], "created_at": row["created_at"]}
