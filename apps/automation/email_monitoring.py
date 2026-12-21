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


def _postgres_counts(days, now):
    """Aggregate the current attempt and its evidence once per delivery.

    Keep duplicate detection global, including attempts outside the cohort.
    The lateral aggregate returns one row even when there are no events.
    """
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT count(*) AS total,
                count(*) FILTER (WHERE status = 'cancelled') AS cancelled,
                count(*) FILTER (WHERE status = 'expired') AS expired,
                count(*) FILTER (WHERE status = 'sent') AS accepted,
                count(*) FILTER (WHERE complete) AS delivered,
                count(*) FILTER (WHERE deferred) AS deferred,
                count(*) FILTER (WHERE failed) AS provider_failure,
                count(*) FILTER (WHERE complaint) AS complaint,
                count(*) FILTER (WHERE status = 'pending') AS pending,
                count(*) FILTER (WHERE status = 'sending') AS sending,
                count(*) FILTER (WHERE status = 'retry') AS retry,
                count(*) FILTER (WHERE status = 'uncertain') AS uncertain,
                count(*) FILTER (WHERE status IN ('dead', 'failed')) AS dead,
                count(*) FILTER (WHERE status = 'sent' AND bound) AS brevo_accepted,
                count(*) FILTER (WHERE delivered_count > 0 AND NOT complete) AS partial_delivery,
                count(*) FILTER (WHERE status = 'sent' AND complete) AS accepted_delivered
            FROM (
                SELECT d.status, a.id IS NOT NULL AS bound, evidence.*,
                       (evidence.delivered_count > 0 AND
                        evidence.delivered_count = jsonb_array_length(d.recipients)) AS complete
                FROM notifications_emaildelivery d
                LEFT JOIN LATERAL (
                    SELECT current_attempt.id, current_attempt.provider_message_id
                    FROM notifications_emailattempt current_attempt
                    WHERE current_attempt.delivery_id = d.id AND current_attempt.number = d.attempt_count
                      AND current_attempt.transport = 'brevo' AND current_attempt.provider_message_id <> ''
                      AND NOT EXISTS (
                          SELECT 1 FROM notifications_emailattempt other
                          WHERE other.provider_message_id = current_attempt.provider_message_id
                            AND other.transport = 'brevo' AND other.id <> current_attempt.id
                      )
                    LIMIT 1
                ) a ON true
                CROSS JOIN LATERAL (
                    SELECT count(DISTINCT e.recipient_hash) FILTER (WHERE e.event = 'delivered') AS delivered_count,
                           bool_or(e.event IN ('deferred', 'soft_bounce')) AS deferred,
                           bool_or(e.event = ANY(%s)) AS failed,
                           bool_or(e.event = 'spam') AS complaint
                    FROM notifications_brevoemailevent e
                    WHERE e.delivery_id = d.id AND e.provider_message_id = a.provider_message_id
                ) evidence
                WHERE d.created_at BETWEEN %s AND %s
            ) cohort
        """, [list(FAILURE_EVENTS), now - timedelta(days=days), now])
        return dict(zip((field.name for field in cursor.description), cursor.fetchone()))


def _orm_counts(days, now):
    return delivery_rows(days, now).aggregate(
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


def email_snapshot(days, now=None):
    from django.db import connection

    now = now or timezone.now()
    counts = _postgres_counts(days, now) if connection.vendor == "postgresql" else _orm_counts(days, now)
    accepted_delivered = counts.pop("accepted_delivered")
    counts["delivery_evidence_rate"] = round(100*accepted_delivered/counts["brevo_accepted"], 1) if counts["brevo_accepted"] else None
    events = BrevoEmailEvent.objects.filter(received_at__gte=now-timedelta(days=days), received_at__lte=now)
    event_types = list(events.order_by("event").values("event").annotate(
        total=Count("*"), unmatched=Count("pk", filter=Q(delivery__isnull=True))))
    event_counts = {"total": sum(row["total"] for row in event_types),
                    "unmatched": sum(row.pop("unmatched") for row in event_types)}
    backlog = EmailDelivery.objects.filter(status__in=("uncertain", "dead", "failed", "pending", "retry")).aggregate(
        uncertain=Count("pk", filter=Q(status="uncertain")),
        dead=Count("pk", filter=Q(status__in=["dead", "failed"])),
        overdue=Count("pk", filter=Q(status__in=["pending", "retry"], created_at__lt=now-timedelta(minutes=15)) &
                      (Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lt=now-timedelta(minutes=15)))),
    )
    return counts, event_counts, event_types, backlog
