"""Bounded snapshot-only financial projections, no source aggregation on GET."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.utils import timezone
from apps.billing.models import Plan
from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from .access import Capability, fresh_capability_actor
from .intelligence_contracts import REGISTRY, Period, growth_percent
from .intelligence_history import load_financial_history
from .intelligence_snapshots import _current_day

PLATFORM_STOCK = ("subscription.total", "subscription.active", "subscription.past_due",
    "subscription.free_interval", "subscription.provider_managed", "subscription.provider_none_with_refs",
    "subscription.provider_missing_refs", "subscription.duplicate_provider_refs", "subscription.invalid_provider",
    "subscription.invalid_period", "subscription.cancel_scheduled", "subscription.without_lifecycle",
    "subscription.lifecycle_drift", "subscription.checkout_flags", "subscription.mrr", "subscription.arr",
    "subscription.provider_health")
PLATFORM_FLOW = ("subscription.provisioned", "subscription.plan_changes", "subscription.active_entries",
    "subscription.active_exits", "subscription.invalid_events", "subscription.collections",
    "subscription.paid_retention", "subscription.paid_churn")
RECONCILIATION = ("finance_reconciliation.failed_checks", "finance_reconciliation.findings",
    "finance_reconciliation.email_uncertain", "finance_reconciliation.email_failed", "finance_reconciliation.missing_invoice_email")
PHOTO_STOCK = ("finance.issued_invoices", "finance.outstanding", "finance.overdue_value",
    "finance.upcoming_value", "finance.undated_value", "finance.overdue", "finance.upcoming", "finance.undated")
PHOTO_FLOW = ("finance.completed_payments", "finance.gross_payments", "finance.completed_refunds",
    "finance.refund_volume", "finance.credit_applications", "finance.applied_credits")


def net_cash_point(gross, refund):
    """Recorded cash less refunds, only with paired, same-capture evidence."""
    if (not gross or not refund or gross["value"] is None or refund["value"] is None
            or gross["run_id"] is None or gross["run_id"] != refund["run_id"]):
        return {"value": None, "status": "unavailable", "calculated_at": None, "run_id": None}
    return {"value": gross["value"] - refund["value"],
            "status": "measured" if gross["status"] == refund["status"] == "measured" else "stale",
            "calculated_at": min(gross["calculated_at"], refund["calculated_at"]), "run_id": gross["run_id"]}


def history_report(user, domain, requested_days="30", requested_currency="USD"):
    if domain not in ("platform", "photographer"):
        raise PermissionDenied
    platform = domain == "platform"
    actor = fresh_capability_actor(user, Capability.FINANCE_PLATFORM_READ if platform else Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ)
    # Preserve the existing IW5 superuser-only monetary/history grant.
    money_access = not platform and actor.is_superuser
    n = int(requested_days) if requested_days in ("7", "30", "90") else 30
    currency = requested_currency if requested_currency in SUPPORTED_CURRENCIES else "USD"
    today = _current_day(timezone.now())
    complete = tuple(Period(today.start-timedelta(days=i), today.start-timedelta(days=i-1))
                     for i in range(n, 0, -1))
    stocks = PLATFORM_STOCK if platform else RECONCILIATION + (PHOTO_STOCK if money_access else ())
    flows = PLATFORM_FLOW if platform else PHOTO_FLOW if money_access else ()
    columns = (("subscription.active", "subscription.provisioned", "subscription.plan_changes",
        "subscription.active_entries", "subscription.active_exits", "subscription.lifecycle_drift") if platform else
        (("finance.outstanding", "finance.gross_payments", "finance.refund_volume", "finance.applied_credits",
            "net_cash", "finance_reconciliation.failed_checks") if money_access else RECONCILIATION))
    keys = tuple(dict.fromkeys(stocks + flows + (("subscription.active_by_plan",) if platform else ())))
    rows = load_financial_history(actor, keys, complete + (today,), currency)
    def dimension(key):
        return currency if REGISTRY[key].unit == "currency" and not platform else ""
    def point(key, bucket):
        row = rows.get((key, bucket.start, dimension(key)))
        # Stale observations are retained but not used for comparisons.
        return row if row else {"value": None, "status": "unavailable", "calculated_at": None, "run_id": None}
    def net_point(bucket):
        return net_cash_point(point("finance.gross_payments", bucket), point("finance.refund_volume", bucket))
    def display(key, value):
        if value is None:
            return "Unavailable"
        if key == "net_cash" or REGISTRY[key].unit == "currency":
            return f"{currency} {value:,.2f}"
        if REGISTRY[key].unit == "percent":
            return f"{value:,.1f}%"
        return f"{value:,.0f}"
    def cell(key, row):
        return {"value": row["value"], "display": display(key, row["value"]),
                "status": row["status"], "as_of": row["calculated_at"]}
    def label(key):
        return "Net recorded cash" if key == "net_cash" else REGISTRY[key].label
    current = [{**cell(key, point(key, today)), "key": key, "label": label(key),
                "definition": REGISTRY[key].description} for key in stocks]
    summaries = []
    for key in flows + (("net_cash",) if money_access else ()):
        points = [net_point(bucket) if key == "net_cash" else point(key, bucket) for bucket in complete]
        known = [r for r in points if r["value"] is not None]
        # Only additive nonnegative registry flows or derived signed cash;
        # never add percentages, stocks, or missing currency slices.
        additive = key == "net_cash" or REGISTRY[key].unit in ("count", "currency")
        value = sum(r["value"] for r in known) if additive and len(known) == n else None
        status = ("stale" if any(r["status"] != "measured" for r in known) else "measured") if value is not None else "unavailable"
        summaries.append({"key": key, "label": label(key), "display": display(key, value), "value": value,
            "status": status, "coverage": len(known), "expected": n,
            "definition": "Gross recorded cash less recorded refunds from the same observation; not accounting profit."
                if key == "net_cash" else REGISTRY[key].description})
    daily = [{"date": bucket.start.date(), "cells": [cell(key, net_point(bucket) if key == "net_cash" else point(key, bucket))
        for key in columns]} for bucket in reversed(complete)]
    distribution = []
    growth = None
    if platform:
        plan_rows = [(dim, row) for (key, start, dim), row in rows.items()
                     if key == "subscription.active_by_plan" and start == today.start and row["value"] is not None]
        ids = [int(dim.split(":")[1]) for dim, _ in plan_rows if dim]
        names = dict(Plan.objects.filter(pk__in=ids).values_list("pk", "name"))
        for dim, row in sorted(plan_rows):
            name = names.get(int(dim.split(":")[1]), dim) if dim else "No active subscriptions"
            distribution.append({"label": name, **cell("subscription.active_by_plan", row)})
        a, b = point("subscription.active", today), point("subscription.active", complete[0])
        if a["status"] == b["status"] == "measured":
            change = growth_percent(a["value"], b["value"])
            growth = {"change": a["value"] - b["value"], "percent": f"{change:+.1f}%" if change is not None else "Unavailable"}
    return {"platform": platform, "title": "Subscription Intelligence & Provider Readiness" if platform else "Photographer Financial Intelligence",
        "days": n, "periods": (7, 30, 90), "currency": currency, "currencies": sorted(SUPPORTED_CURRENCIES),
        "money_access": money_access, "current": current, "summaries": summaries, "daily": daily,
        "headers": [label(key) for key in columns], "distribution": distribution, "growth": growth,
        "today": today.start.date(), "start": complete[0].start.date(), "end": complete[-1].start.date(),
        "has_observations": any(row["value"] is not None for row in rows.values())}

