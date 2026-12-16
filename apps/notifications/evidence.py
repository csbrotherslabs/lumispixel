"""Attempt-scoped evidence contracts; acceptance never implies delivery."""
import hashlib
from datetime import timedelta
from django.db import connection
from django.utils import timezone
from .models import EmailAttempt


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def recipient_hashes(delivery):
    return {digest(r.strip().casefold()) for r in delivery.recipients}


def unique_message(attempt, message_id=None):
    message_id = message_id or attempt.provider_message_id
    return bool(message_id and not EmailAttempt.objects.filter(transport="brevo",
        provider_message_id=message_id).exclude(pk=attempt.pk).exists())


def reserve_message(attempt, message_id):
    """Serialize first bindings across deliveries until the caller commits.

    Both writers lock the delivery first. PostgreSQL READ COMMITTED takes
    a fresh snapshot for the ownership check after waiting for the lock.
    SQLite serializes writes and rejects stale read-to-write upgrades.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("Provider binding requires an atomic transaction")
    if not message_id or attempt.transport != "brevo":
        return False
    if attempt.provider_message_id and attempt.provider_message_id != message_id:
        return False
    if connection.vendor == "postgresql" and not attempt.provider_message_id:
        key = hashlib.sha256(("iw12:brevo:" + message_id).encode()).digest()[:8]
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [int.from_bytes(key, "big", signed=True)])
    return unique_message(attempt, message_id)


def attempt_events(attempt):
    if attempt.transport != "brevo" or not unique_message(attempt):
        return attempt.delivery.brevo_events.none()
    return attempt.delivery.brevo_events.filter(provider_message_id=attempt.provider_message_id,
        recipient_hash__in=recipient_hashes(attempt.delivery))


def has_submission_evidence(attempt):
    """Conservative recovery veto, not proof of successful delivery.

    A recorded provider message identity alone prevents replay, even if the
    callback is missing or the ID conflicts with another attempt. Correlated
    events also prevent replay. Definitive failures without such evidence
    remain subject to the other recovery eligibility checks.
    """
    return bool(attempt.provider_message_id or attempt_events(attempt).exists())


def acceptance_complete(attempt):
    expected = recipient_hashes(attempt.delivery)
    accepted = set(attempt_events(attempt).filter(event__in=("request", "delivered")).values_list("recipient_hash", flat=True))
    return bool(expected and expected <= accepted)


def credible_timestamp(attempt, event):
    return (int((attempt.started_at - timedelta(minutes=5)).timestamp()*1000)
            <= event.occurred_at <= int((timezone.now()+timedelta(minutes=5)).timestamp()*1000))
