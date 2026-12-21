"""Opt-in PostgreSQL test. Never seed a development or production database."""
from time import perf_counter

from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from apps.automation.email_monitoring import _orm_counts, _postgres_counts, delivery_rows, email_snapshot
from apps.notifications.models import BrevoEmailEvent, EmailAttempt, EmailDelivery
from .iw3_fixtures import assert_test_database


class EmailScaleAcceptance(TransactionTestCase):
    def test_current_attempt_cohorts(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        models = (EmailDelivery, EmailAttempt, BrevoEmailEvent)
        self.assertFalse(any(model.objects.exists() for model in models))
        with connection.cursor() as cursor:
            for start in range(1, 1_000_001, 50_000):
                bounds = [start, start + 49_999]
                cursor.execute("""
                    INSERT INTO notifications_emaildelivery
                        (id, idempotency_key, event_key, subject, plain_body, html_body, recipients,
                         status, lifecycle_kind, lifecycle_context, sensitive, encrypted_payload,
                         supersession_scope, attempt_count, attempt_limit, failure_kind, last_error,
                         created_at, sent_at)
                    SELECT i, md5(i::text), 'synthetic:' || i, '', '', '', '["a@example.invalid"]',
                           'sent', '', '{}', false, '', '', 1, 6, '', '',
                           now() - i * interval '10 seconds', now() - i * interval '10 seconds'
                    FROM generate_series(%s, %s) i
                """, bounds)
                cursor.execute("""
                    INSERT INTO notifications_emailattempt
                        (delivery_id, number, started_at, finished_at, outcome, transport,
                         provider_message_id, error_code)
                    SELECT id, 1, created_at, sent_at, 'sent', 'brevo', 'mid-' || id, ''
                    FROM notifications_emaildelivery WHERE id BETWEEN %s AND %s
                """, bounds)
            for start in range(1, 6_100_001, 50_000):
                cursor.execute("""
                    INSERT INTO notifications_brevoemailevent
                        (fingerprint, delivery_id, event, provider_message_id, recipient_hash,
                         occurred_at, received_at)
                    SELECT md5(i::text), j, CASE WHEN i <= 1000000 THEN 'delivered' ELSE 'request' END,
                           'mid-' || j, encode(sha256('a@example.invalid'::bytea), 'hex'), 1000 + i,
                           now() - j * interval '10 seconds'
                    FROM generate_series(%s, %s) i
                    CROSS JOIN LATERAL (SELECT (i - 1) %% 1000000 + 1 j) mapping
                """, [start, start + 49_999])
            for model in models:
                cursor.execute("ANALYZE " + connection.ops.quote_name(model._meta.db_table))
        self.assertEqual([model.objects.count() for model in models], [1_000_000, 1_000_000, 6_100_000])
        now = timezone.now()
        for days in (1, 7, 90):
            page = delivery_rows(days, now).only("pk", "created_at", "status").order_by("-created_at", "-pk")[:50]
            for _ in range(3):
                started = perf_counter()
                self.assertEqual(sum(item.has_delivery for item in page.all()), 50)
                print(f"IW12 days={days} page_ms={(perf_counter() - started) * 1000:.1f}", flush=True)
            for _ in range(2):
                started = perf_counter()
                counts = email_snapshot(days, now)[0]
                print(f"IW12 days={days} report_ms={(perf_counter() - started) * 1000:.1f}", flush=True)
                self.assertGreater(counts["total"], 0)
                self.assertEqual(counts["total"], counts["accepted"])
                self.assertEqual(counts["total"], counts["delivered"])
                self.assertEqual(counts["delivery_evidence_rate"], 100)
            if days <= 7:
                self.assertEqual(_orm_counts(days, now), _postgres_counts(days, now))
