from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, connections
from django.http import Http404
from django.test import Client, RequestFactory, TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.core.support_context import new_submission_token, new_reply_token
from apps.internal_ops.models import SupportTicket, SupportTicketAttachment, SupportTicketComment, SupportNotificationEvent
from apps.internal_ops.public_media import serve_public_media
from apps.internal_ops.support_notification_events import record_event, process_event
from apps.notifications.models import EmailDelivery


def user(email):
    User = get_user_model()
    return User.objects.create_user(email=email, password="hc6-test-password",
        account_status=User.AccountStatus.ACTIVE, email_verified=True)


def ticket(owner):
    return SupportTicket.objects.create(requester=owner, category="technical",
        subject="Support issue", description="Need help.")


class SupportHardeningTests(TestCase):
    def setUp(self):
        self.owner = user("hc6-owner@example.com")
        self.client.force_login(self.owner)

    def test_local_storage_and_legacy_debug_media_are_private(self):
        with TemporaryDirectory() as temp:
            public, private = Path(temp) / "public", Path(temp) / "private"
            with override_settings(MEDIA_ROOT=public, PRIVATE_MEDIA_ROOT=private, USER_UPLOAD_STORAGE_BACKEND="local"):
                case = ticket(self.owner)
                attachment = SupportTicketAttachment.objects.create(ticket=case,
                    file=SimpleUploadedFile("report.txt", b"private"), original_name="report.txt", size_bytes=7)
                name = attachment.file.name
                self.assertTrue((private / name).is_file())
                self.assertFalse((public / name).exists())
                with self.assertRaises(NotImplementedError):
                    _ = attachment.file.url
                legacy = public / name
                legacy.parent.mkdir(parents=True)
                legacy.write_bytes(b"private")
                request = RequestFactory().get("/media/" + name)
                with self.assertRaises(Http404):
                    serve_public_media(request, name, document_root=public)
                ordinary = public / "ordinary.txt"
                ordinary.write_bytes(b"ordinary")
                response = serve_public_media(request, "ordinary.txt", document_root=public)
                self.assertEqual(b"".join(response.streaming_content), b"ordinary")
                # Direct view response is not a test-client streaming wrapper.
                # Close its file directly, without emitting request_finished.
                for closer in response._resource_closers:
                    closer()
                download = self.client.get(reverse("support_attachment_download", args=[case.reference, attachment.pk]))
                self.assertEqual(b"".join(download.streaming_content), b"private")

    def test_verified_legacy_migration_and_collision(self):
        with TemporaryDirectory() as temp:
            public, private = Path(temp) / "public", Path(temp) / "private"
            with override_settings(MEDIA_ROOT=public, PRIVATE_MEDIA_ROOT=private, USER_UPLOAD_STORAGE_BACKEND="local"):
                case = ticket(self.owner)
                name = f"support-attachments/{case.reference}/legacy.txt"
                SupportTicketAttachment.objects.create(ticket=case, file=name, original_name="legacy.txt", size_bytes=6)
                source = public / name
                source.parent.mkdir(parents=True)
                source.write_bytes(b"legacy")
                target = private / name
                call_command("migrate_support_attachments_private", stdout=StringIO())
                self.assertFalse(target.exists())
                call_command("migrate_support_attachments_private", apply=True, stdout=StringIO())
                self.assertEqual(target.read_bytes(), b"legacy")
                self.assertTrue(source.exists())
                target.write_bytes(b"wrong")
                with self.assertRaises(CommandError):
                    call_command("migrate_support_attachments_private", apply=True, remove_legacy=True, stdout=StringIO())
                self.assertTrue(source.exists())
                target.write_bytes(b"legacy")
                call_command("migrate_support_attachments_private", apply=True, remove_legacy=True, stdout=StringIO())
                self.assertFalse(source.exists())
                self.assertEqual(target.read_bytes(), b"legacy")

    def test_reply_token_cannot_cross_ticket_or_action(self):
        first, second = ticket(self.owner), ticket(self.owner)
        token = new_reply_token(self.owner, first)
        for case, action in ((second, "reply"), (first, "reopen")):
            response = self.client.post(reverse("support_ticket_detail", args=[case.reference]),
                {"reply_token": token, "action": action, "body": "Wrong scope"})
            self.assertContains(response, "Your reply form expired")
        self.assertFalse(SupportTicketComment.objects.exists())

    def test_staff_message_replay_creates_one_comment_and_event(self):
        case = ticket(self.owner)
        admin = get_user_model().objects.create_superuser(email="hc6-admin@example.com", password="test-password")
        self.client.force_login(admin)
        url = reverse("internal_ops:ticket_detail", args=[case.reference])
        token = self.client.get(url).context["staff_reply_token"]
        with patch("apps.internal_ops.ticket_views.attempt_event"):
            for _ in range(2):
                self.assertEqual(self.client.post(url, {"action": "reply", "body": "We can help.",
                    "reply_token": token}).status_code, 302)
        self.assertEqual(case.comments.count(), 1)
        self.assertEqual(case.notification_events.count(), 1)

    def test_history_query_count_is_bounded_with_large_cohort(self):
        ticket(self.owner)
        url = reverse("support_help_center") + "?tab=requests"
        with CaptureQueriesContext(connection) as baseline:
            self.assertEqual(self.client.get(url).status_code, 200)
        SupportTicket.objects.bulk_create([SupportTicket(requester=self.owner, category="technical",
            subject="Another request", description="Issue") for _ in range(200)])
        with CaptureQueriesContext(connection) as expanded:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["recent_tickets"]), 15)
        self.assertEqual(response.context["ticket_page"].paginator.count, 201)
        self.assertLessEqual(len(expanded), len(baseline) + 3)

    def test_unread_replies_with_equal_timestamps(self):
        case = ticket(self.owner)
        staff = get_user_model().objects.create_superuser(email="hc6-watermark@example.com", password="test-password")
        first = SupportTicketComment.objects.create(ticket=case, author_user=staff, body="First")
        url = reverse("support_ticket_detail", args=[case.reference])
        self.client.get(url)
        second = SupportTicketComment.objects.create(ticket=case, author_user=staff, body="Second")
        SupportTicketComment.objects.filter(pk=second.pk).update(created_at=first.created_at)
        history = self.client.get(reverse("support_help_center"), {"tab": "requests"})
        self.assertTrue(history.context["recent_tickets"][0].has_unread)
        self.client.get(url)
        case.refresh_from_db()
        self.assertEqual(case.customer_last_read_comment_id, second.pk)
        history = self.client.get(reverse("support_help_center"), {"tab": "requests"})
        self.assertFalse(history.context["recent_tickets"][0].has_unread)

    def test_csrf_is_required_for_ticket_and_reply_mutation(self):
        case = ticket(self.owner)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse("support_help_center"), {"category": "technical",
            "description": "No CSRF"}).status_code, 403)
        self.assertEqual(client.post(reverse("support_ticket_detail", args=[case.reference]),
            {"body": "No CSRF"}).status_code, 403)
        self.assertEqual(SupportTicket.objects.count(), 1)
        self.assertFalse(case.comments.exists())


