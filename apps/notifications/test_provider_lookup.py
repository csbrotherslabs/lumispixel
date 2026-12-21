import json
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import EmailDelivery, EmailAttempt
from .provider_lookup import fetch_evidence, recipient_outcomes, poll_provider

@override_settings(BREVO_API_KEY="mock", EMAIL_DEV_LIVE_ENABLED=True,
    EMAIL_DEV_RECIPIENT_ALLOWLIST=("a@example.com", "b@example.com"),
    EMAIL_BREVO_PRODUCTION_ENABLED=False)
class ProviderLookupTests(TestCase):
    def setUp(self):
        self.delivery = EmailDelivery.objects.create(idempotency_key="c"*64,
            event_key="lookup", subject="test", plain_body="test",
            recipients=["a@example.com", "b@example.com"], status="uncertain", attempt_count=1)
        self.attempt = EmailAttempt.objects.create(delivery=self.delivery, number=1,
            started_at=timezone.now(), transport="brevo", outcome="uncertain")
        self.tag = "lp-" + "c"*64 + "-1"

    def row(self, email, event="delivered", tag=None):
        return {"email": email, "event": event, "tag": tag or self.tag,
                "messageId": "<lookup@example.com>", "date": timezone.now().isoformat()}

    def response(self, opener, rows):
        opener.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps({"events": rows}).encode()

    @patch("apps.notifications.provider_lookup.build_opener")
    def test_tag_recovery(self, opener):
        self.response(opener, [self.row("a@example.com"), self.row("b@example.com", "requests")])
        self.assertEqual(fetch_evidence(self.attempt), 2)
        self.attempt.refresh_from_db()
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.status, "sent")
        self.assertCountEqual(recipient_outcomes(self.attempt).values(), ["delivered", "accepted"])

    @patch("apps.notifications.provider_lookup.build_opener")
    def test_wrong_tag_and_recipient_ignored(self, opener):
        self.response(opener, [self.row("a@example.com", tag="other"), self.row("other@example.com")])
        self.assertEqual(fetch_evidence(self.attempt), 0)

    @patch("apps.notifications.provider_lookup.build_opener")
    def test_conflicting_message_ids_ignored(self, opener):
        other = self.row("b@example.com")
        other["messageId"] = "<different@example.com>"
        self.response(opener, [self.row("a@example.com"), other])
        self.assertEqual(fetch_evidence(self.attempt), 0)

    @patch("apps.notifications.provider_lookup.build_opener")
    def test_incomplete_report_rejected(self, opener):
        self.response(opener, [self.row("a@example.com")]*100)
        with self.assertRaises(ValueError):
            fetch_evidence(self.attempt)

    @patch.dict("os.environ", {"EMAIL_BREVO_POLL_ENABLED": "False"})
    @patch("apps.notifications.provider_lookup.fetch_evidence")
    def test_poll_disabled(self, fetch):
        self.assertEqual(poll_provider(), 0)
        fetch.assert_not_called()
