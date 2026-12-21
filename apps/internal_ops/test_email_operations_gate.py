from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from apps.notifications.models import EmailDelivery, EmailAttempt, BrevoEmailEvent
from apps.notifications.brevo_webhook import digest
from apps.internal_ops.models import InternalAuditEvent

class EmailOperationsGateTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(email="ops-admin@example.com", password="test-password",
            is_superuser=True, is_staff=True, account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.customer = User.objects.create_user(email="ops-customer@example.com", password="test-password",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.delivery = EmailDelivery.objects.create(idempotency_key="a"*64, event_key="gate",
            subject="private subject gate", plain_body="private body gate",
            recipients=["private-recipient@example.com", "other-recipient@example.com"], status="sent", attempt_count=1)
        self.attempt = EmailAttempt.objects.create(delivery=self.delivery, number=1,
            transport="brevo", started_at=timezone.now(), outcome="sent", provider_message_id="gate-message")
        BrevoEmailEvent.objects.create(delivery=self.delivery, fingerprint="b"*64,
            recipient_hash=digest("private-recipient@example.com"), event="delivered",
            provider_message_id="gate-message", occurred_at=1700000000000)
        self.detail = reverse("internal_ops:email_delivery_detail", args=[self.delivery.pk])
        self.lookup = reverse("internal_ops:email_reconcile_provider", args=[self.delivery.pk])
        self.dashboard = reverse("internal_ops:email_operations")
        cache.delete(f"email:manual-reconcile:{self.delivery.pk}")
        self.addCleanup(cache.delete, f"email:manual-reconcile:{self.delivery.pk}")

    def test_dashboard_and_partial_filter(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.dashboard, {"status": "partial_delivery", "q": self.delivery.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["metrics"]["partial_delivery"], 1)
        self.assertEqual(response.context["deliveries"].paginator.count, 1)
        self.assertContains(response, self.detail)
        self.assertNotContains(response, "private body gate")

    def test_detail_privacy(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.detail)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([r["outcome"] for r in response.context["recipients"]], ["delivered", "unknown"])
        for secret in ("private-recipient@example.com", "private subject gate", "private body gate"):
            self.assertNotContains(response, secret)

    @patch("apps.notifications.provider_lookup.fetch_evidence")
    def test_customer_cannot_access_operations(self, fetch):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.dashboard).status_code, 403)
        self.assertEqual(self.client.get(self.detail).status_code, 403)
        self.assertEqual(self.client.post(self.lookup).status_code, 403)
        fetch.assert_not_called()

    @patch("apps.notifications.provider_lookup.fetch_evidence", return_value=1)
    def test_lookup_post_only_audited_and_throttled(self, fetch):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.lookup).status_code, 405)
        self.assertRedirects(self.client.post(self.lookup), self.detail, fetch_redirect_response=False)
        self.assertRedirects(self.client.post(self.lookup), self.detail, fetch_redirect_response=False)
        fetch.assert_called_once()
        self.assertTrue(InternalAuditEvent.objects.filter(action="automation.email.provider_lookup",
            target_id=str(self.delivery.pk)).exists())
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.attempt_count, 1)

    @patch("apps.notifications.provider_lookup.fetch_evidence")
    def test_lookup_requires_csrf(self, fetch):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(self.lookup).status_code, 403)
        fetch.assert_not_called()


    def test_historical_error_strings_not_rendered(self):
        marker = "PRIVATE-DIAGNOSTIC-IW26B"
        EmailDelivery.objects.filter(pk=self.delivery.pk).update(status="uncertain", last_error=marker)
        EmailAttempt.objects.filter(pk=self.attempt.pk).update(error_code=marker)
        self.client.force_login(self.admin)
        for url in (self.detail, self.dashboard, reverse("internal_ops:email_exceptions")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, marker)
                self.assertIn("no-store", response.headers["Cache-Control"])
