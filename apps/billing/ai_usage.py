from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime, time

from django.db import connection, transaction
from django.db.models import BigIntegerField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import (
    AIOperation,
    AIUsageAccount,
    AIUsagePeriod,
    AIUsageTransaction,
    PlanAllowance,
)
from .services import PlanConfigurationError, ensure_subscription, get_allowance


class AIUsageError(RuntimeError):
    """Base error for AI usage accounting failures."""


class AIUsageLimitExceeded(AIUsageError):
    """Raised when a reservation would exceed available AI units."""


class AIUsageReservationError(AIUsageError):
    """Raised when a reservation cannot be settled, released, or reversed."""


@dataclass(frozen=True)
class AIUsageBalance:
    included_allowance: int | None
    included_consumed: int
    included_reserved: int
    included_remaining: int | None
    purchased_balance: int
    purchased_reserved: int
    purchased_available: int
    allowance_limit_type: str
    period_starts_at: datetime
    period_ends_at: datetime


def _month_bounds(moment=None):
    moment = timezone.localtime(moment or timezone.now())
    tz = timezone.get_current_timezone()
    starts_at = timezone.make_aware(datetime.combine(moment.date().replace(day=1), time.min), tz)
    last_day = monthrange(moment.year, moment.month)[1]
    ends_at = timezone.make_aware(
        datetime.combine(moment.date().replace(day=last_day), time.max),
        tz,
    )
    return starts_at, ends_at


def get_or_create_usage_account(photographer):
    account, _ = AIUsageAccount.objects.get_or_create(photographer=photographer)
    return account


def _allowance_snapshot(photographer):
    subscription = ensure_subscription(photographer)
    allowance = get_allowance(photographer, "ai_monthly_actions")
    if allowance.is_custom:
        raise PlanConfigurationError(
            f"Plan '{subscription.plan.code}' has a custom AI allowance and requires a configured numeric or unlimited limit before AI processing."
        )
    return subscription.plan.code, allowance.limit_type, allowance.value


def get_or_create_usage_period(photographer, *, moment=None, lock=False):
    account = get_or_create_usage_account(photographer)
    return _usage_period_for_account(photographer, account, moment=moment, lock=lock)


def _usage_period_for_account(photographer, account, *, moment=None, lock=False):
    starts_at, ends_at = _month_bounds(moment)
    queryset = AIUsagePeriod.objects
    if lock:
        queryset = queryset.select_for_update()
    period = queryset.filter(account=account, starts_at=starts_at).first()
    if period is not None:
        return period

    plan_code, limit_type, allowance_value = _allowance_snapshot(photographer)
    period, _ = AIUsagePeriod.objects.get_or_create(
        account=account,
        starts_at=starts_at,
        defaults={
            "ends_at": ends_at,
            "included_allowance": allowance_value,
            "allowance_limit_type": limit_type,
            "plan_code_snapshot": plan_code,
        },
    )
    if lock:
        period = AIUsagePeriod.objects.select_for_update().get(pk=period.pk)
    return period


def get_usage_balance(photographer, *, moment=None):
    account = get_or_create_usage_account(photographer)
    period = _usage_period_for_account(photographer, account, moment=moment)
    # Read the period, account balance and all holds in the same statement after
    # provisioning; avoid mixing a pre-settlement balance with post-settlement holds.
    holds = AIUsagePeriod.objects.filter(account_id=OuterRef("account_id"), purchased_reserved__gt=0).order_by().values("account_id").annotate(total=Sum("purchased_reserved")).values("total")
    period = AIUsagePeriod.objects.select_related("account").annotate(
        all_purchased_reserved=Coalesce(Subquery(holds, output_field=BigIntegerField()), Value(0), output_field=BigIntegerField())
    ).get(pk=period.pk)
    account = period.account
    included_remaining = period.included_remaining
    purchased_reserved = period.all_purchased_reserved
    purchased_available = max(account.purchased_balance - purchased_reserved, 0)
    return AIUsageBalance(
        included_allowance=period.included_allowance,
        included_consumed=period.included_consumed,
        included_reserved=period.included_reserved,
        included_remaining=included_remaining,
        purchased_balance=account.purchased_balance,
        purchased_reserved=purchased_reserved,
        purchased_available=purchased_available,
        allowance_limit_type=period.allowance_limit_type,
        period_starts_at=period.starts_at,
        period_ends_at=period.ends_at,
    )


def outstanding_purchased(account_id):
    """Persistent credits are reserved across every allowance period."""
    return AIUsagePeriod.objects.filter(account_id=account_id, purchased_reserved__gt=0).aggregate(
        total=Sum("purchased_reserved"))["total"] or 0


