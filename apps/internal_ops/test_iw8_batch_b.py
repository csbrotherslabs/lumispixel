"""Batch B acceptance: queue scope, lifecycle, opt-in SLA, and concurrent escalation."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError
from apps.notifications.models import Notification
from django.db import connections, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .models import Department, EmployeeProfile, InternalRole, SupportTicket, SupportSLAPolicy, SupportSLAClock, SupportNotificationEvent
from .support_sla import configure_policy, deactivate_policy, initialize, advance_clock, summary
from .support_notification_events import process_event
from .ticket_views import _version


def user(key, admin=False):
    User = get_user_model()
    if admin:
        return User.objects.create_superuser(email=key+"@example.com",password="Test-pass-123")
    return User.objects.create_user(email=key+"@example.com",password="Test-pass-123",
        account_status=User.AccountStatus.ACTIVE,email_verified=True)


def approved(actor, **changes):
    return configure_policy(actor,**dict(dict(priority="normal",response_minutes=60,
        resolution_minutes=240,warning_minutes=15,restart_on_reopen=True,
        reason="Synthetic acceptance policy",confirmed=True),**changes))


def make_ticket(owner, **kw):
    return SupportTicket.objects.create(requester=owner,category="technical",subject="Fixture",
        description="Issue",**kw)


class BatchBTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=user("iw8b-admin",True)
        cls.customer=user("iw8b-owner")
        cls.support=Department.objects.get(code="customer-support")
        cls.engineering=Department.objects.get(code="engineering")
        role=InternalRole.objects.create(name="IW8B specialist",code="iw8b-specialist",department=cls.engineering)
        cls.specialist=EmployeeProfile.objects.create(user=user("iw8b-specialist"),employee_id="IW8B-ENG",
            department=cls.engineering,role=role,status="active")
        cls.case=make_ticket(cls.customer,queue=cls.engineering)
        cls.detail=reverse("internal_ops:ticket_detail",args=[cls.case.reference])

    def setUp(self):
        self.client.force_login(self.admin)
        for target in ("apps.internal_ops.ticket_views.attempt_event","apps.core.support_views.attempt_event"):
            p=patch(target)
            p.start()
            self.addCleanup(p.stop)

    def update(self, **kw):
        version=self.client.get(self.detail).context["ticket_version"]
        return self.client.post(self.detail,dict(dict(action="update",version=version,status="open",priority="normal",
            queue=self.engineering.pk,assignee="",due_at=""),**kw))

    def test_queue_scope_and_policy_authorization(self):
        other=make_ticket(self.customer,queue=self.engineering,assignee=self.specialist)
        self.client.force_login(self.specialist.user)
        result=self.client.get(reverse("internal_ops:support_queues"))
        self.assertEqual(next(c["total"] for c in result.context["cards"] if c["label"]=="My department"),1)
        self.assertEqual(self.client.get(reverse("internal_ops:support_sla_policies")).status_code,403)
        self.assertEqual(self.client.post(reverse("internal_ops:support_bulk_assign")).status_code,403)
        self.assertEqual(self.client.get(self.detail).status_code,404)

    def test_resolution_reason_reopen_and_closed_terminal(self):
        self.update(status="resolved")
        self.case.refresh_from_db()
        self.assertEqual(self.case.status,"open")
        self.update(status="resolved",resolution_reason="Issue fixed")
        self.case.refresh_from_db()
        self.assertEqual(self.case.resolution_reason,"Issue fixed")
        self.client.force_login(self.customer)
        self.client.post(reverse("support_ticket_detail",args=[self.case.reference]),{"action":"reopen"})
        self.case.refresh_from_db()
        self.assertEqual(self.case.status,"open")
        self.assertEqual(self.case.resolution_reason,"")
        self.client.force_login(self.admin)
        self.update(status="closed",resolution_reason="Closed by support")
        self.update(status="open")
        self.case.refresh_from_db()
        self.assertEqual(self.case.status,"closed")

    def test_duplicate_only_same_customer_root_and_no_auto_close(self):
        primary=make_ticket(self.customer)
        foreign=make_ticket(user("iw8b-other"))
        self.update(duplicate_reference=foreign.reference)
        self.case.refresh_from_db()
        self.assertIsNone(self.case.duplicate_of_id)
        self.update(duplicate_reference=primary.reference)
        self.case.refresh_from_db()
        self.assertEqual(self.case.duplicate_of_id,primary.pk)
        self.assertEqual(self.case.status,"open")
        self.client.post(reverse("internal_ops:ticket_detail",args=[primary.reference]),
            {"action":"update","status":"open","priority":"normal","queue":"","assignee":"","due_at":"","duplicate_reference":self.case.reference})
        primary.refresh_from_db()
        self.assertIsNone(primary.duplicate_of_id)

    def test_bulk_assignment_all_or_nothing_and_replay(self):
        other=make_ticket(self.customer,queue=self.engineering)
        wrong=make_ticket(self.customer,queue=self.support)
        url=reverse("internal_ops:support_bulk_assign")
        def token(t): return signing.dumps(_version(t),salt="support.bulk.assign")
        first,second=token(self.case),token(other)
        self.client.post(url,{"owner":self.specialist.employee_id,"ticket_version":[first,token(wrong)]})
        self.case.refresh_from_db()
        self.assertIsNone(self.case.assignee_id)
        self.client.post(url,{"owner":self.specialist.employee_id,"ticket_version":[first,second]})
        self.case.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.case.assignee_id,self.specialist.pk)
        self.assertEqual(other.assignee_id,self.specialist.pk)
        self.client.post(url,{"owner":self.specialist.employee_id,"ticket_version":[first,second]})
        self.assertEqual(SupportNotificationEvent.objects.filter(kind="assigned").count(),2)

    def test_manual_escalation_version_and_idempotency(self):
        version=self.client.get(self.detail).context["ticket_version"]
        for _ in range(2):
            self.client.post(self.detail,{"action":"escalate","version":version,"reason":"Needs review"})
        self.case.refresh_from_db()
        self.assertIsNotNone(self.case.escalated_at)
        self.assertEqual(self.case.notification_events.filter(kind="manual_escalation").count(),1)
        self.assertEqual([t.pk for t in self.client.get(reverse("internal_ops:tickets"),{"escalated":"1"}).context["tickets"]],[self.case.pk])

    def test_policy_opt_in_frozen_and_reopen_cycle(self):
        self.assertEqual(SupportSLAPolicy.objects.count(),0)
        self.assertFalse(self.case.sla_clocks.exists())
        first=approved(self.admin)
        self.client.force_login(self.customer)
        response=self.client.post(reverse("support_help_center"),{"category":"technical","description":"New configured issue"})
        self.assertEqual(response.status_code,302)
        case=SupportTicket.objects.exclude(pk=self.case.pk).get(requester=self.customer)
        response_clock=case.sla_clocks.get(kind="response")
        self.assertEqual(response_clock.deadline-case.created_at,timedelta(minutes=60))
        approved(self.admin,response_minutes=90)
        self.assertEqual(response_clock.policy_id,first.pk)
        self.detail=reverse("internal_ops:ticket_detail",args=[case.reference])
        self.client.force_login(self.admin)
        self.client.post(self.detail,{"action":"reply","body":"Public answer"})
        response_clock.refresh_from_db()
        self.assertIsNotNone(response_clock.completed_at)
        self.update(status="resolved",resolution_reason="Fixed")
        self.client.force_login(self.customer)
        self.client.post(reverse("support_ticket_detail",args=[case.reference]),{"action":"reopen"})
        latest=case.sla_clocks.get(kind="resolution",cycle=2)
        self.assertEqual(latest.policy_id,first.pk)
        self.assertEqual(latest.deadline-latest.started_at,timedelta(minutes=240))
        self.assertFalse(self.case.sla_clocks.exists())

    def test_sla_warning_breach_and_no_customer_notification(self):
        approved(self.admin)
        with transaction.atomic():
            initialize(self.case)
        clock=self.case.sla_clocks.get(kind="response")
        now=clock.warning_at+timedelta(seconds=1)
        self.assertTrue(advance_clock(clock.pk,now))
        self.assertFalse(advance_clock(clock.pk,now))
        # A delayed warning is suppressed after the deadline, before a breach notice.
        with patch("apps.internal_ops.support_sla.timezone.now",return_value=clock.deadline+timedelta(seconds=1)):
            self.assertEqual(process_event(self.case.notification_events.get(kind="sla_escalation").pk),"superseded")
        self.assertTrue(advance_clock(clock.pk,clock.deadline))
        self.assertFalse(advance_clock(clock.pk,clock.deadline))
        self.assertEqual(self.case.notification_events.filter(kind="sla_escalation").count(),2)
        self.assertEqual(summary(SupportTicket.objects.all(),clock.deadline)["breached"],1)
        self.case.assignee=self.specialist
        self.case.save(update_fields=["assignee"])
        event=self.case.notification_events.filter(kind="sla_escalation").order_by("-pk").first()
        with patch("apps.internal_ops.support_notifications._send") as send:
            self.assertEqual(process_event(event.pk),"queued")
            self.assertEqual(process_event(event.pk),"queued")
            self.assertEqual(send.call_count,1)
            self.assertIn(self.specialist.user.email,send.call_args.args[3])
            self.assertNotIn(self.customer.email,send.call_args.args[3])
        self.assertTrue(Notification.objects.filter(recipient=self.specialist.user,metadata__support_ticket_reference=self.case.reference).exists())
        self.assertFalse(Notification.objects.filter(recipient=self.customer,metadata__support_ticket_reference=self.case.reference).exists())

    def test_policy_activation_confirmation_and_versioned_deactivation(self):
        url=reverse("internal_ops:support_sla_policies")
        payload=dict(priority="normal",response_minutes=60,resolution_minutes=240,warning_minutes=15,
                     reopening="restart",reason="Synthetic approval evidence")
        self.client.post(url,payload)
        self.assertFalse(SupportSLAPolicy.objects.exists())
        self.client.post(url,dict(payload,confirmed="on"))
        first=SupportSLAPolicy.objects.get(is_active=True)
        self.client.post(url,dict(payload,confirmed="on",response_minutes=90))
        second=SupportSLAPolicy.objects.get(is_active=True)
        self.assertEqual(second.version,first.version+1)
        with self.assertRaises(ValidationError):
            deactivate_policy(self.admin,"normal","Old version",first.version)
        deactivate_policy(self.admin,"normal","Approved deactivation",second.version)
        self.assertFalse(SupportSLAPolicy.objects.filter(is_active=True).exists())
        self.assertEqual(SupportSLAPolicy.objects.count(),2)


class SLAConcurrencyTests(TransactionTestCase):
    def test_two_workers_record_one_threshold_obligation(self):
        if connections["default"].vendor == "sqlite":
            self.skipTest("SLA concurrency requires PostgreSQL row locking; SQLite feedback suite only")
        self.assertEqual(connections["default"].vendor, "postgresql",
                         "PostgreSQL row locking required for SLA acceptance")
        Department.objects.get_or_create(code="executive",defaults={"name":"Executive"})
        admin=user("iw8b-race-admin",True)
        approved(admin)
        case=make_ticket(user("iw8b-race-owner"))
        with transaction.atomic():
            initialize(case)
        clock=case.sla_clocks.get(kind="response")
        barrier=Barrier(2)
        def run():
            try:
                barrier.wait(timeout=15)
                return advance_clock(clock.pk,clock.deadline)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures=[executor.submit(run) for _ in range(2)]
            result=[f.result(timeout=45) for f in futures]
        self.assertEqual(sorted(result),[False,True])
        self.assertEqual(case.notification_events.filter(kind="sla_escalation").count(),1)
