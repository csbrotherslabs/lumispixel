"""Record-only strategy commands. No tracking, traffic assignment, money or sends."""
import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone as UTC
from decimal import Decimal, InvalidOperation, localcontext
from uuid import UUID

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from apps.clients.payment_terms import SUPPORTED_CURRENCIES
from .approval_validation import has_review_evidence
from .governance import record_audit
from .intelligence_contracts import REGISTRY, Period, authorize_actor, fresh_actor
from .intelligence_snapshots import read_snapshot
from .iw13_services import _lock_identities
from .iw14_events import _enabled
from .iw14_privacy import COHORT_FAMILY, target_cohort_value
from .models import ApprovalRequest, GrowthPlan

K = GrowthPlan.Kind
ANCHOR = "growth.observed_events"
CHANNELS = ("paid_search", "paid_social", "organic_search", "organic_social", "referral", "email", "direct", "other")
TARGET_TYPE = "iw14_strategy"
# Global dimensions only; no arbitrary metric filters or user-level identities.
DECISIONS = ("increase", "decrease")


def _current(actor):
    if not _enabled("IW14_EVENT_PROCESSING_ENABLED"):
        raise PermissionDenied("Strategy service unavailable.")
    current = fresh_actor(actor)
    authorize_actor(current, ANCHOR)
    return current


def _decimal(value, maximum, places=6):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,18}(?:\.[0-9]{1,6})?", value):
        raise ValidationError("Exact nonnegative decimal string required.")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValidationError("Invalid decimal.") from None
    if number > maximum or number.as_tuple().exponent < -places:
        raise ValidationError("Value outside supported range.")
    return format(number.normalize(), "f")


def _period(start, end):
    try:
        if not isinstance(start, str) or not isinstance(end, str):
            raise ValueError
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        if a.isoformat() != start or b.isoformat() != end or not 0 < (b-a).days <= 90:
            raise ValueError
    except (ValueError, TypeError):
        raise ValidationError("Use a canonical UTC date window of at most 90 days.") from None
    return Period(datetime.combine(a,time.min,tzinfo=UTC.utc), datetime.combine(b,time.min,tzinfo=UTC.utc))


def _metric(current, key, version, dimension):
    if not isinstance(key, str) or key not in REGISTRY or type(version) is not int:
        raise ValidationError("Unknown metric version.")
    contract = authorize_actor(current, key)
    if version != contract.version:
        raise ValidationError("Metric version no longer current.")
    if contract.unit == "currency":
        if not isinstance(dimension,str) or dimension not in SUPPORTED_CURRENCIES:
            raise ValidationError("An explicit supported currency is required.")
    elif dimension != "" or key in ("employee.by_department", "subscription.by_provider_status", "subscription.active_by_plan"):
        raise ValidationError("Only global scalar metrics are supported.")
    return contract


def _fields(payload, expected):
    if not isinstance(payload, dict) or set(payload) != set(expected):
        raise ValidationError("Invalid plan fields.")