def _reservation_replay(existing, photographer, operation_code, units, source_reference, moment):
    if (existing.kind != AIUsageTransaction.Kind.RESERVE
            or existing.account.photographer_id != photographer.pk
            or existing.operation_id is None or existing.operation.code != operation_code
            or existing.period_id is None or existing.period.account_id != existing.account_id
            or existing.source_reference != source_reference
            or (units is not None and existing.total_units != units)
            or (moment is not None and existing.period.starts_at != _month_bounds(moment)[0])):
        raise AIUsageReservationError("Idempotency key conflicts with an existing credit event.")
    return existing


def _resolution_replay(existing, parent_id, action, actual_units=None):
    expected = {"settle": (AIUsageTransaction.Kind.SETTLE, AIUsageTransaction.Kind.RELEASE),
                "release": (AIUsageTransaction.Kind.RELEASE,),
                "reverse": (AIUsageTransaction.Kind.REVERSE,)}[action]
    marker = (existing.metadata or {}).get("_credit_action") if isinstance(existing.metadata, dict) else None
    parent = existing.related_transaction
    parent_kind = AIUsageTransaction.Kind.SETTLE if action == "reverse" else AIUsageTransaction.Kind.RESERVE
    if (existing.kind not in expected or existing.related_transaction_id != parent_id
            or parent is None or parent.kind != parent_kind or existing.account_id != parent.account_id
            or existing.period_id != parent.period_id or existing.operation_id != parent.operation_id
            or (marker is not None and marker != action)
            or (action == "settle" and actual_units is not None and
                ((existing.kind == AIUsageTransaction.Kind.RELEASE and actual_units != 0)
                 or (existing.kind == AIUsageTransaction.Kind.SETTLE and existing.total_units != actual_units)))):
        raise AIUsageReservationError("Idempotency key conflicts with an existing credit event.")
    return existing


def _lock_parent(parent_id):
    # Same lock order as reservation and grant: account first, then event, then period.
    account_id = AIUsageTransaction.objects.values_list("account_id", flat=True).get(pk=parent_id)
    account = AIUsageAccount.objects.select_for_update().get(pk=account_id)
    parent = AIUsageTransaction.objects.select_for_update().get(pk=parent_id)
    if parent.account_id != account.pk:
        raise AIUsageReservationError("Credit event account changed.")
    return account, parent


def _checked_period(account, parent):
    period = AIUsagePeriod.objects.select_for_update().get(pk=parent.period_id)
    if period.account_id != account.pk:
        raise AIUsageReservationError("Credit event period ownership is inconsistent.")
    return period


def _get_operation(operation_code):
    try:
        return AIOperation.objects.get(code=operation_code, is_active=True)
    except AIOperation.DoesNotExist as exc:
        raise PlanConfigurationError(f"Active AI operation '{operation_code}' is not configured.") from exc


def reserve_ai_usage(
    photographer,
    operation_code,
    *,
    units=None,
    idempotency_key,
    source_reference="",
    metadata=None,
    moment=None,
):
    """Reserve AI units before external processing begins.

    Included monthly allowance is consumed first. Persistent purchased units are
    reserved only after included units are exhausted. Reusing an idempotency key
    returns the original transaction without double-reserving.
    """
    max_units = connection.ops.integer_field_range("PositiveBigIntegerField")[1]
    if units is not None and (type(units) is not int or not 0 < units <= max_units):
        raise ValueError("AI usage reservation units must be a positive integer.")
    existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
    if existing is not None:
        return _reservation_replay(existing, photographer, operation_code, units, source_reference, moment)
    operation = _get_operation(operation_code)
    units = operation.default_units if units is None else units
    if units <= 0:
        raise ValueError("AI usage reservation units must be greater than zero.")

    with transaction.atomic():
        account, _ = AIUsageAccount.objects.get_or_create(photographer=photographer)
        account = AIUsageAccount.objects.select_for_update().get(pk=account.pk)
        existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            return _reservation_replay(existing, photographer, operation_code, units, source_reference, moment)
        period = _usage_period_for_account(photographer, account, moment=moment, lock=True)

        if period.allowance_limit_type == PlanAllowance.LimitType.UNLIMITED:
            included_units = units
            purchased_units = 0
        else:
            included_available = period.included_remaining or 0
            included_units = min(units, included_available)
            remainder = units - included_units
            purchased_available = max(account.purchased_balance - outstanding_purchased(account.pk), 0)
            purchased_units = min(remainder, purchased_available)
            if included_units + purchased_units < units:
                raise AIUsageLimitExceeded(
                    f"AI usage limit exceeded: requested {units} units, "
                    f"but only {included_available + purchased_available} are available."
                )

        if period.included_reserved > max_units - included_units or period.purchased_reserved > max_units - purchased_units:
            raise AIUsageReservationError("Reservation exceeds the supported counter range.")
        period.included_reserved += included_units
        period.purchased_reserved += purchased_units
        period.save(update_fields=["included_reserved", "purchased_reserved", "updated_at"])

        return AIUsageTransaction.objects.create(
            account=account,
            period=period,
            operation=operation,
            kind=AIUsageTransaction.Kind.RESERVE,
            included_units=included_units,
            purchased_units=purchased_units,
            idempotency_key=idempotency_key,
            source_reference=source_reference,
            metadata=metadata or {},
        )


