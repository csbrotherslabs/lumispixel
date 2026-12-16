"""Read-only operational metrics; outbox records and provider events are distinct units."""
from datetime import timedelta

from django.db.models import Count, Exists, OuterRef, Q, Subquery, IntegerField, Value, Case, When, F, BooleanField
from django.utils import timezone
from django.db.models.functions import Coalesce
from django.db.models import Func
from apps.notifications.models import EmailAttempt

from apps.notifications.models import BrevoEmailEvent, EmailDelivery

PERIODS = (1, 7, 30, 90)
FAILURE_EVENTS = ("hard_bounce", "blocked", "invalid_email", "error")
FILTERS = ("all", "accepted", "delivered", "partial_delivery", "deferred", "provider_failure", "complaint", "pending", "sending", "retry", "uncertain", "dead", "cancelled", "expired")


class RecipientArrayLength(Func):
    """Count JSON array elements on both supported test/database engines."""
    function = "jsonb_array_length"
    output_field = IntegerField()
    arity = 1

    def as_sqlite(self, compiler, connection, **extra_context):
        return super().as_sql(
            compiler, connection, function="json_array_length", **extra_context
        )


def delivery_rows(days, now=None):
    now = now or timezone.now()
    # Only evidence belonging to the current Brevo attempt is eligible.
    duplicate = EmailAttempt.objects.filter(transport="brevo", provider_message_id=OuterRef("provider_message_id")).exclude(pk=OuterRef("pk"))
    attempt = EmailAttempt.objects.filter(delivery_id=OuterRef("pk"),
        number=OuterRef("attempt_count"), transport="brevo").exclude(provider_message_id="").filter(~Exists(duplicate))
    rows = EmailDelivery.objects.filter(created_at__gte=now-timedelta(days=days),
        created_at__lte=now).annotate(current_message_id=Subquery(attempt.values("provider_message_id")[:1]))
    events = BrevoEmailEvent.objects.filter(delivery_id=OuterRef("pk"),
        provider_message_id=OuterRef("current_message_id"))
    delivered = events.filter(event="delivered").order_by().values("delivery_id").annotate(
        n=Count("recipient_hash", distinct=True)).values("n")
    return rows.annotate(
        recipient_count=RecipientArrayLength("recipients"),
        delivered_count=Coalesce(Subquery(delivered, output_field=IntegerField()), Value(0)),
        has_deferred=Exists(events.filter(event__in=("deferred", "soft_bounce"))),
        has_failure=Exists(events.filter(event__in=FAILURE_EVENTS)),
        has_complaint=Exists(events.filter(event="spam")),
    ).annotate(has_delivery=Case(When(recipient_count__gt=0, delivered_count=F("recipient_count"), then=Value(True)), default=Value(False), output_field=BooleanField()))



def filtered_rows(rows, status):
    predicates = {
        "accepted": Q(status="sent"),
        "delivered": Q(has_delivery=True),
        "partial_delivery": Q(delivered_count__gt=0, has_delivery=False),
        "deferred": Q(has_deferred=True),
        "provider_failure": Q(has_failure=True),
        "complaint": Q(has_complaint=True),
        "dead": Q(status__in=["dead", "failed"]),
    }
    if status in predicates:
        return rows.filter(predicates[status])
    if status in ("pending", "sending", "retry", "uncertain", "cancelled", "expired"):
        return rows.filter(status=status)
    return rows


def email_snapshot(days, now=None):
    now = now or timezone.now()
    rows = delivery_rows(days, now)
    counts = rows.aggregate(
        cancelled=Count("pk", filter=Q(status="cancelled")),
        expired=Count("pk", filter=Q(status="expired")),
        total=Count("pk"),
        accepted=Count("pk", filter=Q(status="sent")),
        delivered=Count("pk", filter=Q(has_delivery=True)),
        deferred=Count("pk", filter=Q(has_deferred=True)),
        provider_failure=Count("pk", filter=Q(has_failure=True)),
        complaint=Count("pk", filter=Q(has_complaint=True)),
        pending=Count("pk", filter=Q(status="pending")),
        sending=Count("pk", filter=Q(status="sending")),
        retry=Count("pk", filter=Q(status="retry")),
        uncertain=Count("pk", filter=Q(status="uncertain")),
        dead=Count("pk", filter=Q(status__in=["dead", "failed"])),
        brevo_accepted=Count("pk", filter=Q(status="sent", current_message_id__isnull=False)),
        partial_delivery=Count("pk", filter=Q(delivered_count__gt=0, has_delivery=False)),
        accepted_delivered=Count("pk", filter=Q(status="sent", has_delivery=True)),
    )
    accepted_delivered = counts.pop("accepted_delivered")
    counts["delivery_evidence_rate"] = round(100*accepted_delivered/counts["brevo_accepted"], 1) if counts["brevo_accepted"] else None
    events = BrevoEmailEvent.objects.filter(received_at__gte=now-timedelta(days=days), received_at__lte=now)
    event_counts = events.aggregate(total=Count("pk"), unmatched=Count("pk", filter=Q(delivery__isnull=True)))
    event_types = list(events.order_by("event").values("event").annotate(total=Count("pk")))
    backlog = EmailDelivery.objects.aggregate(
        uncertain=Count("pk", filter=Q(status="uncertain")),
        dead=Count("pk", filter=Q(status__in=["dead", "failed"])),
        overdue=Count("pk", filter=Q(status__in=["pending", "retry"], created_at__lt=now-timedelta(minutes=15)) &
                      (Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lt=now-timedelta(minutes=15)))),
    )
    return counts, event_counts, event_types, backlog
