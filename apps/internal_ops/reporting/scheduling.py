"""UTC calendar schedules; disabled outside isolated testing.

No arbitrary addresses, recipient lists, time zones, external delivery or Beat
registration. Recipients are the owner only and always reauthorized.
"""
from datetime import timedelta, timezone as utc
from uuid import UUID, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from ..access import Capability
from ..intelligence_contracts import Period
from .models import ReportSchedule
from .permissions import _identity, authorize_report
from .services import _enabled, _audit, _admit_report


def boundary(now, cadence):
    day=now.astimezone(utc.utc).replace(hour=0,minute=0,second=0,microsecond=0)
    if cadence=="daily":
        return day
    if cadence=="weekly":
        return day-timedelta(days=day.weekday())
    if cadence=="monthly":
        return day.replace(day=1)
    if cadence=="quarterly":
        return day.replace(month=1+3*((day.month-1)//3),day=1)
    raise ValidationError("Invalid recurrence.")


def advance(stamp,cadence):
    if cadence=="daily":
        return stamp+timedelta(days=1)
    if cadence=="weekly":
        return stamp+timedelta(days=7)
    if cadence in ("monthly","quarterly"):
        months=1 if cadence=="monthly" else 3
        y,m=divmod(stamp.year*12+stamp.month-1+months,12)
        return stamp.replace(year=y,month=m+1,day=1)
    raise ValidationError("Invalid recurrence.")


def closed_period(slot,cadence):
    return Period(boundary(slot-timedelta(days=1),cadence),slot)


def _authorize(actor,key,notify):
    current=_identity(actor,Capability.REPORTING_SCHEDULE_MANAGE)
    current,definition=authorize_report(current,key,Capability.REPORTING_GENERATE)
    authorize_report(current,key,Capability.REPORTING_EXPORT)
    if notify:
        _identity(current,Capability.REPORTING_DISTRIBUTION_MANAGE)
    return current,definition


@transaction.atomic
def create_schedule(actor,key,*,token,cadence,format,currency="",notify_owner=False):
    _enabled()
    if (not isinstance(token,UUID) or not isinstance(cadence,str) or cadence not in ReportSchedule.Cadence.values
            or type(notify_owner) is not bool):
        raise ValidationError("Invalid schedule parameters.")
    current,definition=_authorize(actor,key,notify_owner)
    if not isinstance(format,str) or format not in definition.formats or not isinstance(currency,str) or (
            currency not in SUPPORTED_CURRENCIES if definition.currency_required else currency!=""):
        raise ValidationError("Invalid schedule parameters.")
    params=dict(report_key=key,definition_version=definition.version,cadence=cadence,
                format=format,currency=currency,notify_owner=notify_owner)
    row,created=ReportSchedule.objects.get_or_create(owner=current,token=token,defaults={
        **params,"next_due_at":advance(boundary(timezone.now(),cadence),cadence)})
    if any(getattr(row,k)!=v for k,v in params.items()):
        raise ValidationError("Schedule identity collision.")
    if created:
        _audit(current,row,"schedule")
    return row


@transaction.atomic
def pause_schedule(actor,schedule_id):
    _enabled()
    current=_identity(actor,Capability.REPORTING_SCHEDULE_MANAGE)
    if not isinstance(schedule_id,UUID):
        raise PermissionDenied
    row=ReportSchedule.objects.select_for_update().filter(pk=schedule_id,owner=current).first()
    if row is None:
        raise PermissionDenied
    if row.active:
        row.active=False
        row.save(update_fields=["active"])
        _audit(current,row,"pause")
    return row


@transaction.atomic
def _materialize(schedule_id,now):
    row=ReportSchedule.objects.select_for_update().filter(pk=schedule_id,active=True,next_due_at__lte=now).first()
    if row is None:
        return False
    try:
        current,definition=_authorize(row.owner,row.report_key,row.notify_owner)
        if definition.version!=row.definition_version or row.format not in definition.formats:
            raise PermissionDenied
    except PermissionDenied:
        row.active=False
        row.save(update_fields=["active"])
        _audit(None,row,"pause")
        return False
    # Materialize only the latest closed slot; missed slots are not replayed.
    slot=boundary(now,row.cadence)
    if slot<row.next_due_at:
        return False
    token=uuid5(row.pk,slot.isoformat())
    _admit_report(current,row.report_key,closed_period(slot,row.cadence),token=token,
                  format=row.format,currency=row.currency,notify_owner=row.notify_owner,schedule=row)
    row.next_due_at=advance(slot,row.cadence)
    row.save(update_fields=["next_due_at"])
    return True


def materialize_due(limit=20):
    _enabled()
    if type(limit) is not int or not 1<=limit<=20:
        raise ValidationError("Invalid schedule batch size.")
    now=timezone.now()
    ids=list(ReportSchedule.objects.filter(active=True,next_due_at__lte=now).order_by("next_due_at","pk")
             .values_list("pk",flat=True)[:limit])
    created=0
    for pk in ids:
        try:
            created+=int(_materialize(pk,now))
        except (ValidationError,PermissionDenied):
            with transaction.atomic():
                row=ReportSchedule.objects.select_for_update().filter(pk=pk,active=True,next_due_at__lte=now).first()
                if row:
                    row.active=False
                    row.save(update_fields=["active"])
                    _audit(None,row,"pause")
    return created


def list_schedules(actor,limit=20):
    _enabled()
    current=_identity(actor,Capability.REPORTING_SCHEDULE_MANAGE)
    if type(limit) is not int or not 1<=limit<=50:
        raise ValidationError("Invalid schedule page size.")
    from django.db.models import Q
    from .permissions import catalog
    allowed=Q(pk__in=[])
    for definition in catalog(current):
        if definition.formats:
            allowed |= Q(report_key=definition.key,definition_version=definition.version)
    return list(ReportSchedule.objects.filter(allowed,owner=current).order_by("-created_at","-pk").values(
        "pk","report_key","definition_version","cadence","format","currency","notify_owner","active","next_due_at")[:limit])


@transaction.atomic
def resume_schedule(actor,schedule_id):
    _enabled()
    current=_identity(actor,Capability.REPORTING_SCHEDULE_MANAGE)
    if not isinstance(schedule_id,UUID):
        raise PermissionDenied
    row=ReportSchedule.objects.select_for_update().filter(owner=current,pk=schedule_id).first()
    if row is None:
        raise PermissionDenied
    current,definition=_authorize(current,row.report_key,row.notify_owner)
    if (row.definition_version!=definition.version or row.format not in definition.formats
            or (row.currency not in SUPPORTED_CURRENCIES if definition.currency_required else row.currency!="")):
        raise PermissionDenied
    if not row.active:
        row.active=True
        row.next_due_at=advance(boundary(timezone.now(),row.cadence),row.cadence)
        row.save(update_fields=["active","next_due_at"])
        _audit(current,row,"resume")
    return row