def _reservation_remaining(reservation):
    children = reservation.follow_up_transactions.all()
    if children.exclude(account_id=reservation.account_id, period_id=reservation.period_id,
                        operation_id=reservation.operation_id,
                        kind__in=[AIUsageTransaction.Kind.SETTLE, AIUsageTransaction.Kind.RELEASE]).exists():
        raise AIUsageReservationError("Reservation has inconsistent linked credit events.")
    totals = children.aggregate(
        included=Sum("included_units"),
        purchased=Sum("purchased_units"),
    )
    remaining = (reservation.included_units - (totals["included"] or 0),
                 reservation.purchased_units - (totals["purchased"] or 0))
    if min(remaining) < 0:
        raise AIUsageReservationError("Reservation has been over-resolved.")
    return remaining


def settle_ai_usage(reservation, *, idempotency_key, actual_units=None, metadata=None):
    """Settle all or part of a reservation and release any unused remainder."""
    reservation_id = reservation.pk if isinstance(reservation, AIUsageTransaction) else reservation
    if actual_units is not None and (type(actual_units) is not int or actual_units < 0):
        raise AIUsageReservationError("Settlement units must be a nonnegative integer.")
    existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
    if existing is not None:
        return _resolution_replay(existing, reservation_id, "settle", actual_units)
    with transaction.atomic():
        account, reservation = _lock_parent(reservation_id)
        existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            return _resolution_replay(existing, reservation_id, "settle", actual_units)
        if reservation.kind != AIUsageTransaction.Kind.RESERVE or reservation.period_id is None:
            raise AIUsageReservationError("Only reservation transactions can be settled.")

        period = _checked_period(account, reservation)
        remaining_included, remaining_purchased = _reservation_remaining(reservation)
        remaining_total = remaining_included + remaining_purchased
        if remaining_total <= 0:
            raise AIUsageReservationError("This reservation has already been fully resolved.")

        actual_units = remaining_total if actual_units is None else int(actual_units)
        if actual_units < 0 or actual_units > remaining_total:
            raise AIUsageReservationError("Settlement units must be between zero and the unresolved reservation amount.")

        settle_included = min(actual_units, remaining_included)
        settle_purchased = actual_units - settle_included
        release_included = remaining_included - settle_included
        release_purchased = remaining_purchased - settle_purchased

        if period.included_reserved < remaining_included or period.purchased_reserved < remaining_purchased:
            raise AIUsageReservationError("Persisted reservations are inconsistent with the ledger.")
        period.included_reserved -= remaining_included
        period.purchased_reserved -= remaining_purchased
        if period.included_consumed > connection.ops.integer_field_range("PositiveBigIntegerField")[1] - settle_included:
            raise AIUsageReservationError("Settlement exceeds the supported counter range.")
        period.included_consumed += settle_included
        if settle_purchased > account.purchased_balance:
            raise AIUsageReservationError("Purchased AI balance is lower than the reserved settlement amount.")
        account.purchased_balance -= settle_purchased
        period.save(update_fields=["included_reserved", "purchased_reserved", "included_consumed", "updated_at"])
        account.save(update_fields=["purchased_balance", "updated_at"])

        if actual_units == 0:
            return AIUsageTransaction.objects.create(
                account=account,
                period=period,
                operation=reservation.operation,
                kind=AIUsageTransaction.Kind.RELEASE,
                included_units=release_included,
                purchased_units=release_purchased,
                related_transaction=reservation,
                idempotency_key=idempotency_key,
                source_reference=reservation.source_reference,
                metadata={**(metadata or {}), "_credit_action": "settle"},
            )

        settled = AIUsageTransaction.objects.create(
            account=account,
            period=period,
            operation=reservation.operation,
            kind=AIUsageTransaction.Kind.SETTLE,
            included_units=settle_included,
            purchased_units=settle_purchased,
            related_transaction=reservation,
            idempotency_key=idempotency_key,
            source_reference=reservation.source_reference,
            metadata={**(metadata or {}), "_credit_action": "settle"},
        )
        if release_included or release_purchased:
            AIUsageTransaction.objects.create(
                account=account,
                period=period,
                operation=reservation.operation,
                kind=AIUsageTransaction.Kind.RELEASE,
                included_units=release_included,
                purchased_units=release_purchased,
                related_transaction=reservation,
                idempotency_key=f"{idempotency_key}:release",
                source_reference=reservation.source_reference,
                metadata={"automatic": True, "_credit_action": "automatic_release"},
            )
        return settled


