"""Reviewed, append-only monthly cost pools and conservative allocations.

No provider or payment API calls. Inputs are explicit operator-attested evidence.
Amounts use currency major units (six decimal places), not cents or floats.
"""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP, localcontext
from hashlib import sha256
import re
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import PhotographerProfile
from .access import Capability, fresh_capability_actor
from .models import InfrastructureRateCard, InfrastructureCostRecord, InfrastructureAllocationRun, InfrastructureCostAllocation

PROVIDERS = {"digitalocean": "DigitalOcean", "backblaze": "Backblaze B2",
             "cloudflare": "Cloudflare", "brevo": "Brevo", "other": "Other infrastructure"}
SERVICES = {"storage": "Object storage", "transfer": "Transfer", "cdn": "CDN and requests",
            "compute": "Compute", "ai": "AI compute", "database": "Database",
            "redis": "Redis", "email": "Email", "other": "Other overhead"}
UNITS = {"gb_month": "GB-month (decimal)", "gib_month": "GiB-month (binary)",
         "gb_transfer": "GB transferred (decimal)", "requests": "Requests",
         "compute_hours": "Compute hours", "attempt_seconds": "Observed attempt seconds",
         "completed_jobs": "Completed jobs", "emails": "Emails", "service_month": "Service-month",
         "workspace": "Workspace", "byte_days": "Byte-days"}
SERVICE_UNITS = {"storage": {"gb_month","gib_month","byte_days"}, "transfer":{"gb_transfer"},
    "cdn":{"requests","gb_transfer"}, "compute":{"compute_hours","service_month"},
    "ai":{"compute_hours","attempt_seconds","completed_jobs"}, "database":{"service_month","compute_hours"},
    "redis":{"service_month","compute_hours"}, "email":{"emails","service_month"}, "other":{"service_month"}}
BEHAVIORS = ("fixed","variable","mixed","unknown")
QUANTUM = Decimal("0.000001")
MAX_SHARES = 10000


def require_operator(actor):
    fresh_capability_actor(actor, Capability.INFRASTRUCTURE_COST_READ)
    # Read access is not an evidence-writing entitlement.
    from django.contrib.auth import get_user_model
    if not get_user_model().objects.filter(pk=actor.pk,is_active=True,is_superuser=True).exists():
        raise PermissionDenied("Evidence import requires an active superuser operator.")


def fail():
    raise ValidationError("Invalid or conflicting infrastructure evidence.")


def exact(value, places=6, integer_digits=14):
    if type(value) not in (str,int,Decimal):
        fail()
    if len(str(value)) > 64:
        fail()
    try:
        d=Decimal(value)
        if not d.is_finite() or d<0 or d>=Decimal(10)**integer_digits or d.as_tuple().exponent < -places:
            fail()
        return d
    except (InvalidOperation, ValueError):
        fail()


def month(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}",value):
        fail()
    try:
        result=date.fromisoformat(value+"-01")
    except ValueError:
        fail()
    if result>=timezone.now().date().replace(day=1):
        fail()  # closed calendar months only; no future or partial expense periods
    return result


def digest(value):
    # Persist only a digest of an operator-supplied opaque reference.
    if not isinstance(value,str) or not value.strip() or len(value)>160:
        fail()
    return sha256(value.encode()).hexdigest()


def validate_fields(row, allowed):
    if not isinstance(row,dict) or set(row)-set(allowed):
        fail()


IDENTITY_FIELDS = ("provider","service","currency","period","evidence_reference","attested")


def identity(row):
    provider,service,currency=row.get("provider"),row.get("service"),row.get("currency")
    if not isinstance(provider,str) or not isinstance(service,str) or provider not in PROVIDERS or service not in SERVICES or not isinstance(currency,str) or not re.fullmatch(r"[A-Z]{3}",currency):
        fail()
    return {"provider":provider,"service":service,"currency":currency,"period":month(row.get("period"))}


def unit_for(service,unit):
    if not isinstance(unit,str) or unit not in SERVICE_UNITS[service]:
        fail()
    return unit


def immutable_get(model, keys, values):
    record,created=model.objects.get_or_create(**keys,defaults=values)
    if not created and any(getattr(record,key)!=value for key,value in values.items()):
        fail()
    return record


@transaction.atomic
def import_rate(actor,row):
    require_operator(actor)
    validate_fields(row, (*IDENTITY_FIELDS,"unit","unit_rate"))
    if row.get("attested") is not True:
        fail()
    keys=identity(row)
    keys["unit"]=unit_for(keys["service"],row.get("unit"))
    return immutable_get(InfrastructureRateCard,keys,{"unit_rate":exact(row.get("unit_rate"),8,12),
        "evidence_digest":digest(row.get("evidence_reference")),"reviewed_by_id":actor.pk})


