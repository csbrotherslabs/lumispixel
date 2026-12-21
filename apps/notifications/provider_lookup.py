"""Provider evidence lookup. No send or retry operations."""
import json
from datetime import timedelta
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from .brevo_transport import NoRedirect, recipients_allowed
from .brevo_webhook import digest, parse_event, persist_event
from .models import EmailAttempt, EmailDelivery
from .evidence import attempt_events
from .evidence_scan import candidate_page

ALIASES = {"sent": "request", "requests": "request", "hardBounces": "hard_bounce",
           "softBounces": "soft_bounce", "invalid": "invalid_email", "spamReports": "spam"}
FAILURES = {"hard_bounce", "blocked", "invalid_email", "error"}
TEMPORARY = {"deferred", "soft_bounce"}


def recipient_outcomes(attempt):
    """Return hash-keyed delivery outcomes for this attempt only."""
    result = {digest(r.strip().casefold()): "unknown" for r in attempt.delivery.recipients}
    if not attempt.provider_message_id:
        return result
    for event in attempt_events(attempt).order_by("occurred_at", "pk"):
        key = event.recipient_hash
        if key not in result:
            continue
        previous = result[key]
        if event.event == "delivered":
            result[key] = "delivered"
        elif previous != "delivered":
            if event.event in FAILURES:
                result[key] = "failed"
            elif previous != "failed":
                if event.event in TEMPORARY:
                    result[key] = "deferred"
                elif event.event == "request" and previous == "unknown":
                    result[key] = "accepted"
    return result


def fetch_evidence(attempt):
    if not settings.BREVO_API_KEY or not recipients_allowed(attempt.delivery.recipients):
        return 0
    tag = f"lp-{attempt.delivery.idempotency_key}-{attempt.number}"
    allowed = {r.strip().casefold() for r in attempt.delivery.recipients}
    params = {"days": 30, "limit": 100}
    if attempt.provider_message_id:
        params["messageId"] = attempt.provider_message_id
    else:
        params["tags"] = json.dumps([tag])
    request = Request("https://api.brevo.com/v3/smtp/statistics/events?" + urlencode(params),
        headers={"api-key": settings.BREVO_API_KEY, "Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        raw = response.read(1048577)
        if len(raw) > 1048576:
            raise ValueError("Provider response too large")
        rows = json.loads(raw)["events"]
    if not isinstance(rows, list) or len(rows) >= 100:
        raise ValueError("Incomplete provider evidence")
    parsed = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        message_id = row.get("messageId")
        if attempt.provider_message_id:
            if message_id != attempt.provider_message_id:
                continue
        elif row.get("tag") != tag:
            continue
        email = row.get("email")
        if not isinstance(email, str) or email.strip().casefold() not in allowed:
            continue
        try:
            stamp = parse_datetime(row["date"])
            if not stamp or stamp.utcoffset() is None or stamp < attempt.started_at - timedelta(minutes=5):
                continue
            item = parse_event({"event": ALIASES.get(row["event"], row["event"]),
                "email": email, "message-id": message_id,
                "ts_epoch": int(stamp.timestamp()*1000),
                "X-Mailin-custom": f"lp:{attempt.delivery.idempotency_key}:{attempt.number}"})
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if item:
            parsed.append(item)
    if len({item[2] for item in parsed}) > 1:
        return 0
    with transaction.atomic():
        for item in parsed:
            persist_event(item)
    return len(parsed)


def poll_provider():
    """Opt-in, one lookup per minute, with per-attempt cooldown."""
    import os
    if os.getenv("EMAIL_BREVO_POLL_ENABLED", "").lower() not in ("true", "1"):
        return 0
    if not cache.add("email:brevo:poll", 1, timeout=60):
        return 0
    now = timezone.now()
    attempts = EmailAttempt.objects.select_related("delivery").filter(
        transport="brevo", started_at__gte=now-timedelta(days=7),
        started_at__lte=now-timedelta(minutes=5),
        delivery__status__in=[EmailDelivery.Status.UNCERTAIN, EmailDelivery.Status.SENT])
    from django.db.models import F
    # Rotate bounded candidates; an incomplete early record cannot starve others.
    ids = candidate_page("provider_poll", attempts.filter(number=F("delivery__attempt_count")), 1)
    for attempt in attempts.filter(pk__in=ids):
        if not recipients_allowed(attempt.delivery.recipients):
            continue
        if all(v in ("delivered", "failed") for v in recipient_outcomes(attempt).values()):
            continue
        if not cache.add(f"email:brevo:attempt:{attempt.pk}", 1, timeout=3600):
            continue
        return fetch_evidence(attempt)
    return 0
