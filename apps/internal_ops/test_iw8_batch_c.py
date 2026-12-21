"""IW8C acceptance: draft boundaries, precise drilldowns, evidence and integration."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import ClientProfile

from .models import Department, EmployeeProfile, InternalRole, InternalAuditEvent, SupportTicket, SupportTicketComment, SupportReplyTemplate
from .support_productivity import save_template
from .support_sla import initialize, staff_replied
from .test_iw8_batch_b import approved


class BatchCTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        def user(email,admin=False):
            if admin:
                return User.objects.create_superuser(email=email,password="Test-pass-123")
            return User.objects.create_user(email=email,password="Test-pass-123",account_status=User.AccountStatus.ACTIVE,email_verified=True)
        cls.admin=user("iw8c-admin@example.com",True)
        cls.customer=user("iw8c-owner@example.com")
        ClientProfile.objects.get_or_create(user=cls.customer)
        cls.other=user("iw8c-other@example.com")
        cls.support=Department.objects.get(code="customer-support")
        cls.engineering=Department.objects.get(code="engineering")
        def staff(dept,tag):
            role=InternalRole.objects.create(name=tag,code=tag,department=dept)
            return EmployeeProfile.objects.create(user=user(tag+"@example.com"),employee_id=tag,department=dept,role=role,status="active")
        cls.manager=staff(cls.support,"iw8c-manager")
        cls.specialist=staff(cls.engineering,"iw8c-specialist")
        cls.owned=SupportTicket.objects.create(requester=cls.customer,category="technical",subject="Assigned issue",description="Issue",
            queue=cls.engineering,assignee=cls.specialist,priority="urgent",due_at=timezone.now()-timedelta(hours=1))
        cls.hidden=SupportTicket.objects.create(requester=cls.other,category="billing",subject="Hidden issue",description="Issue",queue=cls.support)
        cls.detail=reverse("internal_ops:ticket_detail",args=[cls.owned.reference])
        cls.library=reverse("internal_ops:support_reply_library")
        cls.intelligence=reverse("internal_ops:support_intelligence")

    def setUp(self):
        self.client.force_login(self.admin)
        p=patch("apps.internal_ops.ticket_views.attempt_event")
        p.start()
        self.addCleanup(p.stop)

    def test_drafts_audience_scope_and_archive(self):
        public=save_template(self.admin,dict(title="Public fixture",kind="public",body="Public generic draft",is_active=True))
        private=save_template(self.admin,dict(title="Private fixture",kind="internal",body="INTERNAL DRAFT MARKER",is_active=True))
        self.client.force_login(self.specialist.user)
        response=self.client.get(self.detail)
        self.assertEqual(response.status_code,200)
        self.assertIn("Public generic draft",[x["body"] for x in response.context["public_drafts"]])
        self.assertNotIn("INTERNAL DRAFT MARKER",[x["body"] for x in response.context["public_drafts"]])
        self.assertIn("INTERNAL DRAFT MARKER",[x["body"] for x in response.context["internal_drafts"]])
        self.assertEqual(self.client.get(self.library).status_code,403)
        self.assertEqual(self.client.post(self.library,dict(title="Unauthorized",kind="public",body="Unauthorized",is_active=True)).status_code,403)
        self.client.force_login(self.customer)
        customer=self.client.get(reverse("support_ticket_detail",args=[self.owned.reference]))
        self.assertNotContains(customer,"INTERNAL DRAFT MARKER")
        self.assertNotContains(customer,"Public generic draft")
        self.assertEqual(self.client.get(self.library).status_code,403)
        self.assertFalse(self.owned.comments.exists())
        save_template(self.admin,dict(title=public.title,kind=public.kind,body=public.body),pk=public.pk,revision=public.revision)
        self.client.force_login(self.admin)
        self.assertNotIn(public.body,[x["body"] for x in self.client.get(self.detail).context["public_drafts"]])

    def test_template_revision_audience_and_audit(self):
        payload=dict(title="Fixture",kind="internal",body="<script>private fixture</script>",is_active=True)
        item=save_template(self.admin,payload)
        self.client.post(self.library,dict(payload,template_id=item.pk,revision=item.revision,kind="public"))
        item.refresh_from_db()
        self.assertEqual(item.kind,"internal")
        self.assertEqual(item.revision,1)
        self.client.post(self.library,dict(payload,template_id=item.pk,revision=1,title="Updated"))
        self.client.post(self.library,dict(payload,template_id=item.pk,revision=1,title="Stale"))
        item.refresh_from_db()
        self.assertEqual(item.title,"Updated")
        self.assertEqual(item.revision,2)
        self.assertContains(self.client.get(self.detail),"&lt;script&gt;private fixture&lt;/script&gt;")
        self.assertNotContains(self.client.get(self.detail),"<script>private fixture</script>")
        self.assertEqual(InternalAuditEvent.objects.filter(target_type="support_reply_template",target_id=str(item.pk)).count(),2)
        self.assertFalse(InternalAuditEvent.objects.filter(target_type="support_reply_template",metadata__has_key="body").exists())
        self.assertEqual(self.client.get(self.library,{"edit":"bad"}).status_code,404)

    def test_quick_claim_scope_and_replay(self):
        self.client.force_login(self.manager.user)
        url=reverse("internal_ops:ticket_detail",args=[self.hidden.reference])
        version=self.client.get(url).context["ticket_version"]
        for _ in range(2):
            self.client.post(url,dict(action="claim",version=version))
        self.hidden.refresh_from_db()
        self.assertEqual(self.hidden.assignee_id,self.manager.pk)
        self.assertEqual(self.hidden.notification_events.filter(kind="assigned").count(),1)
        outside=SupportTicket.objects.create(requester=self.customer,category="technical",subject="Other queue",description="Issue",queue=self.engineering)
        url=reverse("internal_ops:ticket_detail",args=[outside.reference])
        version=self.client.get(url).context["ticket_version"]
        self.client.post(url,dict(action="claim",version=version))
        outside.refresh_from_db()
        self.assertIsNone(outside.assignee_id)

    def test_intelligence_scoped_cohorts_and_age_drilldown(self):
        now=timezone.now()
        SupportTicket.objects.filter(pk=self.owned.pk).update(created_at=now-timedelta(days=3))
        SupportTicket.objects.filter(pk=self.hidden.pk).update(created_at=now-timedelta(days=3))
        comment=SupportTicketComment.objects.create(ticket=self.owned,author_employee=self.specialist,body="Answer")
        SupportTicketComment.objects.filter(pk=comment.pk).update(created_at=now-timedelta(days=3,hours=-2))
        self.client.force_login(self.specialist.user)
        data=self.client.get(self.intelligence,{"days":"7"}).context
        self.assertEqual(data["readings"]["created"],1)
        self.assertEqual(data["readings"]["response_seconds"],7200)
        self.assertEqual(sum(row["created"] for row in data["series"]),1)
        self.assertEqual(sum(row["total"] for row in data["ages"]),1)
        age=next(row for row in data["ages"] if row["label"]=="1–6 days")
        self.assertEqual(age["total"],1)
        self.assertEqual([t.pk for t in self.client.get(age["url"]).context["tickets"]],[self.owned.pk])
        self.assertEqual([t.pk for t in self.client.get(reverse("internal_ops:tickets"),{"customer_id":str(self.other.pk)}).context["tickets"]],[])
        self.assertIsNone(data["sla_period"][0]["compliance"])

    def test_sla_period_denominators_are_scoped_and_clock_based(self):
        approved(self.admin)
        # The visible fixture is urgent; a normal policy must not cover it.
        initialize(self.owned)
        self.assertFalse(self.owned.sla_clocks.exists())
        approved(self.admin,priority=self.owned.priority)
        for case in (self.owned,self.hidden):
            initialize(case)
            response=case.sla_clocks.get(kind="response")
            self.assertEqual(response.policy.priority,case.priority)
            # Controlled acceptance timestamps within the elapsed reporting window.
            past=timezone.now()-timedelta(hours=3)
            case.sla_clocks.filter(pk=response.pk).update(started_at=past,deadline=past+timedelta(hours=1),warning_at=past+timedelta(minutes=45))
            staff_replied(case,past+timedelta(minutes=30 if case.pk==self.owned.pk else 90))
        self.client.force_login(self.specialist.user)
        data=self.client.get(self.intelligence).context
        self.assertEqual(data["sla_period"][0]["total"],1)
        self.assertEqual(data["sla_period"][0]["compliance"],100)
        self.assertIsNone(data["sla_period"][1]["compliance"])
        self.client.force_login(self.admin)
        data=self.client.get(self.intelligence).context
        self.assertEqual(data["sla_period"][0]["total"],2)
        self.assertEqual(data["sla_period"][0]["compliance"],50)

    def test_customer_and_employee_integrations_and_executive_link(self):
        detail=self.client.get(reverse("internal_ops:customer_detail",args=[self.customer.pk]))
        self.assertEqual(detail.status_code,200)
        support=detail.context["support_summary"]
        self.assertEqual(support["total"],1)
        self.assertEqual(support["overdue"],1)
        self.assertEqual([t.pk for t in self.client.get(support["url"]).context["tickets"]],[self.owned.pk])
        detail=self.client.get(reverse("internal_ops:employee_detail",args=[self.specialist.employee_id]))
        support=detail.context["support_summary"]
        self.assertEqual(support["active"],1)
        self.assertEqual([t.pk for t in self.client.get(support["active_url"]).context["tickets"]],[self.owned.pk])
        dashboard=self.client.get(reverse("internal_ops:dashboard"),{"days":"7"})
        cards=[card for section in dashboard.context["intelligence"]["sections"] for card in section["cards"]]
        self.assertEqual(next(c["url"] for c in cards if c["key"]=="support.backlog"),self.intelligence+"?days=7")
