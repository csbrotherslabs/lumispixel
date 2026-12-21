"""Conservative presentation gate for linked activation and retention counts.

This is not a release authorization or proof of anonymity. Raw canonical
snapshots stay unchanged for authorized reconciliation in isolated tests.
"""
from datetime import timedelta
from decimal import Decimal

from .intelligence_contracts import Period

COHORT_MINIMUM = 10
FAMILIES = (
    ("growth.activation_rate", "growth.activated_workspaces", "growth.activation_cohort_size"),
    ("growth.activity_retention_rate", "growth.retained_workspaces", "growth.retention_cohort_size"),
)
COHORT_FAMILY = {key: family for family in FAMILIES for key in family}


def cohort_summary(key, daily, exact, starts):
    """Use complete paired daily evidence; never bypass a small day with an exact total."""
    rate, num, den = COHORT_FAMILY[key]

    def pair(rows, start):
        a, b = rows.get((num, start, "")), rows.get((den, start, ""))
        if not a or not b or a["value"] is None or b["value"] is None:
            return None
        if a["run_id"] is None or a["run_id"] != b["run_id"] or not 0 <= a["value"] <= b["value"]:
            return None
        if a["status"] != "measured" or b["status"] != "measured":
            return None
        return a, b

    pairs = [p for start in starts if (p := pair(daily, start)) is not None]
    whole = pair(exact, starts[0])
    if any(b["value"] < COHORT_MINIMUM for a, b in pairs) or (
            whole and whole[1]["value"] < COHORT_MINIMUM):
        return None, "suppressed", len(pairs), len(starts), None
    if len(pairs) != len(starts):
        return None, "unavailable", len(pairs), len(starts), None
    numerator = sum(a["value"] for a, b in pairs)
    denominator = sum(b["value"] for a, b in pairs)
    if whole and (whole[0]["value"], whole[1]["value"]) != (numerator, denominator):
        return None, "unavailable", len(pairs), len(starts), None
    value = numerator if key == num else denominator if key == den else (
        Decimal(numerator) * 100 / denominator).quantize(Decimal(".000001"))
    observed = min(r["calculated_at"] for p in pairs for r in p)
    return value, "measured", len(pairs), len(starts), observed


def target_cohort_value(actor, key, period):
    """Target progress must not re-expose a suppressed cohort via exact snapshots."""
    from .intelligence_history import load_bounded_history

    days = tuple(Period(period.start + timedelta(days=i), period.start + timedelta(days=i+1))
                 for i in range((period.end-period.start).days))
    family = COHORT_FAMILY[key]
    daily = load_bounded_history(actor, family, days)
    exact = load_bounded_history(actor, family, (period,))
    return cohort_summary(key, daily, exact, [d.start for d in days])[0]