@transaction.atomic
def import_cost(actor,row):
    require_operator(actor)
    validate_fields(row, (*IDENTITY_FIELDS,"provenance","behavior","quantity","unit","amount"))
    if row.get("attested") is not True:
        fail()
    keys=identity(row)
    provenance=row.get("provenance")
    behavior=row.get("behavior","unknown")
    if provenance not in ("provider_reported","estimated") or behavior not in BEHAVIORS:
        fail()
    keys["provenance"]=provenance
    quantity,unit,rate=None,"",None
    if row.get("quantity") is not None:
        quantity=exact(row["quantity"],6,18)
        unit=unit_for(keys["service"],row.get("unit"))
    elif row.get("unit"):
        fail()
    if provenance=="provider_reported":
        # An operator explicitly attests the imported amount and billing document.
        if row.get("attested") is not True:
            fail()
        amount=exact(row.get("amount"))
    else:
        if quantity is None or "amount" in row:
            fail()
        rate=InfrastructureRateCard.objects.filter(**{k:v for k,v in keys.items() if k!="provenance"},unit=unit).first()
        if rate is None:
            fail()
        with localcontext() as ctx:
            ctx.prec=60
            amount=exact((quantity*rate.unit_rate).quantize(QUANTUM,rounding=ROUND_HALF_UP))
    return immutable_get(InfrastructureCostRecord,keys,{"behavior":behavior,"amount":amount,
        "quantity":quantity,"unit":unit,"rate_card_id":rate.pk if rate else None,
        "evidence_digest":digest(row.get("evidence_reference")),"reviewed_by_id":actor.pk})


@transaction.atomic
def allocate_cost(actor,row):
    require_operator(actor)
    validate_fields(row, (*IDENTITY_FIELDS,"policy","unit","total_weight","shares"))
    if row.get("attested") is not True:
        fail()
    keys=identity(row)
    cost=InfrastructureCostRecord.objects.select_for_update().filter(**keys,provenance="provider_reported").first()
    if cost is None or row.get("attested") is not True:
        fail()
    policy=row.get("policy")
    unit=row.get("unit")
    shares=row.get("shares")
    if policy not in ("direct","weighted") or not isinstance(unit,str) or unit not in UNITS or not isinstance(shares,list) or not 1<=len(shares)<=MAX_SHARES:
        fail()
    total=exact(row.get("total_weight"),6,18)
    if total<=0:
        fail()
    weights={}
    for share in shares:
        validate_fields(share, ("workspace_id","weight"))
        pk=share.get("workspace_id")
        weight=exact(share.get("weight"),6,18)
        if type(pk) is not int or not 0<pk<2**63 or pk in weights or weight<=0:
            fail()
        weights[pk]=weight
    if policy=="direct" and (len(weights)!=1 or unit!="workspace" or total!=1 or next(iter(weights.values()))!=1):
        fail()
    if policy=="weighted" and unit=="workspace":
        fail()
    with localcontext() as ctx:
        ctx.prec=60
        if sum(weights.values())>total:
            fail()
        # No assumption that observed workspaces account for the whole pool.
        # Floor each share; unobserved weight and rounding residual stay unallocated.
        amounts={pk:(cost.amount*weight/total).quantize(QUANTUM,rounding=ROUND_DOWN) for pk,weight in weights.items()}
        allocated=sum(amounts.values(),Decimal(0))
    values={"policy":policy,"policy_version":1,"unit":unit,"total_weight":total,
        "allocated_amount":allocated,"unallocated_amount":cost.amount-allocated,
        "evidence_digest":digest(row.get("evidence_reference")),"reviewed_by_id":actor.pk}
    existing=InfrastructureAllocationRun.objects.filter(cost=cost).first()
    if existing:
        if any(getattr(existing,key)!=value for key,value in values.items()):
            fail()
        old={pk:(weight,amount) for pk,weight,amount in existing.shares.values_list("workspace_id","weight","amount")}
        if old!={pk:(weight,amounts[pk]) for pk,weight in weights.items()}:
            fail()
        return existing
    found=set()
    ids=list(weights)
    for start in range(0,len(ids),500):
        found.update(PhotographerProfile.objects.filter(pk__in=ids[start:start+500]).values_list("pk",flat=True))
    if found!=set(ids):
        fail()
    run=InfrastructureAllocationRun.objects.create(cost=cost,**values)
    InfrastructureCostAllocation.objects.bulk_create([InfrastructureCostAllocation(run=run,workspace_id=pk,
        weight=weight,amount=amounts[pk]) for pk,weight in weights.items()],batch_size=500)
    return run
