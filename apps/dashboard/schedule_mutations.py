"""Transaction boundary for schedule writes across public and studio surfaces.

Lock order: studio, domain record, account resources (stable UUID order).
Every competing writer for a studio takes the same studio lock. Across studios,
availability_for locks the shared account resources before evaluating free/busy.
"""
from django.core.exceptions import ValidationError
from django.db import connection
from apps.accounts.models import PhotographerProfile
from .scheduling import availability_for
from .tenant_integrity import consistent


def lock_studio(studio):
    if not connection.in_atomic_block:
        raise RuntimeError("Schedule mutations require a surrounding transaction.")
    return PhotographerProfile.objects.select_for_update().get(pk=studio.pk)


def lock_record(record):
    return consistent(type(record).objects.all()).select_for_update(of=("self",)).get(pk=record.pk)


def require_available(studio, start, duration, *, member_ids=(), exclude_pk=None, exclude_mini_pk=None):
    lock_studio(studio)
    result = availability_for(studio=studio, starts_at=start, duration_minutes=duration,
        member_ids=member_ids, exclude_pk=exclude_pk, exclude_mini_pk=exclude_mini_pk, lock=True)
    if not result["available"]:
        raise ValidationError("The selected time is unavailable. Choose another time.")
    return result


def confirm_reserved_session(session):
    """Recheck a tentative reservation before turning it into confirmed work."""
    from apps.clients.models import ClientSession
    from django.utils import timezone
    lock_studio(session.photographer)
    session = lock_record(session)
    if session.status != ClientSession.Status.TENTATIVE:
        raise ValidationError("This reservation is no longer tentative.")
    require_available(session.photographer, session.starts_at, session.duration_minutes,
        member_ids=session.assigned_members.values_list("pk", flat=True), exclude_pk=session.pk)
    session.status = ClientSession.Status.CONFIRMED
    session.confirmed_at = timezone.now()
    session.save(update_fields=["status", "confirmed_at", "updated_at"])
    return session


def refreshed_schedule_access(request, *, operations=()):
    """Serialize against studio role/membership writes and re-resolve grants."""
    from django.core.exceptions import PermissionDenied
    from .access import access_for
    lock_studio(request.studio)
    # Do not reuse cached permission decisions made before acquiring the lock.
    access = access_for(request.user, studio=request.studio)
    for operation in operations:
        module = operation.split(".", 1)[0]
        if not access.allows_view(module) or not access.allows_action(operation):
            raise PermissionDenied
    request.studio_access = access
    return access


def lock_editable_schedule_record(request, model, pk, *, operation="update"):
    """Revalidate tenant, permissions and assigned scope under the studio lock."""
    from django.shortcuts import get_object_or_404
    from apps.clients.models import ClientSession
    from .models import ScheduleConstraint
    from .access import scope_assigned
    operations = ["schedule." + operation]
    if model is ClientSession:
        operations.append("bookings." + operation)
    access = refreshed_schedule_access(request, operations=operations)
    if model is ClientSession:
        records = scope_assigned(model.objects.all(), access)
    elif model is ScheduleConstraint:
        records = model.objects.filter(studio=access.studio)
        if access.scope("schedule") != "all":
            records = records.filter(entire_team=False)
    else:
        records = model.objects.for_photographer(access.studio)
    if access.scope("schedule") != "all":
        records = records.filter(assigned_members=access.membership)
    return get_object_or_404(records.select_for_update(of=("self",)), pk=pk)


def ensure_material_change_allowed(session, proposed):
    """An issued agreement freezes its material booking terms on every path."""
    from apps.clients.models import Contract
    if not any(getattr(session, field) != value for field, value in proposed.items()):
        return
    validate_booking_financial_change(session, proposed)
    if session.contracts.filter(status__in=(Contract.Status.READY, Contract.Status.SENT,
            Contract.Status.VIEWED, Contract.Status.SIGNED)).exists():
        raise ValidationError("This booking has a signed or issued agreement. Material changes require a replacement agreement or amendment.")


def validate_booking_financial_change(session, proposed):
    """Do not change agreed currency/client/value beneath existing invoices."""
    from django.db.models import Sum
    from apps.clients.models import ClientInvoice
    if not any(field in proposed and getattr(session, field) != proposed[field]
               for field in ("client", "client_id", "booking_value", "payment_currency", "pricing_confirmed")):
        return
    invoices = ClientInvoice.objects.filter(booking=session).exclude(status=ClientInvoice.Status.VOID)
    if not invoices.exists():
        return
    from .tenant_integrity import inconsistent
    client_id = proposed.get("client_id", getattr(proposed.get("client", session.client), "pk", None))
    currency = proposed.get("payment_currency", session.payment_currency)
    value = proposed.get("booking_value", session.booking_value)
    if (inconsistent(invoices).exists() or invoices.exclude(photographer_id=session.photographer_id,
            client_id=client_id, currency=currency).exists() or not proposed.get("pricing_confirmed", session.pricing_confirmed)
            or (invoices.aggregate(value=Sum("total"))["value"] or 0) > value):
        raise ValidationError("Existing invoices conflict with the proposed booking terms. Reconcile them before changing pricing or ownership.")
