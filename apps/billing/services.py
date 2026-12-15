from dataclasses import dataclass

from django.db import transaction

from .models import Plan, PlanAllowance, Subscription, SubscriptionLifecycleEvent, SubscriptionCommercialTerms


class PlanUnavailableError(ValueError):
    """Raised when a customer attempts to select a plan that is not launch-enabled."""


class PlanConfigurationError(RuntimeError):
    """Raised when required billing catalog configuration is missing."""


@dataclass(frozen=True)
class AllowanceValue:
    key: str
    limit_type: str
    value: int | None
    unit: str

    @property
    def is_unlimited(self):
        return self.limit_type == PlanAllowance.LimitType.UNLIMITED

    @property
    def is_custom(self):
        return self.limit_type == PlanAllowance.LimitType.CUSTOM


def get_plan(code):
    try:
        return Plan.objects.get(code=code, is_active=True)
    except Plan.DoesNotExist as exc:
        raise PlanConfigurationError(f"Active billing plan '{code}' is not configured.") from exc


def get_default_plan():
    return get_plan("free")


def is_provider_managed(subscription):
    return bool(subscription.provider != Subscription.Provider.NONE or
                subscription.provider_customer_id or subscription.provider_subscription_id)


def customer_can_select(plan):
    # Launch safety: a catalog flag alone cannot activate paid access.
    # Future checkout must have its own verified provider-backed workflow.
    return plan.is_active and plan.customer_selectable and plan.code == "free"


def _state(subscription):
    return {
        "plan": subscription.plan.code,
        "status": subscription.status,
        "interval": subscription.billing_interval,
        "provider": subscription.provider,
        "cancel_at_period_end": subscription.cancel_at_period_end,
        "period_start": subscription.current_period_start.isoformat() if subscription.current_period_start else None,
        "period_end": subscription.current_period_end.isoformat() if subscription.current_period_end else None,
        "ended_at": subscription.ended_at.isoformat() if subscription.ended_at else None,
    }


def _record_transition(subscription, before, source, approval_reference=""):
    after = _state(subscription)
    if before != after:
        SubscriptionLifecycleEvent.objects.create(subscription=subscription, source=source,
            previous_state=before, current_state=after, approval_reference=approval_reference)


def ensure_subscription(photographer):
    """Return the authoritative workspace subscription or provision Free.

    Query the subscription table directly rather than relying on Django's
    reverse one-to-one cache so entitlement and allowance checks always use the
    latest server-side plan assignment.
    """
    subscription = (
        Subscription.objects.select_related("plan")
        .filter(photographer=photographer)
        .first()
    )
    if subscription is not None:
        return subscription

    free_plan = get_default_plan()
    with transaction.atomic():
        subscription, created = Subscription.objects.get_or_create(
            photographer=photographer,
            defaults={
                "plan": free_plan,
                "status": Subscription.Status.ACTIVE,
                "billing_interval": Subscription.BillingInterval.FREE,
                "provider": Subscription.Provider.NONE,
            },
        )
        if created:
            _record_transition(subscription, {}, "provision")
        return Subscription.objects.select_related("plan").get(pk=subscription.pk)


def select_plan(photographer, plan_code, *, enforce_customer_selectable=True, approval_reference=""):
    """Assign a configured plan using a locked subscription row.

    Customer-initiated changes must respect ``customer_selectable``. This keeps
    Pro, Studio, and Enterprise configured but unavailable until explicitly
    enabled later. Internal/admin workflows may opt out when a future managed
    migration or sales-assisted Enterprise flow needs to assign a plan.
    """
    with transaction.atomic():
        plan = Plan.objects.select_for_update().get(code=plan_code, is_active=True)
        if enforce_customer_selectable and not customer_can_select(plan):
            raise PlanUnavailableError(f"The {plan.name} plan is not available for selection yet.")

        if enforce_customer_selectable and approval_reference:
            raise PlanUnavailableError("Customer selections cannot carry approval references.")
        # Provisioning is idempotent on the one-to-one constraint. Lock the
        # existing row without a nullable join, then recheck provider ownership.
        ensure_subscription(photographer)
        subscription = Subscription.objects.select_for_update().get(photographer=photographer)
        if is_provider_managed(subscription):
            raise PlanUnavailableError("Provider-managed subscriptions require a dedicated billing workflow.")
        # Do not allow a legacy plan write to silently invalidate approved
        # commercial arrangements. The commercial executor creates the
        # approved zero-price version in this same transaction first.
        current_terms = subscription.commercial_terms.filter(status__in=("active", "pending_payment"))
        if current_terms.exists() and not (not enforce_customer_selectable and approval_reference and
                current_terms.filter(status="active", plan=plan, approval_reference=approval_reference,
                                     agreed_amount_cents=0).exists()):
            raise PlanUnavailableError("This workspace has managed commercial terms; use the governed billing workflow.")
        before = _state(subscription)
        subscription.plan = plan
        subscription.status = Subscription.Status.ACTIVE
        subscription.provider = Subscription.Provider.NONE
        subscription.provider_customer_id = ""
        subscription.provider_subscription_id = ""
        subscription.current_period_start = None
        subscription.current_period_end = None
        subscription.cancel_at_period_end = False
        subscription.ended_at = None
        subscription.billing_interval = (
            Subscription.BillingInterval.FREE if plan.code == "free" else Subscription.BillingInterval.CUSTOM
        )
        if before != _state(subscription):
            subscription.save()
            source = "customer" if enforce_customer_selectable else ("approval" if approval_reference else "managed")
            _record_transition(subscription, before, source, approval_reference)
        return subscription


def has_entitlement(photographer, code):
    subscription = ensure_subscription(photographer)
    return subscription.plan.entitlements.filter(code=code, enabled=True).exists()


def get_allowance(photographer, key):
    return get_subscription_allowance(ensure_subscription(photographer), key)


def get_subscription_allowance(subscription, key):
    """Resolve a display allowance from an already loaded subscription.

    Callers doing authoritative entitlement checks still use get_allowance.
    Do not cache the subscription across requests or use this for mutations.
    """
    try:
        allowance = subscription.plan.allowances.get(key=key)
    except PlanAllowance.DoesNotExist as exc:
        raise PlanConfigurationError(
            f"Allowance '{key}' is not configured for plan '{subscription.plan.code}'."
        ) from exc
    return AllowanceValue(
        key=allowance.key,
        limit_type=allowance.limit_type,
        value=allowance.value,
        unit=allowance.unit,
    )
