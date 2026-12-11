"""Audit scope, safe projection and controlled download contracts."""
import csv
import io
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .audit_permissions import csv_cell, visible_audit_events
from .models import ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()


class AuditSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("customer-support", "finance", "engineering", "human-resources", "executive", "marketing"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW27 {code}", code=f"iw27-{code}", department=dept)
            user = User.objects.create_user(email=f"iw27-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            profile = EmployeeProfile.objects.create(user=user, department=dept, role=role,
                employee_id=f"IW27-{code}", status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code] = (user, profile)
        cls.admin = User.objects.create_superuser(email="iw27-admin@example.com", password="test-pass-123")
        cls.customer = InternalAuditEvent.objects.create(actor=cls.staff["customer-support"][1],
            category="customer", action="internal.customer.view", target_type="accounts.User",
            target_id="customer-identifier", summary="PRIVATE-SUMMARY-IW27",
            reason="PRIVATE-REASON-IW27", metadata={"customer_email": "PRIVATE-EMAIL-IW27",
                "units": 23, "delivery_id": "PRIVATE-INVALID-IW27", "superuser": False})
        cls.access = InternalAuditEvent.objects.create(actor=cls.staff["engineering"][1],
            category="access", action="internal.dashboard.view", target_type="internal_workspace",
            summary="PRIVATE-ACCESS-IW27")
        cls.unknown = InternalAuditEvent.objects.create(category="security", action="PRIVATE-UNKNOWN-ACTION-IW27",
            target_type="private_target", target_id="PRIVATE-TARGET-IW27", summary="PRIVATE-UNKNOWN-IW27")
        cls.automation = InternalAuditEvent.objects.create(category="system", action="automation.email.resolve",
            target_type="email_delivery", target_id="42", summary="PRIVATE-AUTOMATION-IW27")
        cls.approval = ApprovalRequest.objects.create(requester_user=cls.staff["finance"][0],
            requester=cls.staff["finance"][1], approver_department=cls.staff["finance"][1].department,
            kind=ApprovalRequest.Kind.AI_CREDITS, title="Credit request", reason="Test",
            target_type="photographer_profile", target_id="1")
        cls.credit = InternalAuditEvent.objects.create(category="ai", action="internal.ai.credit_grant.execute",
            target_type="photographer_profile", target_id="1", summary="PRIVATE-CREDIT-IW27",
            metadata={"approval_reference": cls.approval.reference, "units": 100})

    def login(self, code):
        self.client.force_login(self.staff[code][0])

    def test_category_and_record_scope_positive_authorization(self):
        expected = {
            "customer-support": {self.customer.pk},
            "finance": {self.credit.pk},
            "engineering": {self.access.pk},
            "human-resources": set(),
            "executive": {self.customer.pk, self.access.pk, self.credit.pk},
            "marketing": set(),
        }
        for code, ids in expected.items():
            with self.subTest(code=code):
                self.login(code)
                response = self.client.get(reverse("internal_ops:audit"))
                self.assertEqual({row["pk"] for row in response.context["events"]}, ids)
                self.assertEqual(response.context["event_count"], len(ids))
                for row in (self.customer, self.credit, self.access, self.unknown, self.automation):
                    detail = self.client.get(reverse("internal_ops:audit_detail", args=[row.pk]))
                    self.assertEqual(detail.status_code, 200 if row.pk in ids else 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("internal_ops:audit_detail", args=[self.unknown.pk])).status_code, 200)

    def test_projection_and_search_do_not_expose_historical_private_text(self):
        self.login("customer-support")
        response = self.client.get(reverse("internal_ops:audit_detail", args=[self.customer.pk]))
        self.assertContains(response, "Viewed customer account")
        self.assertNotContains(response, "PRIVATE-")
        self.assertEqual(response.context["event"]["metadata"], {"units": 23, "superuser": False})
        self.assertNotIn("reason", response.context["event"])
        response = self.client.get(reverse("internal_ops:audit"), {"q": "PRIVATE-REASON-IW27"})
        self.assertEqual(response.context["events"], [])
        response = self.client.get(reverse("internal_ops:audit"), {"q": self.customer.target_id})
        self.assertEqual([row["pk"] for row in response.context["events"]], [self.customer.pk])
        response = self.client.get(reverse("internal_ops:dashboard"))
        self.assertNotContains(response, "PRIVATE-")
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.reason, "PRIVATE-REASON-IW27")

    def test_export_requires_capability_post_reason_and_csrf(self):
        url = reverse("internal_ops:audit_export")
        self.login("customer-support")
        self.assertNotContains(self.client.get(reverse("internal_ops:audit")), "Export CSV")
        self.assertEqual(self.client.post(url, {"reason": "Denied"}).status_code, 403)
        self.login("executive")
        self.assertContains(self.client.get(reverse("internal_ops:audit")), "Export CSV")
        self.assertEqual(self.client.get(url).status_code, 405)
        for reason in ("", " ", "x" * 501):
            self.assertEqual(self.client.post(url, {"reason": reason}).status_code, 400)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.staff["executive"][0])
        self.assertEqual(csrf_client.post(url, {"reason": "No CSRF"}).status_code, 403)
        self.assertFalse(InternalAuditEvent.objects.filter(action="audit.export.csv").exists())

    def test_filtered_export_uses_projection_and_records_actual_count(self):
        self.login("executive")
        response = self.client.post(reverse("internal_ops:audit_export"),
            {"reason": "Quarterly review", "category": "customer"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.headers["X-Audit-Export-Truncated"], "false")
        rows = list(csv.DictReader(io.StringIO(response.content.decode())))
        self.assertEqual([row["event_id"] for row in rows], [str(self.customer.pk)])
        self.assertNotIn("PRIVATE-", response.content.decode())
        self.assertNotIn("reason", rows[0])
        event = InternalAuditEvent.objects.get(action="audit.export.csv")
        self.assertEqual(event.reason, "Quarterly review")
        self.assertEqual(event.metadata["row_count"], 1)
        self.assertFalse(event.metadata["truncated"])

    def test_formula_neutralization_on_all_csv_cells(self):
        for value in ("=1+1", "+1", "-1", "@SUM(A1)", "  =1", "\tvalue", "\rvalue", "\nvalue"):
            self.assertEqual(csv_cell(value), "'" + value)
        self.assertEqual(csv_cell("LP-123"), "LP-123")
        InternalAuditEvent.objects.filter(pk=self.customer.pk).update(target_id=" =1+1")
        self.client.force_login(self.admin)
        response = self.client.post(reverse("internal_ops:audit_export"), {"reason": "CSV safety", "category": "customer"})
        row = next(csv.DictReader(io.StringIO(response.content.decode())))
        self.assertEqual(row["target_id"], "' =1+1")

    def test_export_cap_reports_truncation_and_logs_rows(self):
        InternalAuditEvent.objects.bulk_create([
            InternalAuditEvent(category="customer", action="internal.customer.view", target_type="accounts.User",
                               target_id=str(i), summary="Synthetic row") for i in range(5000)
        ])
        self.client.force_login(self.admin)
        response = self.client.post(reverse("internal_ops:audit_export"), {"reason": "Bounded export", "category": "customer"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Audit-Export-Truncated"], "true")
        self.assertEqual(len(list(csv.DictReader(io.StringIO(response.content.decode())))), 5000)
        event = InternalAuditEvent.objects.get(action="audit.export.csv")
        self.assertEqual(event.metadata["row_count"], 5000)
        self.assertTrue(event.metadata["truncated"])

    @patch("apps.internal_ops.governance_views.record_audit", side_effect=RuntimeError("Audit unavailable"))
    def test_export_fails_closed_if_evidence_write_fails(self, record):
        self.client.force_login(self.admin)
        client = Client(raise_request_exception=False)
        client.force_login(self.admin)
        response = client.post(reverse("internal_ops:audit_export"), {"reason": "Failure test"})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("Content-Disposition", response.headers)
        record.assert_called_once()

    def test_raw_django_admin_is_superuser_read_only(self):
        from django.contrib.auth.models import Permission
        user = self.staff["executive"][0]
        User.objects.filter(pk=user.pk).update(is_staff=True)
        user.refresh_from_db()
        for model in ("internalauditevent", "approvalrequest", "systemalert"):
            user.user_permissions.add(Permission.objects.get(content_type__app_label="internal_ops",
                codename=f"view_{model}"))
        self.client.force_login(user)
        for model in ("internalauditevent", "approvalrequest", "systemalert"):
            self.assertEqual(self.client.get(reverse(f"admin:internal_ops_{model}_changelist")).status_code, 403)
        self.client.force_login(self.admin)
        url = reverse("admin:internal_ops_internalauditevent_change", args=[self.customer.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {"summary": "Changed"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("admin:internal_ops_internalauditevent_delete",
            args=[self.customer.pk]), {"post": "yes"}).status_code, 403)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.summary, "PRIVATE-SUMMARY-IW27")
