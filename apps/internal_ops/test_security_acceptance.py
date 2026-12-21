"""IW2.8: cross-module HTTP workflow acceptance using synthetic records."""
import csv
import io

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from apps.accounts.models import PhotographerProfile
from apps.billing.models import AIUsageAccount, AIUsageTransaction
from apps.notifications.models import Notification

from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()


class InternalSecurityAcceptanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("ai-operations", "finance", "engineering", "executive"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW28 {code}", code=f"iw28-{code}", department=dept)
            user = User.objects.create_user(email=f"iw28-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            profile = EmployeeProfile.objects.create(user=user, department=dept, role=role,
                employee_id=f"IW28-{code}", status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code] = profile
        cls.customer = User.objects.create_user(email="iw28-customer@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.photographer = PhotographerProfile.objects.create(user=cls.customer,
            display_name="IW28 Studio", business_name="IW28 Studio", slug="iw28-studio")
        cls.account, _ = AIUsageAccount.objects.get_or_create(photographer=cls.photographer)

    def login_client(self, code):
        client = Client()
        client.force_login(self.staff[code].user)
        return client

    def request_grant(self, client):
        response = client.post(reverse("internal_ops:request_ai_credit_grant"), {
            "photographer": self.photographer.pk, "units": "125", "reason": "PRIVATE-IW28-REASON"})
        self.assertEqual(response.status_code, 302)
        approval = ApprovalRequest.objects.get(kind=ApprovalRequest.Kind.AI_CREDITS)
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)
        return approval

    def test_grant_from_request_to_review_execution_and_export(self):
        requester = self.login_client("ai-operations")
        reviewer = self.login_client("finance")
        unrelated = self.login_client("engineering")
        executive = self.login_client("executive")
        approval = self.request_grant(requester)
        detail = reverse("internal_ops:approval_detail", args=[approval.reference])
        execute = reverse("internal_ops:approved_operation", args=[approval.reference])
        self.assertEqual(unrelated.get(detail).status_code, 404)
        self.assertEqual(unrelated.post(execute, {"note": "Denied"}).status_code, 404)
        self.assertEqual(reviewer.get(reverse("notifications:preview")).headers["X-Unread-Count"], "1")
        requester.post(detail, {"action": "approved", "note": "Self review"})
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)
        reviewer.post(detail, {"action": "approved", "note": "PRIVATE-IW28-REVIEW"})
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.APPROVED)
        self.account.refresh_from_db()
        self.assertEqual(self.account.purchased_balance, 0)
        requester.post(execute, {"note": "Self execution"})
        self.account.refresh_from_db()
        self.assertEqual(self.account.purchased_balance, 0)
        reviewer.post(execute, {"note": "PRIVATE-IW28-EXECUTION"})
        reviewer.post(execute, {"note": "Replay"})
        approval.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.EXECUTED)
        self.assertEqual(self.account.purchased_balance, 125)
        tx = AIUsageTransaction.objects.get(source_reference=approval.reference)
        self.assertEqual(tx.purchased_units, 125)
        event = InternalAuditEvent.objects.get(action="approval.request.executed", target_id=approval.reference)
        self.assertEqual(event.metadata["execution"]["ai_transaction_id"], tx.pk)
        self.assertEqual(unrelated.get(reverse("internal_ops:audit_detail", args=[event.pk])).status_code, 404)
        audit = reviewer.get(reverse("internal_ops:audit_detail", args=[event.pk]))
        self.assertContains(audit, "Executed approval request")
        self.assertNotContains(audit, "PRIVATE-IW28")
        self.assertEqual(reviewer.post(reverse("internal_ops:audit_export"), {"reason": "Denied"}).status_code, 403)
        result = executive.post(reverse("internal_ops:audit_export"), {
            "reason": "Acceptance verification", "q": approval.reference})
        self.assertEqual(result.status_code, 200)
        rows = list(csv.DictReader(io.StringIO(result.content.decode())))
        self.assertIn(str(event.pk), {row["event_id"] for row in rows})
        self.assertNotIn("PRIVATE-IW28", result.content.decode())
        self.assertTrue(InternalAuditEvent.objects.filter(action="audit.export.csv",
            metadata__row_count=len(rows), actor=self.staff["executive"]).exists())

    def test_revoked_reviewer_session_loses_all_internal_surfaces_but_not_customer_notice(self):
        requester = self.login_client("ai-operations")
        reviewer = self.login_client("finance")
        approval = self.request_grant(requester)
        notice = Notification.objects.get(recipient=self.staff["finance"].user,
            metadata__approval_reference=approval.reference)
        ordinary = Notification.objects.create(recipient=self.staff["finance"].user,
            title="Ordinary customer notice", message="Customer update")
        detail = reverse("internal_ops:approval_detail", args=[approval.reference])
        execute = reverse("internal_ops:approved_operation", args=[approval.reference])
        self.assertEqual(reviewer.get(detail).status_code, 200)
        self.assertEqual(reviewer.get(reverse("notifications:preview")).headers["X-Unread-Count"], "2")
        InternalRole.objects.filter(pk=self.staff["finance"].role_id).update(is_active=False)
        before = InternalAuditEvent.objects.count()
        for url in (detail, execute, reverse("internal_ops:dashboard"),
                    reverse("internal_ops:ai_operations"), reverse("internal_ops:billing_operations"),
                    reverse("internal_ops:audit")):
            self.assertEqual(reviewer.get(url).status_code, 403)
        self.assertEqual(reviewer.post(detail, {"action": "approved", "note": "Denied"}).status_code, 403)
        self.assertEqual(reviewer.post(execute, {"note": "Denied"}).status_code, 403)
        response = reviewer.get(reverse("notifications:preview"))
        self.assertEqual(response.headers["X-Unread-Count"], "1")
        self.assertContains(response, ordinary.title)
        self.assertNotContains(response, approval.reference)
        self.assertEqual(reviewer.post(reverse("notifications:mark-read", args=[notice.pk])).status_code, 404)
        approval.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)
        self.assertEqual(self.account.purchased_balance, 0)
        self.assertEqual(InternalAuditEvent.objects.count(), before)
