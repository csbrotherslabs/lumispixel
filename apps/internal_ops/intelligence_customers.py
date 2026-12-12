"""Read-only customer and subscription calculations. No request-time provisioning."""
from django.db.models import Count, Q

from apps.accounts.models import User, PhotographerProfile
from apps.billing.models import Subscription
from .customer_views import _customer_queryset
from .intelligence_contracts import Reading, authorize, require_elapsed_period


def _customer_readings(period):
    population = _customer_queryset().order_by()
    photographer = Q(photographer_profile__isnull=False)
    client = Q(client_profile__isnull=False)
    eligible = Q(is_active=True, account_status__in=(
        User.AccountStatus.ACTIVE, User.AccountStatus.PENDING_EMAIL_VERIFICATION,
        User.AccountStatus.RESTRICTED))
    data = population.aggregate(
        registered=Count("pk"),
        enabled=Count("pk", filter=eligible),
        registrations=Count("pk", filter=Q(date_joined__gte=period.start, date_joined__lt=period.end)),
        photographers=Count("pk", filter=photographer),
        clients=Count("pk", filter=client),
        overlap=Count("pk", filter=photographer & client),
        new_photographers=Count("pk", filter=Q(photographer_profile__created_at__gte=period.start,
                                                photographer_profile__created_at__lt=period.end)),
        new_clients=Count("pk", filter=Q(client_profile__created_at__gte=period.start,
                                         client_profile__created_at__lt=period.end)),
        studio_classified=Count("pk", filter=Q(photographer_profile__business_type=PhotographerProfile.BusinessType.STUDIO)),
    )
    return tuple(Reading("customer." + key, value) for key, value in data.items())


def customer_readings(user, period):
    authorize(user, "customer.registered")
    return _customer_readings(require_elapsed_period(period))


def _subscription_readings():
    rows = Subscription.objects.order_by()
    active = Q(status=Subscription.Status.ACTIVE)
    totals = rows.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=active),
        past_due=Count("pk", filter=Q(status=Subscription.Status.PAST_DUE)),
        free_interval=Count("pk", filter=active & Q(billing_interval=Subscription.BillingInterval.FREE)),
    )
    result = [Reading("subscription." + key, value) for key, value in totals.items()]
    plans = [Reading("subscription.active_by_plan", row["n"], "plan:" + str(row["plan_id"]))
             for row in rows.filter(active).values("plan_id").annotate(n=Count("pk"))]
    if sum(v.value for v in plans) != totals["active"]:
        result.append(Reading("subscription.active_by_plan", None, status="unavailable"))
    else:
        result.extend(plans or [Reading("subscription.active_by_plan", 0)])
    providers = []
    for row in rows.values("provider", "status").annotate(n=Count("pk")):
        if row["provider"] not in Subscription.Provider.values or row["status"] not in Subscription.Status.values:
            # Do not publish unrecognized dimension values.
            providers = [Reading("subscription.by_provider_status", None, status="unavailable")]
            break
        providers.append(Reading("subscription.by_provider_status", row["n"], row["provider"] + ":" + row["status"]))
    if all(v.status == "measured" for v in providers) and sum(v.value for v in providers) != totals["total"]:
        providers = [Reading("subscription.by_provider_status", None, status="unavailable")]
    result.extend(providers or [Reading("subscription.by_provider_status", 0)])
    return tuple(result)


def subscription_readings(user):
    authorize(user, "subscription.total")
    return _subscription_readings()
