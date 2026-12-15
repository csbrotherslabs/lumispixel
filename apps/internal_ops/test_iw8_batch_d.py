"""Focused IW8D strict security, workload boundaries and measured query evidence."""
import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.core.support_context import new_submission_token,new_reply_token
from .models import Department, EmployeeProfile, InternalRole, InternalAuditEvent, SupportTicket, SupportTicketComment, SupportTicketAttachment
from .support_attachments import create_support_attachment
from .support_sla import summary
from .ticket_views import _version


@override_settings(SUPPORT_REQUIRE_SIGNED_MUTATIONS=True)
class BatchDSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_superuser(email="iw8d-admin@example.com",password="Test-pass-123")
        cls.owner=User.objects.create_user(email="iw8d-owner@example.com",password="Test-pass-123",account_status="active",email_verified=True)
        cls.other=User.objects.create_user(email="iw8d-other@example.com",password="Test-pass-123",account_status="active",email_verified=True)
        cls.department=Department.objects.get(code="engineering")
        cls.role=InternalRole.objects.create(name="IW8D specialist",code="iw8d-specialist",department=cls.department)
        cls.person=EmployeeProfile.objects.create(user=cls.other,employee_id="IW8D-001",department=cls.department,role=cls.role,status="active")
        cls.ticket=SupportTicket.objects.create(requester=cls.owner,category="technical",subject="Fixture",description="Issue",queue=cls.department)
        cls.url=reverse("internal_ops:ticket_detail",args=[cls.ticket.reference])
        cls.customer_url=reverse("support_ticket_detail",args=[cls.ticket.reference])

    def setUp(self):
        for target in ("apps.internal_ops.ticket_views.attempt_event","apps.core.support_views.attempt_event"):
            p=patch(target)
            p.start()
            self.addCleanup(p.stop)

    def test_strict_intake_and_replay(self):
        self.client.force_login(self.owner)
        url=reverse("support_help_center")
        payload={"category":"technical","description":"Strict fixture"}
        for token in ("","x"*513,new_submission_token(self.other)):
            self.client.post(url,dict(payload,submission_token=token))
        self.assertEqual(SupportTicket.objects.count(),1)
        token=new_submission_token(self.owner)
        first=self.client.post(url,dict(payload,submission_token=token))
        second=self.client.post(url,dict(payload,submission_token=token))
        self.assertEqual(first.status_code,302)
        self.assertEqual(first.url,second.url)
        self.assertEqual(SupportTicket.objects.count(),2)

    def test_strict_customer_and_staff_messages(self):
        self.client.force_login(self.owner)
        self.client.post(self.customer_url,{"body":"Missing token"})
        self.client.post(self.customer_url,{"body":"Wrong audience","reply_token":new_reply_token(self.owner,self.ticket,"reopen")})
        self.assertFalse(self.ticket.comments.exists())
        token=new_reply_token(self.owner,self.ticket)
        for _ in range(2):
            self.client.post(self.customer_url,{"body":"Customer message","reply_token":token})
        self.assertEqual(self.ticket.comments.count(),1)
        self.client.force_login(self.admin)
        self.client.post(self.url,{"action":"reply","body":"Missing token"})
        private=new_reply_token(self.admin,self.ticket,"staff_note")
        self.client.post(self.url,{"action":"reply","body":"Wrong audience","reply_token":private})
        for _ in range(2):
            self.client.post(self.url,{"action":"note","body":"Internal","reply_token":private})
        self.assertEqual(self.ticket.comments.count(),2)
        self.assertEqual(self.ticket.comments.filter(is_internal=True).count(),1)
        self.assertEqual(self.ticket.notification_events.count(),1)

    def test_strict_version_resolution_reason_and_audit_minimization(self):
        self.client.force_login(self.admin)
        payload=dict(action="update",status="resolved",priority="normal",queue=str(self.department.pk),assignee="",due_at="",resolution_reason="PRIVATE-REASON-MARKER")
        self.client.post(self.url,payload)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,"open")
        version=self.client.get(self.url).context["ticket_version"]
        self.client.post(self.url,dict(payload,version=version,resolution_reason=""))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,"open")
        self.client.post(self.url,dict(payload,version=version))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,"resolved")
        self.assertEqual(self.ticket.resolution_reason,"PRIVATE-REASON-MARKER")
        self.client.post(self.url,dict(payload,version=version,status="open"))
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status,"resolved")
        audit=InternalAuditEvent.objects.filter(action="internal.ticket.update",target_id=self.ticket.reference).get()
        self.assertNotIn("PRIVATE-REASON-MARKER",json.dumps(audit.metadata))
        self.assertNotIn("PRIVATE-REASON-MARKER",json.dumps(signing.loads(self.client.get(self.url).context["ticket_version"],salt="support.ticket.version")))

    def test_attachment_mismatched_audience_ticket_and_storage_key(self):
        second=SupportTicket.objects.create(requester=self.owner,category="other",subject="Other",description="Issue")
        note=SupportTicketComment.objects.create(ticket=self.ticket,author_user=self.admin,is_internal=True,body="Private")
        with TemporaryDirectory() as root, override_settings(MEDIA_ROOT=Path(root)/"public",PRIVATE_MEDIA_ROOT=Path(root)/"private",USER_UPLOAD_STORAGE_BACKEND="local"):
            for ticket,audience in ((self.ticket,False),(second,True)):
                with self.assertRaises(ValidationError):
                    create_support_attachment(ticket=ticket,comment=note,upload=SimpleUploadedFile("report.txt",b"fixture"),user=self.admin,is_internal=audience)
            valid=SupportTicketAttachment.objects.create(ticket=second,file=SimpleUploadedFile("report.txt",b"fixture"),original_name="report.txt",size_bytes=7)
            invalid=SupportTicketAttachment.objects.create(ticket=self.ticket,file=valid.file.name,original_name="report.txt",size_bytes=7)
            self.client.force_login(self.owner)
            self.assertEqual(self.client.get(reverse("support_attachment_download",args=[self.ticket.reference,invalid.pk])).status_code,404)
            response=self.client.get(reverse("support_attachment_download",args=[second.reference,valid.pk]))
            self.assertEqual(b"".join(response.streaming_content),b"fixture")

    def test_assignee_search_scope_bounds_and_no_cache(self):
        User=get_user_model()
        users=User.objects.bulk_create([User(email=f"iw8d-search-{i}@example.com",first_name="Fixture",last_name=f"Employee{i:03}",account_status="active",email_verified=True,is_active=True) for i in range(65)])
        EmployeeProfile.objects.bulk_create([EmployeeProfile(user=user,employee_id=f"IW8D-X{i:03}",department=self.department,role=self.role,status="active") for i,user in enumerate(users)])
        self.client.force_login(self.admin)
        url=reverse("internal_ops:support_assignee_options",args=[self.ticket.reference])
        response=self.client.get(url,{"queue":self.department.pk})
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()["results"]),50)
        self.assertTrue(response.json()["more"])
        self.assertIn("no-store",response.headers["Cache-Control"])
        exact=self.client.get(url,{"queue":self.department.pk,"q":"IW8D-X064"}).json()
        self.assertEqual(len(exact["results"]),1)
        self.assertIn("IW8D-X064",exact["results"][0]["label"])
        self.assertLessEqual(len(self.client.get(self.url).context["employees"]),51)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url,{"queue":self.department.pk}).status_code,403)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url,{"queue":self.department.pk}).status_code,403)

    def test_historical_diagnostics_are_allowlisted(self):
        InternalAuditEvent.objects.create(category="support",action="support.intake.created",target_type="support_ticket",target_id=self.ticket.reference,
            summary="Fixture",metadata={"diagnostics":{"browser":"SECRET-DIAGNOSTIC","os":"Linux","device":"Desktop","studio_id":{"private":"secret"}}})
        self.client.force_login(self.admin)
        data=self.client.get(self.url).context["support_diagnostics"]
        self.assertEqual(data,{"os":"Linux","device":"Desktop"})


