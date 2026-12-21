"""Data minimization and read-only operational display contracts."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile
from apps.ai_engine.models import AIJob
from apps.billing.models import AIUsageAccount, AIUsagePeriod, AIUsageTransaction, Subscription
from apps.galleries.models import Gallery
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole

User = get_user_model()


class OperationalProjectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = {}
        for code in ("ai-operations", "engineering", "customer-support", "executive"):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=f"IW26 {code}", code=f"iw26-{code}", department=dept)
            user = User.objects.create_user(email=f"iw26-{code}@example.com", password="test-pass-123",
                account_status=User.AccountStatus.ACTIVE, email_verified=True)
            EmployeeProfile.objects.create(user=user, department=dept, role=role,
                employee_id=f"IW26-{code}", status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code] = user
        cls.owner = User.objects.create_user(email="private-contact-iw26@example.com", password="test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.photographer = PhotographerProfile.objects.create(user=cls.owner, display_name="Private Owner IW26",
            business_name="Confidential Studio IW26", slug="iw26-studio")
        cls.gallery = Gallery.objects.create(photographer=cls.photographer, name="Private Wedding IW26",
            slug="iw26-wedding", storage_used=2048)
        cls.job = AIJob.objects.create(photographer=cls.photographer, gallery=cls.gallery,
            task_type=AIJob.TaskType.FACE_DETECTION, status=AIJob.Status.FAILED,
            error_summary="PRIVATE-WORKER-ERROR-IW26", error_details="PRIVATE-WORKER-DETAIL-IW26")
        cls.account, _ = AIUsageAccount.objects.get_or_create(photographer=cls.photographer)
        cls.transaction = AIUsageTransaction.objects.create(account=cls.account,
            kind=AIUsageTransaction.Kind.PURCHASE_GRANT, purchased_units=13,
            idempotency_key="iw26-ledger", source_reference="PRIVATE-SOURCE-IW26")

    def test_ai_rows_exclude_contact_gallery_error_and_raw_ledger_reference(self):
        self.client.force_login(self.staff["ai-operations"])
        response = self.client.get(reverse("internal_ops:ai_operations"))
        self.assertContains(response, f"Workspace {self.photographer.pk}")
        self.assertContains(response, f"Gallery {self.gallery.pk}")
        self.assertContains(response, "Processing failed")
        for marker in (self.owner.email, self.photographer.business_name, self.gallery.name,
                       self.job.error_summary, self.job.error_details, self.transaction.source_reference):
            self.assertNotContains(response, marker)
        self.assertEqual(set(response.context["recent_jobs"][0]),
            {"workspace", "gallery_id", "task", "status", "status_label", "attempts", "queued_at", "error_label"})
        self.assertNotIn("storage_bytes", response.context["workspace_rows"][0])

    def test_storage_rows_exclude_contact_and_gallery_name_and_ai_balance(self):
        self.client.force_login(self.staff["engineering"])
        response = self.client.get(reverse("internal_ops:storage_operations"))
        self.assertContains(response, f"Workspace {self.photographer.pk}")
        self.assertContains(response, f"Gallery {self.gallery.pk}")
        for marker in (self.owner.email, self.photographer.business_name, self.gallery.name):
            self.assertNotContains(response, marker)
        self.assertNotIn("ai", response.context["workspace_rows"][0])

    def test_private_values_cannot_filter_operational_rows(self):
        self.client.force_login(self.staff["ai-operations"])
        for marker in (self.owner.email, self.gallery.name, self.job.error_summary):
            response = self.client.get(reverse("internal_ops:ai_operations"), {"q": marker})
            self.assertEqual(response.context["recent_jobs"], [])
            self.assertEqual(response.context["workspace_rows"], [])
        self.client.force_login(self.staff["engineering"])
        for marker in (self.owner.email, self.gallery.name):
            response = self.client.get(reverse("internal_ops:storage_operations"), {"q": marker})
            self.assertEqual(response.context["largest_galleries"], [])
            self.assertEqual(response.context["workspace_rows"], [])

    def test_operational_reads_do_not_provision_missing_usage_or_subscription(self):
        AIUsagePeriod.objects.filter(account=self.account).delete()
        Subscription.objects.filter(photographer=self.photographer).delete()
        before = AIUsageAccount.objects.count()
        self.client.force_login(self.staff["ai-operations"])
        response = self.client.get(reverse("internal_ops:ai_operations"))
        self.assertIsNone(response.context["workspace_rows"][0]["ai"])
        self.assertEqual(response.context["workspace_rows"][0]["plan_name"], "Not provisioned")
        self.client.force_login(self.staff["engineering"])
        self.assertEqual(self.client.get(reverse("internal_ops:storage_operations")).status_code, 200)
        self.client.force_login(self.staff["customer-support"])
        self.assertEqual(self.client.get(reverse("internal_ops:customer_detail", args=[self.owner.pk])).status_code, 200)
        self.assertFalse(AIUsagePeriod.objects.filter(account=self.account).exists())
        self.assertFalse(Subscription.objects.filter(photographer=self.photographer).exists())
        self.assertEqual(AIUsageAccount.objects.count(), before)

    def test_customer_private_fields_restricted_but_contact_preserved(self):
        ClientProfile.objects.create(user=self.owner, display_name="Customer IW26")
        url = reverse("internal_ops:customer_detail", args=[self.owner.pk])
        self.client.force_login(self.staff["customer-support"])
        response = self.client.get(url)
        self.assertContains(response, self.owner.email)
        self.assertNotContains(response, "Marketing emails")
        self.assertNotContains(response, "Last workspace")
        self.client.force_login(self.staff["executive"])
        response = self.client.get(url)
        self.assertContains(response, "Marketing emails")
        self.assertContains(response, "Last workspace")

    def test_customer_access_audit_minimizes_email_and_unrelated_history(self):
        InternalAuditEvent.objects.create(category=InternalAuditEvent.Category.SECURITY,
            action="test.private.security", target_type="accounts.User", target_id=str(self.owner.pk),
            summary="PRIVATE-CUSTOMER-HISTORY-IW26")
        self.client.force_login(self.staff["customer-support"])
        response = self.client.get(reverse("internal_ops:customer_detail", args=[self.owner.pk]))
        self.assertNotContains(response, "PRIVATE-CUSTOMER-HISTORY-IW26")
        event = InternalAuditEvent.objects.get(action="internal.customer.view", target_id=str(self.owner.pk))
        self.assertNotIn(self.owner.email, event.summary)
        self.assertNotIn("customer_email", event.metadata)