def release_ai_usage(reservation, *, idempotency_key, metadata=None):
    """Release the unresolved portion of a reservation after failed/cancelled work."""
    reservation_id = reservation.pk if isinstance(reservation, AIUsageTransaction) else reservation
    existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
    if existing is not None:
        return _resolution_replay(existing, reservation_id, "release")
    with transaction.atomic():
        account, reservation = _lock_parent(reservation_id)
        existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            return _resolution_replay(existing, reservation_id, "release")
        if reservation.kind != AIUsageTransaction.Kind.RESERVE or reservation.period_id is None:
            raise AIUsageReservationError("Only reservation transactions can be released.")
        period = _checked_period(account, reservation)
        remaining_included, remaining_purchased = _reservation_remaining(reservation)
        if remaining_included + remaining_purchased <= 0:
            raise AIUsageReservationError("This reservation has already been fully resolved.")

        if period.included_reserved < remaining_included or period.purchased_reserved < remaining_purchased:
            raise AIUsageReservationError("Persisted reservations are inconsistent with the ledger.")
        period.included_reserved -= remaining_included
        period.purchased_reserved -= remaining_purchased
        period.save(update_fields=["included_reserved", "purchased_reserved", "updated_at"])

        return AIUsageTransaction.objects.create(
            account=reservation.account,
            period=period,
            operation=reservation.operation,
            kind=AIUsageTransaction.Kind.RELEASE,
            included_units=remaining_included,
            purchased_units=remaining_purchased,
            related_transaction=reservation,
            idempotency_key=idempotency_key,
            source_reference=reservation.source_reference,
            metadata={**(metadata or {}), "_credit_action": "release"},
        )


def reverse_ai_usage(settlement, *, idempotency_key, metadata=None):
    """Append a reversal for a settled transaction and restore its balances."""
    settlement_id = settlement.pk if isinstance(settlement, AIUsageTransaction) else settlement
    existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
    if existing is not None:
        return _resolution_replay(existing, settlement_id, "reverse")
    with transaction.atomic():
        account, settlement = _lock_parent(settlement_id)
        existing = AIUsageTransaction.objects.filter(idempotency_key=idempotency_key).first()
        if existing is not None:
            return _resolution_replay(existing, settlement_id, "reverse")
        if settlement.kind != AIUsageTransaction.Kind.SETTLE or settlement.period_id is None:
            raise AIUsageReservationError("Only settled AI usage can be reversed.")
        if settlement.follow_up_transactions.filter(kind=AIUsageTransaction.Kind.REVERSE).exists():
            raise AIUsageReservationError("This settlement has already been reversed.")

        period = _checked_period(account, settlement)
        if period.included_consumed < settlement.included_units:
            raise AIUsageReservationError("Included usage balance is inconsistent with the settlement being reversed.")

        reservation = settlement.related_transaction
        if (reservation is None or reservation.kind != AIUsageTransaction.Kind.RESERVE
                or reservation.account_id != account.pk or reservation.period_id != period.pk
                or reservation.operation_id != settlement.operation_id
                or settlement.included_units > reservation.included_units
                or settlement.purchased_units > reservation.purchased_units):
            raise AIUsageReservationError("Settlement has inconsistent reservation evidence.")
        max_balance = connection.ops.integer_field_range("PositiveBigIntegerField")[1]
        if account.purchased_balance > max_balance - settlement.purchased_units:
            raise AIUsageReservationError("Reversal would exceed the supported balance range.")
        period.included_consumed -= settlement.included_units
        account.purchased_balance += settlement.purchased_units
        period.save(update_fields=["included_consumed", "updated_at"])
        account.save(update_fields=["purchased_balance", "updated_at"])

        return AIUsageTransaction.objects.create(
            account=account,
            period=period,
            operation=settlement.operation,
            kind=AIUsageTransaction.Kind.REVERSE,
            included_units=settlement.included_units,
            purchased_units=settlement.purchased_units,
            related_transaction=settlement,
            idempotency_key=idempotency_key,
            source_reference=settlement.source_reference,
            metadata={**(metadata or {}), "_credit_action": "reverse"},
        )
