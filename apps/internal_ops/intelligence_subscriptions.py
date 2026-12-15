"""Local subscription evidence, not provider settlement or complete history."""
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery
from django.db.models.fields.json import KeyTextTransform
from apps.billing.models import Plan, PlanPrice, Subscription, SubscriptionLifecycleEvent
from .intelligence_contracts import Reading, authorize, require_elapsed_period


def _subscription_intelligence(period):
    rows = Subscription.objects.order_by()
    none = Q(provider=Subscription.Provider.NONE)
    refs = ~Q(provider_customer_id="") | ~Q(provider_subscription_id="")
    duplicate = rows.exclude(provider_subscription_id="").filter(provider=OuterRef("provider"),
        provider_subscription_id=OuterRef("provider_subscription_id")).exclude(pk=OuterRef("pk"))
    latest = SubscriptionLifecycleEvent.objects.filter(subscription_id=OuterRef("pk")).order_by("-created_at", "-pk")
    annotated = rows.annotate(has_duplicate=Exists(duplicate), has_event=Exists(latest))
    # Compare only stable fields represented in local lifecycle events.
    for name, field in (("plan", "plan"), ("status", "status"), ("interval", "interval"),
                        ("provider", "provider"), ("cancel", "cancel_at_period_end")):
        annotated = annotated.annotate(**{"event_"+name: Subquery(
            latest.annotate(v=KeyTextTransform(field, "current_state")).values("v")[:1])})
    same = Q(event_plan=F("plan__code"), event_status=F("status"), event_interval=F("billing_interval"),
        event_provider=F("provider")) & (Q(cancel_at_period_end=True, event_cancel="true") |
                                        Q(cancel_at_period_end=False, event_cancel="false"))
    # SQLite renders JSON boolean text as true/false too. Null/missing fields are
    # explicitly included, rather than relying on SQL three-valued negation.
    missing = Q(event_plan__isnull=True) | Q(event_status__isnull=True) | Q(event_interval__isnull=True) | Q(event_provider__isnull=True) | Q(event_cancel__isnull=True)
    data = annotated.aggregate(
        provider_managed=Count("pk", filter=~none | refs),
        provider_none_with_refs=Count("pk", filter=none & refs),
        provider_missing_refs=Count("pk", filter=~none & (Q(provider_customer_id="") | Q(provider_subscription_id=""))),
        duplicate_provider_refs=Count("pk", filter=Q(has_duplicate=True)),
        invalid_provider=Count("pk", filter=~Q(provider__in=Subscription.Provider.values)),
        invalid_period=Count("pk", filter=Q(current_period_start__isnull=False, current_period_end__isnull=False,
            current_period_end__lte=F("current_period_start"))),
        cancel_scheduled=Count("pk", filter=Q(cancel_at_period_end=True)),
        without_lifecycle=Count("pk", filter=Q(has_event=False)),
        lifecycle_drift=Count("pk", filter=Q(has_event=True) & (missing | ~same)),
    )
    data["checkout_flags"] = PlanPrice.objects.filter(is_active=True, checkout_enabled=True).exclude(plan__code="free").count()
    result = [Reading("subscription."+key, value) for key, value in data.items()]
    events = SubscriptionLifecycleEvent.objects.filter(created_at__gte=period.start, created_at__lt=period.end)
    # Validate bounded cohort payloads without exposing them. A missing or malformed
    # state suppresses event totals; no invented previous state or backfill.
    flows = dict(provisioned=0, plan_changes=0, active_exits=0, active_entries=0, invalid_events=0)
    def valid_state(state):
        return isinstance(state, dict) and isinstance(state.get("plan"), str) and bool(state["plan"]) and (
            state.get("status") in Subscription.Status.values and state.get("interval") in Subscription.BillingInterval.values
            and state.get("provider") in Subscription.Provider.values and isinstance(state.get("cancel_at_period_end"), bool))
    for source, before, after, approval in events.values_list(
            "source", "previous_state", "current_state", "approval_reference").iterator(chunk_size=1000):
        if (not valid_state(after) or source not in ("provision", "customer", "managed", "approval")
                or (source == "approval") != bool(approval)
                or (source == "provision" and (before != {} or after["plan"] != "free" or after["status"] != "active"))
                or (source != "provision" and (not valid_state(before) or before == after))):
            flows["invalid_events"] += 1
            continue
        if source == "provision":
            flows["provisioned"] += 1
            continue
        flows["plan_changes"] += int(before["plan"] != after["plan"])
        flows["active_exits"] += int(before["status"] == "active" and after["status"] != "active")
        flows["active_entries"] += int(before["status"] != "active" and after["status"] == "active")
    invalid = flows["invalid_events"]
    result.extend(Reading("subscription."+key, value if not invalid or key == "invalid_events" else None,
        status="measured" if not invalid or key == "invalid_events" else "unavailable") for key, value in flows.items())
    result.extend(Reading("subscription."+key, None, status="unavailable") for key in (
        "mrr", "arr", "collections", "paid_retention", "paid_churn", "provider_health"))
    return tuple(result)


def subscription_intelligence(user, period):
    authorize(user, "subscription.provider_managed")
    return _subscription_intelligence(require_elapsed_period(period))