@skipUnlessDBFeature("has_select_for_update")
class SupportConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = user("hc6-concurrent@example.com")

    def parallel(self, operation):
        barrier = Barrier(2)
        def run(index):
            try:
                barrier.wait(timeout=15)
                return operation(index)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(run, i) for i in range(2)]
            return [future.result(timeout=45) for future in futures]

    def clients(self):
        clients = [Client(), Client()]
        for client in clients:
            client.force_login(self.owner)
        return clients

    def test_simultaneous_intake_replay_creates_one_request(self):
        clients = self.clients()
        payload = {"category": "technical", "description": "Simultaneous submission",
                   "submission_token": new_submission_token(self.owner)}
        with patch("apps.core.support_views.attempt_event"):
            results = self.parallel(lambda i: clients[i].post(reverse("support_help_center"), payload).url)
        self.assertEqual(results[0], results[1])
        case = SupportTicket.objects.get(requester=self.owner)
        self.assertEqual(case.notification_events.count(), 1)

    def test_simultaneous_reply_replay_creates_one_message(self):
        clients, case = self.clients(), ticket(self.owner)
        url = reverse("support_ticket_detail", args=[case.reference])
        payload = {"body": "Simultaneous reply", "reply_token": new_reply_token(self.owner, case)}
        with patch("apps.core.support_views.attempt_event"):
            results = self.parallel(lambda i: clients[i].post(url, payload).status_code)
        self.assertEqual(results, [302, 302])
        self.assertEqual(case.comments.count(), 1)
        self.assertEqual(case.notification_events.count(), 1)

    def test_simultaneous_workers_queue_once(self):
        case = ticket(self.owner)
        event = record_event(case, "created")
        with patch("apps.notifications.tasks.deliver_transactional_email.delay"):
            results = self.parallel(lambda i: process_event(event.pk))
        self.assertEqual(results, ["queued", "queued"])
        event.refresh_from_db()
        self.assertEqual(event.attempts, 1)
        self.assertEqual(EmailDelivery.objects.filter(event_key=f"support.created.customer:{case.pk}").count(), 1)
