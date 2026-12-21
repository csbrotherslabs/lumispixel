"""Read-only credit diagnostics; scoped ledger evidence never repairs balances."""
from datetime import timedelta
from django.db.models import Count, F, Q, Sum
from django.http import Http404
from django.utils import timezone
from apps.billing.models import AIUsageAccount, AIUsagePeriod, AIUsageTransaction
from .approval_permissions import visible_approvals
from .data_projection import workspace_label
from .models import ApprovalRequest
from .pagination import window

K = AIUsageTransaction.Kind
KINDS = tuple(K.choices)


def consistent_ledger(qs):
    return qs.filter(Q(period__isnull=True) | Q(period__account_id=F("account_id"))).filter(
        Q(related_transaction__isnull=True) | Q(related_transaction__account_id=F("account_id")))


def _totals(qs):
    return {row["kind"]: row for row in qs.order_by().values("kind").annotate(
        included=Sum("included_units"), purchased=Sum("purchased_units"), events=Count("pk"))}


def _units(totals, kind, field):
    return totals.get(kind, {}).get(field, 0) or 0


def ledger_summary(request, qs):
    days = request.GET.get("days", "30")
    kind = request.GET.get("kind", "")
    if days not in ("7", "30", "90") or kind not in ("", *K.values):
        raise Http404("Unknown ledger filter")
    now = timezone.now()
    qs = qs.filter(created_at__gte=now-timedelta(days=int(days)), created_at__lte=now)
    totals = _totals(qs)
    return {"ledger_days": days, "ledger_kind": kind, "ledger_kinds": KINDS,
        "ledger_totals": [{"label": label, "included": _units(totals, key, "included"),
            "purchased": _units(totals, key, "purchased"), "events": _units(totals, key, "events")}
            for key, label in KINDS],
        "filtered_ledger": qs.filter(kind=kind) if kind else qs}


def _invalid_links(qs):
    # Parent type, period and operation must agree; grants have no processing parent.
    follow = Q(kind__in=[K.SETTLE, K.RELEASE, K.REVERSE])
    valid_parent = (Q(kind__in=[K.SETTLE, K.RELEASE], related_transaction__kind=K.RESERVE)
                    | Q(kind=K.REVERSE, related_transaction__kind=K.SETTLE))
    return qs.filter(
        (Q(period__isnull=False) & ~Q(period__account_id=F("account_id")))
        | (Q(related_transaction__isnull=False) & ~Q(related_transaction__account_id=F("account_id")))
        | (follow & (Q(period__isnull=True) | Q(operation__isnull=True) | Q(related_transaction__isnull=True)
            | Q(related_transaction__period__isnull=True) | Q(related_transaction__operation__isnull=True)
            | ~valid_parent | ~Q(related_transaction__period_id=F("period_id"))
            | ~Q(related_transaction__operation_id=F("operation_id"))))
        | (Q(kind=K.RESERVE) & (Q(period__isnull=True) | Q(operation__isnull=True) | Q(related_transaction__isnull=False)))
        | (Q(kind=K.PURCHASE_GRANT) & (Q(period__isnull=False) | Q(operation__isnull=False)
            | Q(related_transaction__isnull=False) | Q(included_units__gt=0)))
    )


