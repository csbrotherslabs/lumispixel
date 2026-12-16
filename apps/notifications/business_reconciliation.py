"""Read-only business-to-outbox checks; never reconstruct a secret or resend."""
from datetime import timedelta
from django.db.models import Exists, OuterRef, Value, CharField, Count, Window
from django.db.models.functions import Cast, Concat, Substr
from django.utils import timezone
from apps.clients.models import ClientInvoice, Contract
from .models import EmailDelivery


def verification_prefix(users):
    # The outbox uses str(UUID). SQLite stores UUIDField as 32 hex digits.
    from django.db import connections

    key = Cast("pk", CharField())
    if not connections[users.db].features.has_native_uuid_field:
        key = Concat(
            Substr(key, 1, 8), Value("-"), Substr(key, 9, 4), Value("-"),
            Substr(key, 13, 4), Value("-"), Substr(key, 17, 4), Value("-"),
            Substr(key, 21, 12), output_field=CharField(),
        )
    return Concat(Value("account.verify:"), key, Value(":"))


def missing_email_queries(*, include_evidenced=False):
    # Recent cohort avoids treating all pre-outbox historical sends as missing.
    # Explicit deployment cutoff is required to enable these checks.
    from django.conf import settings
    from django.utils.dateparse import parse_datetime
    cutoff = parse_datetime(getattr(settings, "EMAIL_RECONCILIATION_START", "") or "")
    if not cutoff or timezone.is_naive(cutoff):
        return {}
    grace = timezone.now() - timedelta(minutes=15)
    invoices = ClientInvoice.objects.filter(sent_at__gte=cutoff, sent_at__lte=grace,
        status__in=[ClientInvoice.Status.SENT, ClientInvoice.Status.PARTIALLY_PAID, ClientInvoice.Status.PAID])
    invoices = invoices.annotate(expected_key=Concat(Value("invoice:"), Cast("photographer_id", CharField()), Value(":"), Cast("pk", CharField()), Value(":issue")))
    signed = Contract.objects.filter(status=Contract.Status.SIGNED, signed_at__gte=cutoff, signed_at__lte=grace)
    signed = signed.annotate(expected_key=Concat(Value("contract.signed:"), Cast("pk", CharField()), Value(":"), "review_token_digest"))
    review = Contract.objects.filter(status__in=[Contract.Status.SENT, Contract.Status.VIEWED], last_sent_at__gte=cutoff, last_sent_at__lte=grace)
    review = review.annotate(expected_key=Concat(Value("contract.review:"), Cast("pk", CharField()), Value(":"), "review_token_digest"))
    from django.contrib.auth import get_user_model
    from apps.marketplace.models import PlatformBooking
    from apps.dashboard.models import StudioMembership
    users = get_user_model().objects.filter(date_joined__gte=cutoff, date_joined__lte=grace,
        is_active=True, email_verified=False, account_status="pending_email_verification")
    users = users.annotate(expected_prefix=verification_prefix(users))
    bookings = PlatformBooking.objects.filter(created_at__gte=cutoff, created_at__lte=grace,
        acknowledged_at__isnull=True, verification_expires_at__gt=timezone.now(),
        session__status="tentative").annotate(expected_key=Concat(Value("booking.acknowledgment:"), Cast("pk", CharField())))
    studio = StudioMembership.objects.filter(status=StudioMembership.Status.INVITED,
        invitation_sent_at__gte=cutoff, invitation_sent_at__lte=grace,
        invitation_expires_at__gt=timezone.now()).annotate(expected_key=Concat(Value("studio.invite:"), Cast("pk", CharField()), Value(":"), "invitation_token_digest"))
    results = {kind: qs.annotate(has_email=Exists(EmailDelivery.objects.filter(event_key=OuterRef("expected_key"))))
            for kind, qs in (("invoice_issue", invoices), ("contract_signed", signed), ("contract_review", review), ("booking_acknowledgment", bookings), ("studio_invitation", studio))}
    results["account_verification"] = users.annotate(has_email=Exists(
        EmailDelivery.objects.filter(event_key__startswith=OuterRef("expected_prefix"))))
    from apps.dashboard.models import ProfessionalAssignmentEvent
    assignments = ProfessionalAssignmentEvent.objects.filter(email_expected=True, created_at__gte=cutoff, created_at__lte=grace).annotate(expected_key=Concat(Value("professional.assignment:"), Cast("pk", CharField())))
    results["professional_assignment"] = assignments.annotate(has_email=Exists(EmailDelivery.objects.filter(event_key=OuterRef("expected_key"))))
    return results if include_evidenced else {kind: qs.filter(has_email=False) for kind, qs in results.items()}

def snapshot():
    result = []
    for kind, qs in missing_email_queries().items():
        # Count matching records and sample their identifiers in a single query.
        rows = list(qs.order_by("pk").annotate(_matching=Window(Count("pk")))
                    .values_list("pk", "_matching")[:25])
        result.append({"kind": kind, "count": rows[0][1] if rows else 0,
                       "sample_ids": [pk for pk, _ in rows]})
    return result
