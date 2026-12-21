"""Revocation, historic notification minimization and diagnostic privacy."""
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.core.public_navigation_data import load_public_navigation
from apps.notifications.models import Notification
from apps.notifications.templatetags.notification_tags import unread_notifications
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole, SupportTicket, SystemAlert

User = get_user_model()


class InternalNotificationVisibilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.engineering = Department.objects.get(code="engineering")
        cls.finance = Department.objects.get(code="finance")
        cls.role = InternalRole.objects.create(name="IW26B Engineer", code="iw26b-engineer", department=cls.engineering)
        cls.user = User.objects.create_user(email="iw26b-employee@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.employee = EmployeeProfile.objects.create(user=cls.user, department=cls.engineering,
            role=cls.role, employee_id="IW26B-EMP", status=EmployeeProfile.Status.ACTIVE)
        cls.customer = User.objects.create_user(email="iw26b-customer@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.approval = ApprovalRequest.objects.create(requester_user=cls.customer,
            approver_department=cls.engineering, kind=ApprovalRequest.Kind.OTHER,
            title="Internal request", reason="Test")
        cls.ticket = SupportTicket.objects.create(requester=cls.customer, category=SupportTicket.Category.TECHNICAL,
            subject="Internal case", description="Test", queue=cls.engineering, assignee=cls.employee)
        cls.alert = SystemAlert.objects.create(key="platform.database", title="PRIVATE-SYSTEM-TITLE-IW26B",
            message="PRIVATE-SYSTEM-DETAIL-IW26B", component="PRIVATE-SYSTEM-COMPONENT-IW26B",
            metadata={"provider_url": "PRIVATE-SYSTEM-METADATA-IW26B"})
        cls.approval_notice = Notification.objects.create(recipient=cls.user, title="PRIVATE-APPROVAL-IW26B",
            message="PRIVATE-DECISION-IW26B", action_url=reverse("internal_ops:approval_detail", args=[cls.approval.reference]),
            metadata={"approval_reference": cls.approval.reference})
        cls.support_notice = Notification.objects.create(recipient=cls.user, title="PRIVATE-TICKET-IW26B",
            message="PRIVATE-TICKET-MESSAGE-IW26B", action_url=reverse("internal_ops:ticket_detail", args=[cls.ticket.reference]),
            metadata={"support_ticket_reference": cls.ticket.reference, "internal_support": True})
        cls.system_notice = Notification.objects.create(recipient=cls.user, title="PRIVATE-ALERT-IW26B",
            message="PRIVATE-ALERT-MESSAGE-IW26B", action_url=reverse("internal_ops:system"),
            metadata={"system_alert_key": cls.alert.key, "system_alert_id": cls.alert.pk})
        cls.ordinary = Notification.objects.create(recipient=cls.user, title="Normal customer notice",
            message="Customer reply", action_url="/resources/help-center/tickets/example/",
            metadata={"support_ticket_reference": cls.ticket.reference})
        cls.unknown = Notification.objects.create(recipient=cls.user, title="PRIVATE-UNCLASSIFIED-IW26B",
            action_url="/internal/unknown/", message="Unclassified")

    def setUp(self):
        self.client.force_login(self.user)

    def assert_notice_ids(self, expected):
        response = self.client.get(reverse("notifications:index"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual({n.pk for n in response.context["page_obj"]}, {n.pk for n in expected})
        self.assertEqual(response.context["unread_count"], len(expected))
        self.assertIn("no-store", response.headers["Cache-Control"])
        response = self.client.get(reverse("notifications:preview"))
        self.assertEqual({n.pk for n in response.context["notifications"]}, {n.pk for n in expected})
        self.assertEqual(response.headers["X-Unread-Count"], str(len(expected)))

    def test_authorized_notices_have_minimal_text_and_canonical_links(self):
        self.assert_notice_ids([self.approval_notice, self.support_notice, self.system_notice, self.ordinary])
        for route in ("notifications:index", "notifications:preview"):
            response = self.client.get(reverse(route))
            self.assertNotContains(response, "PRIVATE-")
            self.assertContains(response, "Normal customer notice")
            for row in (self.approval_notice, self.support_notice, self.system_notice):
                self.assertContains(response, row.action_url)

    def test_reassignment_and_rerouting_remove_historical_notices(self):
        SupportTicket.objects.filter(pk=self.ticket.pk).update(assignee=None)
        ApprovalRequest.objects.filter(pk=self.approval.pk).update(approver_department=self.finance)
        self.assert_notice_ids([self.system_notice, self.ordinary])
        for row in (self.approval_notice, self.support_notice):
            for action in ("notifications:mark-read", "notifications:dismiss"):
                self.assertEqual(self.client.post(reverse(action, args=[row.pk])).status_code, 404)
        self.assertEqual(Notification.objects.filter(pk__in=[self.approval_notice.pk, self.support_notice.pk]).count(), 2)

    def test_role_revocation_excludes_internal_notices_from_all_counts_and_mutations(self):
        InternalRole.objects.filter(pk=self.role.pk).update(is_active=False)
        self.assert_notice_ids([self.ordinary])
        response = self.client.post(reverse("notifications:mark-all-read"), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.json(), {"unread_count": 0})
        self.ordinary.refresh_from_db()
        self.assertTrue(self.ordinary.is_read)
        self.assertEqual(Notification.objects.filter(pk__in=[self.approval_notice.pk, self.support_notice.pk,
            self.system_notice.pk], is_read=False).count(), 3)

    def test_deleted_profile_and_public_navigation_counts_fail_closed(self):
        # Former employees retain their normal customer notifications.
        self.employee.delete()
        self.assert_notice_ids([self.ordinary])
        request = RequestFactory().get("/")
        request.user = User.objects.get(pk=self.user.pk)
        request.resolver_match = type("Match", (), {"view_name": "core:index"})()
        self.assertEqual(load_public_navigation(request)["unread"], 1)
        self.assertEqual(unread_notifications({"request": request}), 1)

    def test_public_and_internal_navigation_counts_follow_current_role(self):
        for expected in (4, 1):
            request = RequestFactory().get("/")
            request.user = User.objects.get(pk=self.user.pk)
            request.resolver_match = type("Match", (), {"view_name": "core:index"})()
            self.assertEqual(load_public_navigation(request)["unread"], expected)
            request = RequestFactory().get("/internal/")
            request.user = User.objects.get(pk=self.user.pk)
            self.assertEqual(unread_notifications({"request": request}), expected)
            InternalRole.objects.filter(pk=self.role.pk).update(is_active=False)

    def test_system_alert_projection_excludes_raw_fields_and_disables_cache(self):
        response = self.client.get(reverse("internal_ops:system"))
        self.assertContains(response, "Database connectivity")
        self.assertNotContains(response, "PRIVATE-SYSTEM-")
        self.assertIn("no-store", response.headers["Cache-Control"])
        row = response.context["alerts"][0]
        self.assertEqual(row["pk"], self.alert.pk)
        self.assertNotIn("metadata", row)