def _validate(current, kind, payload):
    if kind not in K.values:
        raise ValidationError("Unsupported plan kind.")
    if kind == K.CAMPAIGN:
        _fields(payload, ("channel","start","end","objective"))
        if payload["channel"] not in CHANNELS or payload["objective"] not in ("registration","activation","paid_conversion"):
            raise ValidationError("Invalid campaign classification.")
        _period(payload["start"],payload["end"])
    elif kind == K.SPEND:
        if not current.is_superuser:
            raise PermissionDenied
        _fields(payload, ("channel","start","end","currency","amount","source_digest"))
        period = _period(payload["start"],payload["end"])
        if (period.end > timezone.now() or payload["channel"] not in CHANNELS
                or not isinstance(payload["currency"],str) or payload["currency"] not in SUPPORTED_CURRENCIES
                or not isinstance(payload["source_digest"],str) or not re.fullmatch(r"[0-9a-f]{64}",payload["source_digest"])):
            raise ValidationError("Invalid retained spend statement.")
        payload = {**payload,"amount":_decimal(payload["amount"],Decimal("999999999999"),2)}
    elif kind == K.TARGET:
        _fields(payload, ("metric","version","dimension","start","end","value","direction"))
        contract = _metric(current,payload["metric"],payload["version"],payload["dimension"])
        period = _period(payload["start"],payload["end"])
        if contract.kind == "stock" and period.end-period.start != timedelta(days=1):
            raise ValidationError("Stock targets require one observation day.")
        if payload["direction"] not in DECISIONS:
            raise ValidationError("Invalid target direction.")
        maximum = Decimal(100) if contract.unit == "percent" else Decimal("999999999999999999")
        payload = {**payload,"value":_decimal(payload["value"],maximum,0 if contract.unit=="count" else 6)}
    elif kind == K.EXPERIMENT:
        _fields(payload, ("metric","version","guardrail","guardrail_version","start","end","direction",
                          "sample_per_arm","mde","alpha","power","assignment_unit","decision","evidence_digest"))
        for key, version in ((payload["metric"],payload["version"]),(payload["guardrail"],payload["guardrail_version"])):
            contract = _metric(current,key,version,"")
            if contract.unit not in ("count","percent"):
                raise ValidationError("Unsupported experiment metric.")
        if (payload["metric"] == payload["guardrail"] or payload["direction"] not in DECISIONS
                or payload["assignment_unit"] != "workspace" or payload["decision"] not in ("not_evaluated","inconclusive","stop") or type(payload["sample_per_arm"]) is not int
                or not 2 <= payload["sample_per_arm"] <= 1000000):
            raise ValidationError("Invalid experiment design.")
        evidence=payload["evidence_digest"]
        if not isinstance(evidence,str) or (payload["decision"]=="not_evaluated" and evidence!="") or (
                payload["decision"]!="not_evaluated" and not re.fullmatch(r"[0-9a-f]{64}",evidence)):
            raise ValidationError("Decision requires an explicit review evidence digest.")
        _period(payload["start"],payload["end"])
        payload = {**payload,**{k:_decimal(payload[k],Decimal("1")) for k in ("mde","alpha","power")}}
        if not (Decimal("0")<Decimal(payload["mde"])<=1 and Decimal("0")<Decimal(payload["alpha"])<1
                and Decimal("0")<Decimal(payload["power"])<1):
            raise ValidationError("Invalid prespecified statistical plan.")
    else:
        _fields(payload, ("target_id","start","end","category"))
        _period(payload["start"],payload["end"])
        if payload["category"] not in ("acquisition","activation","retention","marketplace","operations"):
            raise ValidationError("Unknown initiative category.")
        target = GrowthPlan.objects.filter(pk=_uuid(payload["target_id"]),kind=K.TARGET,owner__isnull=False).first()
        if target is None:
            raise ValidationError("Initiative must link a target revision.")
        _validate(current,K.TARGET,target.payload)
        payload = {**payload,"target_id":str(target.pk)}
    return dict(payload)


def _uuid(value):
    try:
        result = UUID(str(value))
        if not isinstance(value,(str,UUID)) or str(result) != str(value):
            raise ValueError
        return result
    except (ValueError, TypeError, AttributeError):
        raise PermissionDenied("Strategy record unavailable.") from None


def _load(current, identifier, *, lock=False):
    qs = GrowthPlan.objects.select_for_update() if lock else GrowthPlan.objects.all()
    row = qs.filter(pk=identifier).first()
    if row is None or row.owner_id is None:
        raise PermissionDenied("Strategy record unavailable.")
    _validate(current,row.kind,row.payload)
    return row


def _audit(current,row,verb):
    record_audit(actor=getattr(current,"employee_profile",None),category="security",
                 action="iw14.strategy."+verb,target_type=TARGET_TYPE,target_id=row.pk.hex,
                 summary="Recorded restricted strategy proposal",metadata={"actor_user_id":str(current.pk)})


@transaction.atomic
def propose(actor, kind, title, payload, *, previous=None):
    current = _current(actor)
    current = _current(_lock_identities(current))
    if not isinstance(title,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._()&-]{0,119}",title):
        raise ValidationError("Use a non-sensitive business title.")
    data = _validate(current,kind,payload)
    values = {}
    if previous is not None:
        prior = _load(current,_uuid(previous),lock=True)
        if prior.owner_id != current.pk or prior.kind != kind:
            raise PermissionDenied
        if GrowthPlan.objects.filter(series=prior.series,revision__gt=prior.revision).exists():
            raise ValidationError("Reload the latest proposal revision.")
        values = {"series":prior.series,"revision":prior.revision+1}
    row = GrowthPlan.objects.create(kind=kind,owner=current,title=title,payload=data,**values)
    _audit(current,row,"propose")
    return row


