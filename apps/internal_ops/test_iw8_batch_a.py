"""Consolidated IW8A acceptance: scoped operations, drill-downs and bounded navigation."""
from datetime import timedelta
from urllib.parse import urlsplit
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Department, EmployeeProfile, InternalRole, InternalAuditEvent, SupportTicket, SupportTicketComment


class SupportOperationsBatchATests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.customer = User.objects.create_user(email="iw8-customer@example.com", password="Test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        cls.admin = User.objects.create_superuser(email="iw8-admin@example.com", password="Test-pass-123")
        cls.department = Department.objects.get(code="engineering")
        user = User.objects.create_user(email="iw8-specialist@example.com", password="Test-pass-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        role = InternalRole.objects.create(name="IW8 Specialist", code="iw8-specialist", department=cls.department)
        cls.specialist = EmployeeProfile.objects.create(user=user, employee_id="IW8-SPECIALIST",
            department=cls.department, role=role, status=EmployeeProfile.Status.ACTIVE)
        cls.owned = SupportTicket.objects.create(requester=cls.customer, category="technical", subject="Owned ticket",
            description="Owned issue", queue=cls.department, assignee=cls.specialist, priority="urgent",
            due_at=timezone.now()-timedelta(hours=1))
        cls.hidden = SupportTicket.objects.create(requester=cls.customer, category="billing", subject="Hidden ticket",
            description="Hidden issue", priority="high")
        cls.command = reverse("internal_ops:support_command")
        cls.directory = reverse("internal_ops:tickets")

    def test_command_and_every_drilldown_respect_existing_scope(self):
        self.client.force_login(self.specialist.user)
        response = self.client.get(self.command)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["readings"]["backlog"], 1)
        self.assertEqual(response.context["readings"]["overdue"], 1)
        self.assertIsNone(response.context["readings"]["response_seconds"])
        self.assertContains(response, "Not configured")
        for card in response.context["cards"]:
            url = urlsplit(card["url"])
            rows = self.client.get(url.path+"?"+url.query).context["tickets"]
            self.assertNotIn(self.hidden.pk, [t.pk for t in rows])
        self.assertEqual(self.client.get(reverse("internal_ops:ticket_detail",args=[self.hidden.reference])).status_code,404)

    def test_canonical_response_cohort_excludes_private_and_unattributed_messages(self):
        now = timezone.now()
        SupportTicket.objects.filter(pk=self.owned.pk).update(created_at=now-timedelta(hours=3))
        for author, internal, elapsed in ((None,False,2.5),(self.specialist,True,2),(self.specialist,False,1)):
            row = SupportTicketComment.objects.create(ticket=self.owned,author_employee=author,body="Test",is_internal=internal)
            SupportTicketComment.objects.filter(pk=row.pk).update(created_at=now-timedelta(hours=elapsed))
        self.client.force_login(self.admin)
        result = self.client.get(self.command)
        self.assertEqual(result.context["readings"]["response_seconds"], 7200)
        self.assertEqual(result.context["readings"]["response_count"], 1)
        link = next(c["url"] for c in result.context["cards"] if c["label"]=="Avg. first response")
        self.assertEqual([t.pk for t in self.client.get(link).context["tickets"]], [self.owned.pk])

    def test_directory_combined_filters_and_count_free_navigation(self):
        SupportTicket.objects.bulk_create([SupportTicket(requester=self.customer,category="technical",subject=f"Batch {i}",
            description="Example", queue=self.department,assignee=self.specialist) for i in range(54)])
        self.client.force_login(self.admin)
        query = dict(category="technical", department=self.department.code, owner=self.specialist.employee_id,sort="created_oldest")
        first = self.client.get(self.directory,query)
        self.assertEqual(len(first.context["tickets"]),50)
        second = self.client.get(self.directory+first.context["nav"]["next_url"])
        self.assertEqual(len(second.context["tickets"]),5)
        self.assertFalse(set(t.pk for t in first.context["tickets"]) & set(t.pk for t in second.context["tickets"]))
        self.assertEqual(second.context["selected_category"],"technical")

    def test_ticket_360_related_records_and_audit_projection(self):
        InternalAuditEvent.objects.create(category="support",action="internal.ticket.update",target_type="support_ticket",
            target_id=self.owned.reference,summary="RAW SECRET",metadata={"private":"SECRET METADATA"})
        url = reverse("internal_ops:ticket_detail",args=[self.owned.reference])
        self.client.force_login(self.specialist.user)
        result = self.client.get(url)
        self.assertNotContains(result,self.hidden.reference)
        self.assertEqual(result.context["ticket_activity"],[])
        self.client.force_login(self.admin)
        result = self.client.get(url)
        self.assertContains(result,self.hidden.reference)
        self.assertContains(result,"Updated support ticket")
        self.assertNotContains(result,"RAW SECRET")
        self.assertNotContains(result,"SECRET METADATA")

    def test_customer_cannot_access_command_or_directory(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.command).status_code,403)
        self.assertEqual(self.client.get(self.directory).status_code,403)
