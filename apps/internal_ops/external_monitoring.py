"""Authenticated write-only observation ingestion; independent of Celery and its lease."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone as utc
from uuid import UUID

from django.conf import settings
from django.db import transaction, DatabaseError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import DependencyHealthState, HealthObservation, MonitoringRun, ExternalEvidenceQuota
from .monitoring_db import database_budget
from .monitoring_contracts import configured, external_secret, registry, safe_metrics

MAX_BODY = 8192
SIGNATURE_WINDOW = 300
MAX_NEW_EVENTS_PER_MINUTE = 30
MAX_AGE = timedelta(hours=24)
REASONS = {"", "http_unavailable", "unexpected_response", "probe_failed", "collection_failed", "unsupported", "no_evidence"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def validate(body, source, now):
    data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    if not isinstance(data, dict) or set(data) != {"version", "environment", "source", "event_id", "observed_at", "readings"}:
        raise ValueError("invalid envelope")
    if type(data["version"]) is not int or data["version"] != 1 or data["source"] != source or data["environment"] != settings.GALLERY_STORAGE_ENVIRONMENT:
        raise ValueError("invalid scope")
    if not isinstance(data["event_id"], str):
        raise ValueError("invalid identity")
    event_id = UUID(data["event_id"])
    if str(event_id) != data["event_id"] or event_id.version != 4 or type(data["observed_at"]) is not int:
        raise ValueError("invalid identity")
    stamp = datetime.fromtimestamp(data["observed_at"], tz=utc.utc)
    if not now - MAX_AGE <= stamp <= now:
        raise ValueError("invalid time")
    contracts = {c.key: c for c in registry() if c.external_source == source and configured(c)}
    readings = data["readings"]
    if not isinstance(readings, list) or not 1 <= len(readings) <= len(contracts):
        raise ValueError("invalid readings")
    validated = []
    seen = set()
    for row in readings:
        if not isinstance(row, dict) or set(row) != {"key", "status", "latency_ms", "metrics", "reason"}:
            raise ValueError("invalid reading")
        key, status, latency, metrics, reason = (row[k] for k in ("key", "status", "latency_ms", "metrics", "reason"))
        if not isinstance(key, str) or key not in contracts or key in seen or not isinstance(reason, str) or reason not in REASONS:
            raise ValueError("invalid contract")
        seen.add(key)
        contract = contracts[key]
        if not isinstance(metrics, dict) or safe_metrics(contract, metrics) != metrics or any(type(v) is not int for v in metrics.values()):
            raise ValueError("invalid metrics")
        if contract.metric_labels:
            if status not in ("observed", "unavailable") or latency is not None:
                raise ValueError("invalid capacity state")
            if status == "observed" and set(metrics) != {k for k, _ in contract.metric_labels}:
                raise ValueError("incomplete measurement")
            if status == "unavailable" and metrics:
                raise ValueError("unavailable measurement")
            for numerator, denominator in (("available_bytes", "total_bytes"), ("used_bytes", "total_bytes"), ("used_connections", "connection_limit")):
                if numerator in metrics and not 0 <= metrics[numerator] <= metrics[denominator] or denominator in metrics and metrics[denominator] == 0:
                    raise ValueError("invalid denominator")
            if metrics.get("busy_basis_points", 0) > 10000:
                raise ValueError("invalid CPU")
        else:
            if status not in ("healthy", "unhealthy", "unavailable") or metrics:
                raise ValueError("invalid health state")
            if latency is not None and (type(latency) is not int or not 0 <= latency <= 120000 or status == "unavailable"):
                raise ValueError("invalid latency")
        validated.append((contract, status, latency, metrics, reason))
    return event_id, stamp, validated


@transaction.atomic
def store(source, event_id, stamp, readings, digest, now):
    with database_budget(statement_ms=3000):
        return _store(source,event_id,stamp,readings,digest,now)


def _store(source, event_id, stamp, readings, digest, now):
    from .incident_engine import locked_state, evaluate
    # The source lock bounds admission and serializes replay without Redis.
    minute = now.replace(second=0,microsecond=0)
    quota = ExternalEvidenceQuota.objects.select_for_update().get_or_create(source=source,defaults={"minute":minute})[0]
    key = f"external:{source}:{event_id}"
    existing = MonitoringRun.objects.filter(pk=key).values_list("evidence_digest",flat=True).first()
    if existing is not None:
        return "duplicate" if hmac.compare_digest(existing,digest) else "conflict"
    if quota.minute < minute:
        quota.minute,quota.accepted = minute,0
    if quota.accepted >= MAX_NEW_EVENTS_PER_MINUTE:
        return "rate_limited"
    quota.accepted += 1
    quota.save(update_fields=["minute","accepted"])
    run = MonitoringRun.objects.create(key=key,kind="external",status="succeeded",requested_at=now,
        started_at=now,finished_at=now,evidence_digest=digest)
    for contract, status, latency, metrics, reason in sorted(readings, key=lambda r: r[0].key):
        # All writers acquire the dependency policy lock before changing latest evidence.
        locked_state(contract.key)
        obs = HealthObservation.objects.create(run=run, dependency=contract.key, contract_version=contract.version,
            observed_at=stamp, source_observed_at=stamp, status=status, latency_ms=latency, metrics=metrics, reason=reason)
        state, created = DependencyHealthState.objects.select_for_update().get_or_create(
            dependency=contract.key, defaults={"observation": obs})
        accepted = created
        if not created:
            previous = state.observation
            if previous.contract_version != contract.version or previous.observed_at < stamp:
                state.observation = obs
                state.save(update_fields=["observation"])
                accepted = True
        if accepted:
            evaluate(contract, obs, now=now)
    return "accepted"


@csrf_exempt
@never_cache
@require_POST
def ingest_external_evidence(request):
    source = request.headers.get("X-IW11-Source", "")
    secret = external_secret(source)
    if not secret:
        return JsonResponse({"status": "unavailable"}, status=404)
    if not request.is_secure():
        return JsonResponse({"status": "rejected"}, status=403)
    try:
        length = int(request.META.get("CONTENT_LENGTH", "0"))
        if not 0 < length <= MAX_BODY:
            return JsonResponse({"status": "rejected"}, status=413)
        if request.content_type != "application/json":
            return JsonResponse({"status": "rejected"}, status=415)
        body = request.read(MAX_BODY + 1)
        if len(body) != length:
            return JsonResponse({"status": "rejected"}, status=400)
        sent = request.headers.get("X-IW11-Timestamp", "")
        signature = request.headers.get("X-IW11-Signature", "")
        now = timezone.now()
        if len(sent) != 10 or not sent.isascii() or not sent.isdigit() or abs(now.timestamp()-int(sent)) > SIGNATURE_WINDOW or len(signature) != 64 or not signature.isascii():
            return JsonResponse({"status": "rejected"}, status=403)
        expected = hmac.new(secret.encode(), source.encode()+b"\n"+sent.encode()+b"\n"+body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            return JsonResponse({"status": "rejected"}, status=403)
        event_id, stamp, readings = validate(body, source, now)
    except (ValueError, TypeError, KeyError, OverflowError, OSError, RecursionError):
        return JsonResponse({"status": "rejected"}, status=400)
    try:
        result = store(source, event_id, stamp, readings, hashlib.sha256(body).hexdigest(), now)
    except DatabaseError:
        return JsonResponse({"status":"unavailable"},status=503)
    response = JsonResponse({"status": result}, status={"conflict":409,"rate_limited":429}.get(result,200))
    if result == "rate_limited":
        response["Retry-After"] = "60"
    return response