def _digest(row):
    return hashlib.sha256(json.dumps({"id":str(row.pk),"series":str(row.series),"revision":row.revision,
        "kind":row.kind,"owner":str(row.owner_id),"title":row.title,"payload":row.payload},
        sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def approval_values(actor, identifier):
    """Use the existing OTHER review workflow explicitly, never submit/send here."""
    current = _current(actor)
    row = _load(current,_uuid(identifier))
    if row.owner_id != current.pk:
        raise PermissionDenied
    return _approval_values(row)


def _approval_values(row):
    return {"kind":ApprovalRequest.Kind.OTHER,"risk_level":ApprovalRequest.Risk.HIGH,
            "title":"Review strategy proposal","reason":"Record-only proposal; no execution or rollout authorized.",
            "target_type":TARGET_TYPE,"target_id":row.pk.hex,
            "proposed_changes":{"policy_version":1,"proposal_digest":_digest(row)}}


def _reviewed(row):
    expected = _approval_values(row)
    approvals = list(ApprovalRequest.objects.filter(target_type=TARGET_TYPE,target_id=row.pk.hex,
        status=ApprovalRequest.Status.APPROVED).select_related("requester_user","reviewed_by_user","approver_department")[:2])
    if len(approvals)!=1:
        return False
    a=approvals[0]
    if (a.requester_user_id != row.owner_id or not a.reviewed_by_user_id or a.reviewed_by_user_id==row.owner_id
            or a.created_at<row.created_at or a.reviewed_at is None or a.reviewed_at<a.created_at or a.reviewed_at>timezone.now()
            or a.executed_at is not None or not a.approver_department or not a.approver_department.is_active
            or a.approver_department.code!="executive"
            or not isinstance(a.proposed_changes,dict) or type(a.proposed_changes.get("policy_version")) is not int
            or any(getattr(a,k)!=v for k,v in expected.items()) or not has_review_evidence(a)):
        return False
    try:
        for user in (a.requester_user,a.reviewed_by_user):
            current=_current(user)
            _validate(current,row.kind,row.payload)
    except (PermissionDenied,ValidationError):
        return False
    return True


def read_plan(actor, identifier):
    current=_current(actor)
    row=_load(current,_uuid(identifier))
    return {"id":str(row.pk),"revision":row.revision,"kind":row.kind,"title":row.title,
            "payload":row.payload,"reviewed":_reviewed(row)}


def target_progress(actor, identifier):
    current=_current(actor)
    row=_load(current,_uuid(identifier))
    if row.kind!=K.TARGET:
        raise ValidationError("Select a target revision.")
    result={"status":"unavailable","actual":None,"attainment_percent":None,"met":None,"review_signal":None}
    if not _reviewed(row) or GrowthPlan.objects.filter(series=row.series,revision__gt=row.revision).exists():
        return result
    data=row.payload
    period=_period(data["start"],data["end"])
    if period.end>timezone.now():
        return result
    observation=next((r for r in read_snapshot(current,data["metric"],period) if r["dimension"]==data["dimension"]),None)
    if not observation or observation["status"]!="measured" or observation["value"] is None:
        return result
    actual,target=observation["value"],Decimal(data["value"])
    if data["metric"] in COHORT_FAMILY and target_cohort_value(current,data["metric"],period) != actual:
        return result
    met=actual>=target if data["direction"]=="increase" else actual<=target
    # Ratio is descriptive actual / target, not a score; zero has no ratio.
    with localcontext() as context:
        context.prec = 64
        attainment = (actual*100/target).quantize(Decimal(".000001")) if target else None
    return {"status":"measured","actual":actual,"attainment_percent":attainment,
            "met":met,"review_signal":None if met else "iw14:target-review:"+str(row.pk),
            "calculated_at":observation["calculated_at"]}


def synthetic_variant(actor, identifier, synthetic_unit):
    """Pure reproducible test allocation; no user or workspace lookup/persistence."""
    current=_current(actor)
    row=_load(current,_uuid(identifier))
    if row.kind != K.EXPERIMENT or not isinstance(synthetic_unit,UUID) or synthetic_unit.version!=4:
        raise ValidationError("Synthetic UUID4 required.")
    digest=hashlib.sha256(("iw14-synthetic-v1:"+str(row.pk)+":"+str(synthetic_unit)).encode()).digest()
    return "A" if int.from_bytes(digest[:8],"big")%2==0 else "B"


def list_plans(actor):
    """Bounded authorized proposal preview, without review lookups or raw payloads."""
    current = _current(actor)
    rows = GrowthPlan.objects.filter(owner__isnull=False)
    if not current.is_superuser:
        rows = rows.exclude(kind=K.SPEND)
    result = []
    for row in rows.order_by("-created_at", "-pk")[:20]:
        try:
            _validate(current,row.kind,row.payload)
        except (PermissionDenied,ValidationError,ValueError,TypeError):
            continue
        result.append({"id":str(row.pk),"title":row.title,"kind":row.get_kind_display(),
                       "revision":row.revision,"created_at":row.created_at})
    return tuple(result)
