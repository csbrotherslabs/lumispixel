from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from django.urls import reverse

from apps.internal_ops.models import InternalAuditEvent, SupportTicket, SupportTicketAttachment, SupportTicketComment


class SimplifiedHelpCenterTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(email="hc-owner@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.other = User.objects.create_user(email="hc-other@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.url = reverse("support_help_center")
        self.client.force_login(self.user)

    @patch("apps.core.support_views.notify_ticket_created")
    def test_submit_without_subject_or_url(self, notify):
        response = self.client.post(self.url, {"category": "technical", "description": "Photos do not load."})
        ticket = SupportTicket.objects.get(requester=self.user)
        self.assertEqual(ticket.subject, "Technical issue request")
        self.assertEqual(ticket.description, "Photos do not load.")
        self.assertRedirects(response, reverse("support_ticket_detail", args=[ticket.reference]), fetch_redirect_response=False)
        notify.assert_called_once()

    @patch("apps.core.support_views.notify_ticket_created")
    def test_safety_category_creates_support_ticket_not_investigation(self, notify):
        from apps.internal_ops.iw13_models import SafetyReferral, TrustSafetyCase
        response = self.client.post(self.url, {"category": "safety", "description": "Report a safety concern."})
        ticket = SupportTicket.objects.get(requester=self.user)
        self.assertEqual(ticket.category, SupportTicket.Category.SAFETY)
        self.assertRedirects(response, reverse("support_ticket_detail", args=[ticket.reference]),
                             fetch_redirect_response=False)
        self.assertFalse(SafetyReferral.objects.exists())
        self.assertFalse(TrustSafetyCase.objects.exists())
        notify.assert_called_once()

    @patch("apps.core.support_views.notify_ticket_created")
    def test_invalid_category_or_empty_description_does_not_create_ticket(self, notify):
        for payload in ({"category": "invalid", "description": "Problem"}, {"category": "technical", "description": " "}):
            response = self.client.post(self.url, payload)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(SupportTicket.objects.filter(requester=self.user).exists())
        notify.assert_not_called()

    def test_history_is_private_and_paginated(self):
        for index in range(16):
            SupportTicket.objects.create(requester=self.user, category="technical",
                subject=f"Request {index}", description="My request")
        foreign = SupportTicket.objects.create(requester=self.other, category="billing",
            subject="Foreign confidential request", description="Private")
        contact = self.client.get(self.url)
        self.assertContains(contact, "Submit Request")
        self.assertNotContains(contact, 'name="subject"')
        self.assertIsNone(contact.context["ticket_page"])
        history = self.client.get(self.url, {"tab": "requests"})
        self.assertEqual(history.context["ticket_page"].paginator.count, 16)
        self.assertEqual(len(history.context["recent_tickets"]), 15)
        self.assertNotContains(history, foreign.reference)
        self.assertIn("no-store", history["Cache-Control"])
        second = self.client.get(self.url, {"tab": "requests", "page": 2})
        self.assertEqual(len(second.context["recent_tickets"]), 1)
        self.assertEqual(self.client.get(reverse("support_ticket_detail", args=[foreign.reference])).status_code, 404)

    def test_guest_cannot_submit(self):
        self.client.logout()
        self.assertContains(self.client.get(self.url), "Sign in to contact support")
        response = self.client.post(self.url, {"category": "technical", "description": "Problem"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(SupportTicket.objects.exists())

    @patch("apps.core.support_views.notify_ticket_created")
    def test_hc3_replay_returns_original_ticket_without_duplicate_notification(self, notify):
        token = self.client.get(self.url).context["submission_token"]
        payload = {"category": "technical", "description": "Same request",
                   "submission_token": token}
        first = self.client.post(self.url, payload)
        second = self.client.post(self.url, payload)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(first.url, second.url)
        self.assertEqual(SupportTicket.objects.filter(requester=self.user).count(), 1)
        notify.assert_called_once()
        self.assertEqual(InternalAuditEvent.objects.filter(action="support.intake.created").count(), 1)

    @patch("apps.core.support_views.notify_ticket_created")
    def test_hc3_submission_token_cannot_cross_accounts(self, notify):
        token = self.client.get(self.url).context["submission_token"]
        self.client.force_login(self.other)
        response = self.client.post(self.url, {"category": "technical",
            "description": "Replay", "submission_token": token})
        self.assertContains(response, "Your submission expired")
        self.assertFalse(SupportTicket.objects.exists())
        notify.assert_not_called()

    @patch("apps.core.support_views.notify_ticket_created")
    def test_hc3_diagnostics_are_coarse_and_sanitized(self, notify):
        session = self.client.session
        session["support_workspace_context"] = {"uid": str(self.user.pk),
            "studio_id": 42, "at": timezone.now().timestamp(), "page": ""}
        session.save()
        source = "https://lumispixel.com/photographer/workspace/studios/42/galleries/7/?token=SECRET#secret"
        token = self.client.get(self.url, HTTP_REFERER=source).context["submission_token"]
        response = self.client.post(self.url, {"category": "technical",
            "description": "Broken page", "submission_token": token,
            "related_url": source, "studio_id": 999},
            HTTP_USER_AGENT="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Safari/605.1 Mobile")
        self.assertEqual(response.status_code, 302)
        ticket = SupportTicket.objects.get(requester=self.user)
        self.assertEqual(ticket.related_url, source.split("?")[0])
        record = InternalAuditEvent.objects.get(action="support.intake.created")
        data = record.metadata["diagnostics"]
        self.assertEqual(data, {"browser": "Safari", "os": "iOS", "device": "Mobile",
            "page": ticket.related_url, "studio_id": 42})
        self.assertNotIn("SECRET", str(record.metadata))
        self.assertNotIn("Safari/605.1", str(record.metadata))
        self.assertNotIn("support_workspace_context", self.client.session)

    def test_hc3_unsafe_related_urls_are_discarded(self):
        from .support_context import safe_related_url
        from django.test import RequestFactory
        request = RequestFactory().get(self.url)
        for source in ("https://evil.example/photographer/workspace/",
                       "https://lumispixel.com/accounts/reset/secret/",
                       "https://lumispixel.com/photographer/workspace/galleries/secret/",
                       "https://lumispixel.com@evil.example/pricing/"):
            self.assertEqual(safe_related_url(request, source), "")

    @patch("apps.core.support_views.notify_ticket_created", side_effect=RuntimeError("mail unavailable"))
    def test_hc3_notification_failure_does_not_break_confirmation(self, notify):
        token = self.client.get(self.url).context["submission_token"]
        response = self.client.post(self.url, {"category": "technical",
            "description": "Need help", "submission_token": token})
        self.assertEqual(response.status_code, 302)
        ticket = SupportTicket.objects.get(requester=self.user)
        self.assertEqual(response.url, reverse("support_ticket_detail", args=[ticket.reference]))
        notify.assert_called_once()

    @patch("apps.core.support_views.notify_ticket_created")
    def test_hc3_rejects_spoofed_binary_and_multiple_attachments(self, notify):
        for files in (SimpleUploadedFile("fake.png", b"not an image"),
                      [SimpleUploadedFile("one.txt", b"hello"), SimpleUploadedFile("two.txt", b"world")]):
            response = self.client.post(self.url, {"category": "technical",
                "description": "Need help", "attachment": files})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(SupportTicket.objects.exists())
        notify.assert_not_called()

    def test_hc3_attachment_visibility_and_download_headers(self):
        ticket = SupportTicket.objects.create(requester=self.user, category="technical",
            subject="Help", description="Problem")
        comment = SupportTicketComment.objects.create(ticket=ticket, body="Internal note", is_internal=True)
        public = SupportTicketAttachment.objects.create(ticket=ticket,
            file=f"support-attachments/{ticket.reference}/public.txt", original_name="public.txt",
            content_type="text/html", size_bytes=5)
        private = SupportTicketAttachment.objects.create(ticket=ticket, comment=comment,
            file=f"support-attachments/{ticket.reference}/private.txt", original_name="private.txt",
            size_bytes=5, is_internal=False)
        wrong_key = SupportTicketAttachment.objects.create(ticket=ticket,
            file="support-attachments/example/public.txt", original_name="public.txt", size_bytes=5)
        def url(attachment):
            return reverse("support_attachment_download", args=[ticket.reference, attachment.pk])
        # The internal comment cannot become public through inconsistent attachment metadata.
        with patch("django.db.models.fields.files.FieldFile.open") as opened:
            self.assertEqual(self.client.get(url(private)).status_code, 404)
            self.assertEqual(self.client.get(url(wrong_key)).status_code, 404)
            opened.assert_not_called()
        with patch("django.db.models.fields.files.FieldFile.open", return_value=BytesIO(b"hello")):
            response = self.client.get(url(public))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/octet-stream")
            self.assertEqual(response["X-Content-Type-Options"], "nosniff")
            self.assertIn("attachment", response["Content-Disposition"])
            self.assertIn("no-store", response["Cache-Control"])
            # Exhaust the test client's streaming wrapper so request_finished
            # cannot retire the shared PostgreSQL TestCase connection.
            self.assertEqual(b"".join(response.streaming_content), b"hello")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url(public)).status_code, 404)

    def _hc4_ticket(self, **kwargs):
        return SupportTicket.objects.create(requester=self.user, category="technical",
            **({"subject": "Gallery issue", "description": "Photos missing"} | kwargs))

    def test_hc4_search_status_and_private_history(self):
        active = self._hc4_ticket()
        resolved = self._hc4_ticket(subject="Resolved issue", status=SupportTicket.Status.RESOLVED)
        SupportTicket.objects.create(requester=self.other, category="technical",
            subject="Gallery issue", description="Photos missing")
        response = self.client.get(self.url, {"tab": "requests", "q": "missing", "status": "active"})
        self.assertEqual([ticket.pk for ticket in response.context["recent_tickets"]], [active.pk])
        self.assertContains(response, active.reference)
        self.assertNotContains(response, resolved.reference)
        response = self.client.get(self.url, {"tab": "requests", "q": resolved.reference, "status": "resolved"})
        self.assertEqual([ticket.pk for ticket in response.context["recent_tickets"]], [resolved.pk])

    def test_hc4_unread_staff_replies_are_persistent_and_private(self):
        ticket = self._hc4_ticket()
        detail = reverse("support_ticket_detail", args=[ticket.reference])
        SupportTicketComment.objects.create(ticket=ticket, author_user=self.user, body="Customer reply")
        SupportTicketComment.objects.create(ticket=ticket, body="Private note", is_internal=True)
        def history():
            return self.client.get(self.url, {"tab": "requests"}).context["recent_tickets"][0]
        self.assertFalse(history().has_unread)
        SupportTicketComment.objects.create(ticket=ticket, author_user=self.other, body="Staff response")
        self.assertTrue(history().has_unread)
        response = self.client.get(detail)
        self.assertContains(response, "Staff response")
        self.assertContains(response, "LumisPixel Support")
        self.assertNotContains(response, "Private note")
        ticket.refresh_from_db()
        self.assertIsNotNone(ticket.customer_last_read_at)
        self.assertFalse(history().has_unread)
        self.client.logout()
        self.client.force_login(self.user)
        self.assertFalse(history().has_unread)
        SupportTicketComment.objects.create(ticket=ticket, author_user=self.other, body="New staff reply")
        self.assertTrue(history().has_unread)

    def test_hc4_conversation_pagination_excludes_internal_notes(self):
        ticket = self._hc4_ticket()
        detail = reverse("support_ticket_detail", args=[ticket.reference])
        comments = [SupportTicketComment.objects.create(ticket=ticket, author_user=self.other,
            body=f"Reply {i:02d}") for i in range(27)]
        SupportTicketComment.objects.create(ticket=ticket, body="Internal message", is_internal=True)
        older = self.client.get(detail, {"page": 2})
        self.assertEqual([comment.pk for comment in older.context["conversation"]], [c.pk for c in comments[:2]])
        ticket.refresh_from_db()
        self.assertIsNone(ticket.customer_last_read_at)
        latest = self.client.get(detail)
        self.assertEqual([comment.pk for comment in latest.context["conversation"]], [c.pk for c in comments[2:]])
        self.assertContains(latest, "Load older messages")
        self.assertNotContains(latest, "Internal message")
        ticket.refresh_from_db()
        self.assertEqual(ticket.customer_last_read_at, comments[-1].created_at)

    @patch("apps.core.support_views.notify_customer_reply")
    def test_hc4_reopen_resolved_ticket(self, notify):
        ticket = self._hc4_ticket(status=SupportTicket.Status.RESOLVED, resolved_at=timezone.now())
        detail = reverse("support_ticket_detail", args=[ticket.reference])
        self.assertContains(self.client.get(detail), "Reopen Request")
        self.assertEqual(self.client.post(detail, {"action": "reopen"}).status_code, 302)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, SupportTicket.Status.OPEN)
        self.assertIsNone(ticket.resolved_at)
        self.assertEqual(ticket.comments.count(), 1)
        self.assertTrue(InternalAuditEvent.objects.filter(action="support.customer.reopened", target_id=ticket.reference).exists())
        notify.assert_called_once()
        response = self.client.post(detail, {"action": "reopen"})
        self.assertContains(response, "Only resolved requests can be reopened")
        self.assertEqual(ticket.comments.count(), 1)

    @patch("apps.core.support_views.notify_customer_reply")
    def test_hc4_closed_and_foreign_requests_cannot_be_changed(self, notify):
        ticket = self._hc4_ticket(status=SupportTicket.Status.CLOSED)
        detail = reverse("support_ticket_detail", args=[ticket.reference])
        for action in ("reply", "reopen"):
            response = self.client.post(detail, {"action": action, "body": "Still need help"})
            self.assertContains(response, "This request is closed")
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(detail, {"action": "reply", "body": "Unauthorized"}).status_code, 404)
        self.assertEqual(ticket.comments.count(), 0)
        notify.assert_not_called()

    @patch("apps.core.support_views.notify_customer_reply")
    def test_hc4_reply_updates_activity_and_reopens_waiting_or_resolved(self, notify):
        for status in (SupportTicket.Status.OPEN, SupportTicket.Status.WAITING_CUSTOMER, SupportTicket.Status.RESOLVED):
            ticket = self._hc4_ticket(status=status, resolved_at=timezone.now() if status == SupportTicket.Status.RESOLVED else None)
            # Windows clock granularity can give creation and reply the same
            # timestamp. Seed historical activity instead of relying on elapsed
            # wall-clock time between two immediately consecutive operations.
            before = timezone.now() - timedelta(minutes=5)
            SupportTicket.objects.filter(pk=ticket.pk).update(updated_at=before)
            detail = reverse("support_ticket_detail", args=[ticket.reference])
            self.assertEqual(self.client.post(detail, {"body": "Here are more details"}).status_code, 302)
            ticket.refresh_from_db()
            self.assertGreater(ticket.updated_at, before)
            self.assertGreaterEqual(ticket.updated_at, ticket.comments.get().created_at)
            self.assertEqual(ticket.status, SupportTicket.Status.OPEN)
            self.assertIsNone(ticket.resolved_at)
            self.assertEqual(ticket.comments.get().author_user_id, self.user.pk)
        self.assertEqual(notify.call_count, 3)

    @patch("apps.core.support_views.notify_customer_reply")
    def test_hc4_invalid_reply_preserves_draft(self, notify):
        ticket = self._hc4_ticket()
        detail = reverse("support_ticket_detail", args=[ticket.reference])
        response = self.client.post(detail, {"body": "My draft", "attachment": SimpleUploadedFile("fake.png", b"invalid")})
        self.assertContains(response, "The attachment contents do not match its file type")
        self.assertEqual(response.context["reply_body"], "My draft")
        self.assertEqual(ticket.comments.count(), 0)
        notify.assert_not_called()


    def test_premium_help_center_preserves_native_form_controls(self):
        response = self.client.get(self.url)
        self.assertContains(response, "hc-premium-page")
        self.assertContains(response, "help_center_premium.css")
        self.assertContains(response, 'class="hc-premium-category-icon"', count=11)
        self.assertContains(response, 'name="submission_token"')
        self.assertContains(response, 'name="category"', count=11)
        self.assertContains(response, 'value="safety"', count=1)
        self.assertContains(response, "Trust &amp; safety concern", count=1)
        self.assertContains(response, '<i class="bi bi-shield-exclamation"></i>', count=1)
        # The shared page head also contains a meta description tag.
        self.assertContains(response, '<textarea name="description"', count=1)
        self.assertContains(response, 'name="attachment"', count=1)
        history = self.client.get(self.url, {"tab": "requests"})
        self.assertContains(history, '<select id="hc4-status" name="status">')
        self.assertContains(history, "No requests yet")
        ticket = SupportTicket.objects.create(requester=self.user, category="technical",
            subject="Need help", description="Issue")
        detail = self.client.get(reverse("support_ticket_detail", args=[ticket.reference]))
        self.assertContains(detail, "help_center_premium.css")
        self.assertContains(detail, 'name="body"')