def reconciliation_context(request):
    # Explicit account selection limits full-history ledger work to one workspace.
    raw = request.GET.get("workspace", "").strip()
    if not raw:
        from apps.accounts.models import PhotographerProfile
        rows, nav = window(request, PhotographerProfile.objects.values("pk"), ("pk",), key="cursor_reconcile")
        return {"reconcile_workspaces": [{"id": row["pk"], "label": workspace_label(row["pk"])} for row in rows],
                "reconcile_nav": nav}
    if not raw.isascii() or not raw.isdigit() or len(raw)>18 or int(raw)<1:
        raise Http404("Unknown workspace")
    from apps.accounts.models import PhotographerProfile
    if not PhotographerProfile.objects.filter(pk=int(raw)).exists():
        raise Http404("Unknown workspace")
    account = AIUsageAccount.objects.filter(photographer_id=int(raw)).values("pk", "purchased_balance").first()
    base = {"reconcile_workspace": int(raw), "reconcile_account": account}
    if account is None:
        return base
    qs = AIUsageTransaction.objects.filter(account_id=account["pk"])
    totals = _totals(qs)
    bad = _invalid_links(qs).count()
    bad_reversals = qs.filter(kind=K.REVERSE).filter(~Q(included_units=F("related_transaction__included_units")) | ~Q(purchased_units=F("related_transaction__purchased_units"))).count()
    duplicate_reversals = qs.filter(kind=K.SETTLE).annotate(reversals=Count("follow_up_transactions", filter=Q(follow_up_transactions__kind=K.REVERSE))).filter(reversals__gt=1).count()
    roots = qs.filter(kind=K.RESERVE).annotate(
        resolved_i=Sum("follow_up_transactions__included_units", filter=Q(follow_up_transactions__kind__in=[K.SETTLE,K.RELEASE])),
        resolved_p=Sum("follow_up_transactions__purchased_units", filter=Q(follow_up_transactions__kind__in=[K.SETTLE,K.RELEASE])))
    overresolved = roots.filter(Q(resolved_i__gt=F("included_units")) | Q(resolved_p__gt=F("purchased_units"))).count()
    unreliable = bool(bad or bad_reversals or duplicate_reversals or overresolved)
    holds = AIUsagePeriod.objects.filter(account_id=account["pk"]).aggregate(total=Sum("purchased_reserved"))["total"] or 0
    expected = (_units(totals, K.PURCHASE_GRANT, "purchased") - _units(totals, K.SETTLE, "purchased")
                + _units(totals, K.REVERSE, "purchased"))
    ambiguous = bool(_units(totals, K.ADJUSTMENT, "events") or set(totals).difference(K.values))
    account.update(reserved=holds, available=max(account["purchased_balance"]-holds, 0),
        expected=None if ambiguous or unreliable else expected, invalid_links=bad,
        bad_reversals=bad_reversals, duplicate_reversals=duplicate_reversals,
        ambiguous_adjustments=ambiguous, overhang=max(holds-account["purchased_balance"],0))
    account["difference"] = None if account["expected"] is None else account["purchased_balance"]-expected
    periods, nav = window(request, AIUsagePeriod.objects.filter(account_id=account["pk"]).values(
        "pk","starts_at","ends_at","included_allowance","allowance_limit_type","included_consumed","included_reserved","purchased_reserved"),
        ("-starts_at","-pk"), key="cursor_period")
    by_period = {}
    for row in qs.filter(period_id__in=[p["pk"] for p in periods]).order_by().values("period_id","kind").annotate(
        included=Sum("included_units"), purchased=Sum("purchased_units"), events=Count("pk")):
        by_period.setdefault(row["period_id"], {})[row["kind"]] = row
    for p in periods:
        t = by_period.get(p["pk"], {})
        p["expected_included"] = _units(t,K.RESERVE,"included")-_units(t,K.SETTLE,"included")-_units(t,K.RELEASE,"included")
        p["expected_purchased"] = _units(t,K.RESERVE,"purchased")-_units(t,K.SETTLE,"purchased")-_units(t,K.RELEASE,"purchased")
        p["expected_consumed"] = _units(t,K.SETTLE,"included")-_units(t,K.REVERSE,"included")
        p["status"] = ("Review — ambiguous evidence" if unreliable or _units(t,K.ADJUSTMENT,"events") else
            "Matches" if (p["expected_included"],p["expected_purchased"],p["expected_consumed"]) ==
                (p["included_reserved"],p["purchased_reserved"],p["included_consumed"]) else "Review — mismatch")
    base.update(reconcile_periods=periods, period_nav=nav, overresolved=overresolved)
    return base


def approval_context(request):
    qs = visible_approvals(request.user).filter(kind=ApprovalRequest.Kind.AI_CREDITS, target_type="photographer_profile")
    status = request.GET.get("approval_status", "")
    # Request directory search filters workspaces, not approval identities.
    q = request.GET.get("q", "").strip()[:160]
    if q:
        qs = qs.filter(target_id__icontains=q)
    if status not in ("", *ApprovalRequest.Status.values):
        raise Http404("Unknown approval filter")
    if status:
        qs = qs.filter(status=status)
    rows, nav = window(request, qs.values("pk","reference","target_id","status","risk_level","created_at","proposed_changes"),
        ("-created_at","-pk"), key="cursor_approval")
    return {"credit_approvals": [{"reference": r["reference"],"workspace": r["target_id"],
        "status": dict(ApprovalRequest.Status.choices).get(r["status"],"Unknown"),
        "risk": dict(ApprovalRequest.Risk.choices).get(r["risk_level"],"Unknown"),
        "units": r["proposed_changes"].get("purchased_units") if isinstance(r["proposed_changes"],dict) and
            type(r["proposed_changes"].get("purchased_units")) is int else None,"created":r["created_at"]} for r in rows],
        "approval_nav": nav, "approval_status": status, "approval_statuses": ApprovalRequest.Status.choices}
