"""Bounded recovery of provider evidence; never submits an email."""
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone
from .brevo_webhook import ACCEPTED, digest
from .models import BrevoEmailEvent, EmailAttempt, EmailDelivery
from .evidence_scan import candidate_page
from .evidence import acceptance_complete
from .suppression import observe


def reconcile_provider_events(limit=100):
    # Only consider evidence with a known provider message ID. Unknown external
    # events must not starve later recoverable records.
    known = EmailAttempt.objects.filter(transport="brevo",
        provider_message_id=OuterRef("provider_message_id"))
    ids = candidate_page("unlinked", BrevoEmailEvent.objects.filter(delivery__isnull=True)
        .filter(Exists(known)), limit)
    linked = 0
    for pk in ids:
        with transaction.atomic():
            event = BrevoEmailEvent.objects.filter(pk=pk, delivery__isnull=True).first()
            if not event:
                continue
            matches = list(EmailAttempt.objects.filter(transport="brevo",
                provider_message_id=event.provider_message_id).values_list("delivery_id", "number")[:2])
            if len(matches) != 1:
                continue
            delivery = EmailDelivery.objects.select_for_update().get(pk=matches[0][0])
            expected = {digest(r.strip().casefold()) for r in delivery.recipients}
            if event.recipient_hash not in expected:
                continue
            changed = BrevoEmailEvent.objects.filter(pk=pk, delivery__isnull=True).update(delivery=delivery)
            linked += changed
            if changed:
                event.delivery = delivery
                attempt = delivery.attempt_history.filter(number=matches[0][1], transport="brevo",
                    provider_message_id=event.provider_message_id).first()
                observe(event, attempt)
    # Independently recover current uncertain attempts, including events linked
    # before a worker interruption. Historical attempts cannot change state.
    candidates = EmailAttempt.objects.filter(transport="brevo",
        delivery_id=OuterRef("pk"), number=OuterRef("attempt_count")).exclude(provider_message_id="")
    ids = candidate_page("uncertain", EmailDelivery.objects.filter(status=EmailDelivery.Status.UNCERTAIN)
        .filter(Exists(candidates)), limit)
    recovered = 0
    for pk in ids:
        with transaction.atomic():
            delivery = EmailDelivery.objects.select_for_update().filter(pk=pk,
                status=EmailDelivery.Status.UNCERTAIN).first()
            if not delivery:
                continue
            attempt = delivery.attempt_history.filter(number=delivery.attempt_count,
                transport="brevo").exclude(provider_message_id="").first()
            if not attempt:
                continue
            if EmailAttempt.objects.filter(transport="brevo",
                    provider_message_id=attempt.provider_message_id).exclude(pk=attempt.pk).exists():
                continue
            if not acceptance_complete(attempt):
                continue
            now = timezone.now()
            delivery.status = EmailDelivery.Status.SENT
            delivery.sent_at = now
            delivery.next_attempt_at = None
            delivery.last_error = ""
            delivery.failure_kind = ""
            delivery.save(update_fields=["status", "sent_at", "next_attempt_at", "last_error", "failure_kind"])
            EmailAttempt.objects.filter(pk=attempt.pk).update(outcome="sent", finished_at=now, error_code="")
            recovered += 1
    return {"linked": linked, "recovered": recovered}
