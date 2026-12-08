from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.internal_ops.models import SupportTicket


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
