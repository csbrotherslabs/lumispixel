"""IW5.7 retained job outcomes, validated ledger movements and logical storage."""
from decimal import Decimal
from django.db.models import Count, Q, F, Sum, DurationField, ExpressionWrapper
from apps.ai_engine.models import AIJob
from apps.billing.models import AIUsageTransaction
from apps.galleries.models import Gallery
from apps.dashboard.tenant_integrity import consistent
from .intelligence_contracts import Reading, authorize, require_elapsed_period
from .intelligence_people import duration_readings


def percent(key, n, d):
    return Reading(key, (Decimal(n)*100/d).quantize(Decimal("0.000001")) if d else None,
                   status="measured" if d else "unavailable")


def _ledger_integrity():
    tx = AIUsageTransaction.objects.order_by()
    K = AIUsageTransaction.Kind
    movements = tx.filter(kind__in=(K.SETTLE, K.REVERSE, K.RELEASE))
    # Writer guarantees these relationships; verify bulk/legacy rows too.
    valid_parent = Q(related_transaction__isnull=False, account_id=F("related_transaction__account_id"),
                     period_id=F("related_transaction__period_id"), period__account_id=F("account_id"))
    valid_operation = Q(operation_id=F("related_transaction__operation_id")) | Q(
        operation__isnull=True, related_transaction__operation__isnull=True)
    valid_kind = Q(kind__in=(K.SETTLE,K.RELEASE), related_transaction__kind=K.RESERVE,
                   included_units__lte=F("related_transaction__included_units"),
                   purchased_units__lte=F("related_transaction__purchased_units")) | Q(
        kind=K.REVERSE, related_transaction__kind=K.SETTLE,
        included_units=F("related_transaction__included_units"),
        purchased_units=F("related_transaction__purchased_units"))
    valid = movements.filter(valid_parent & valid_operation & valid_kind)
    duplicate_reverse = tx.filter(kind=K.REVERSE).values("related_transaction_id").annotate(n=Count("pk")).filter(n__gt=1)
    excessive_settle = tx.filter(kind__in=(K.SETTLE,K.RELEASE)).values("related_transaction_id").annotate(
        inc=Sum("included_units"), purchased=Sum("purchased_units")).filter(
        Q(inc__gt=F("related_transaction__included_units")) | Q(purchased__gt=F("related_transaction__purchased_units")))
    invalid_reserve = tx.filter(kind=K.RESERVE).filter(Q(period__isnull=True) | Q(related_transaction__isnull=False) | ~Q(account_id=F("period__account_id")))
    return not (invalid_reserve.exists() or movements.exclude(pk__in=valid.values("pk")).exists() or duplicate_reverse.exists() or excessive_settle.exists())


def _ledger_readings(period):
    K = AIUsageTransaction.Kind
    movements = AIUsageTransaction.objects.filter(kind__in=(K.SETTLE, K.REVERSE))
    if not _ledger_integrity():
        return [Reading("ai."+key,None,status="unavailable") for key in ("settled_units","reversed_units")]
    data = movements.filter(created_at__gte=period.start, created_at__lt=period.end).aggregate(
        settled=Sum(F("included_units")+F("purchased_units"),filter=Q(kind=K.SETTLE)),
        reversed=Sum(F("included_units")+F("purchased_units"),filter=Q(kind=K.REVERSE)))
    return [Reading("ai.settled_units",data["settled"] or 0),Reading("ai.reversed_units",data["reversed"] or 0)]


def _ai_readings(period):
    jobs = AIJob.objects.order_by()
    # Global counts cannot silently include inconsistent ownership.
    valid = jobs.filter(photographer_id=F("gallery__photographer_id"),
                        gallery_id__in=consistent(Gallery.objects.all()).values("pk"))
    if jobs.exclude(pk__in=valid.values("pk")).exists():
        from .intelligence_contracts import REGISTRY
        return tuple(Reading(k,None,status="unavailable") for k in REGISTRY if k.startswith("ai."))
    data = valid.aggregate(submitted=Count("pk",filter=Q(queued_at__gte=period.start,queued_at__lt=period.end)),
        **{s:Count("pk",filter=Q(status=s)) for s in AIJob.Status.values})
    result = [Reading("ai."+k,v) for k,v in data.items()]
    terminal=data["completed"]+data["failed"]
    result.extend([percent("ai.success_rate",data["completed"],terminal),percent("ai.failure_rate",data["failed"],terminal)])
    execution=valid.filter(status=AIJob.Status.COMPLETED,completed_at__gte=period.start,completed_at__lt=period.end,
                           started_at__gte=F("queued_at")).filter(completed_at__gte=F("started_at"))
    queued=valid.filter(started_at__gte=period.start,started_at__lt=period.end).filter(started_at__gte=F("queued_at"))
    for name,rows,start,end in (("processing",execution,"started_at","completed_at"),("queue",queued,"queued_at","started_at")):
        totals=rows.aggregate(n=Count("pk"),total=Sum(ExpressionWrapper(F(end)-F(start),output_field=DurationField())))
        result.extend(duration_readings("ai."+name,totals["total"],totals["n"]))
    result.extend(_ledger_readings(period))
    result.append(Reading("ai.processing_cost",None,status="unavailable"))
    return tuple(result)


def ai_readings(user, period):
    authorize(user,"ai.submitted")
    return _ai_readings(require_elapsed_period(period))


def _storage_readings():
    rows=Gallery.objects.order_by()
    valid=consistent(rows)
    data=valid.aggregate(n=Count("pk"),total=Sum("storage_used"))
    total=data["total"] or 0
    n=data["n"]
    return (Reading("storage.logical_bytes",total),Reading("storage.galleries",n),
            Reading("storage.average_bytes",(Decimal(total)/n).quantize(Decimal("0.000001")) if n else None,
                    status="measured" if n else "unavailable"),
            Reading("storage.excluded_galleries",rows.exclude(pk__in=valid.values("pk")).count()),
            Reading("storage.quota_utilization",None,status="unavailable"),
            Reading("storage.provider_cost",None,status="unavailable"))


def storage_readings(user):
    authorize(user,"storage.logical_bytes")
    return _storage_readings()