class BatchDScaleTests(TestCase):
    """One synthetic 10k-ticket cohort; bounded query counts, not hardware-dependent timing gates."""
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_superuser(email="iw8d-scale-admin@example.com",password="Test-pass-123")
        cls.owner=User.objects.create_user(email="iw8d-scale-owner@example.com",password="Test-pass-123",account_status="active",email_verified=True)
        cls.department=Department.objects.get(code="engineering")
        role=InternalRole.objects.create(name="Scale specialist",code="iw8d-scale-specialist",department=cls.department)
        staff=User.objects.create_user(email="iw8d-scale-staff@example.com",password="Test-pass-123",account_status="active",email_verified=True)
        cls.person=EmployeeProfile.objects.create(user=staff,employee_id="IW8D-SCALE",department=cls.department,role=role,status="active")

    def test_large_cohort_reconciliation_and_query_budget(self):
        self.client.force_login(self.admin)
        routes=("tickets","support_queues","support_command","support_intelligence")
        def measure(route):
            start=perf_counter()
            with CaptureQueriesContext(connection) as queries:
                response=self.client.get(reverse("internal_ops:"+route))
                self.assertEqual(response.status_code,200)
            return response,{"queries":len(queries),"ms":round((perf_counter()-start)*1000,2)}
        baseline={route:measure(route)[1] for route in routes}
        now=timezone.now()
        SupportTicket.objects.bulk_create([SupportTicket(reference=f"LP-D{i:08d}",requester=self.owner,category="technical",
            subject="Synthetic workload",description="Fixture",queue=self.department,assignee=self.person if i%5==0 else None,
            status="resolved" if i%2==0 else "open",resolved_at=now if i%2==0 else None,
            priority="urgent" if i%3==0 else "normal",due_at=now-timedelta(days=1)) for i in range(10000)],batch_size=500)
        # Keep the synthetic resolution timestamps after creation.
        SupportTicket.objects.filter(status="resolved").update(created_at=now-timedelta(days=2))
        evidence={}
        for route in routes:
            response,stats=measure(route)
            evidence[route]={"baseline":baseline[route],"expanded":stats}
            self.assertLessEqual(stats["queries"],baseline[route]["queries"]+4)
            if route=="tickets":
                self.assertEqual(len(response.context["tickets"]),50)
                self.assertTrue(response.context["nav"]["next_url"])
            elif route in ("support_command","support_intelligence"):
                self.assertEqual(response.context["readings"]["backlog"],5000)
                self.assertEqual(response.context["readings"]["overdue"],5000)
                self.assertEqual(response.context["readings"]["resolution_count"],5000)
            else:
                self.assertEqual(next(c["total"] for c in response.context["cards"] if c["label"]=="Unassigned"),4000)
        with self.assertNumQueries(1):
            result=summary(SupportTicket.objects.all(),now)
        self.assertFalse(result["configured"])
        self.client.force_login(self.person.user)
        data=self.client.get(reverse("internal_ops:support_intelligence")).context
        self.assertEqual(data["readings"]["backlog"],1000)
        self.assertEqual(data["readings"]["overdue"],1000)
        print("IW8D_SCALE "+json.dumps({"tickets":10000,"backend":connection.vendor,"measurements":evidence},sort_keys=True),flush=True)
