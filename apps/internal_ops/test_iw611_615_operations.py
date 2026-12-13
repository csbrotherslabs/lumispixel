"""Segments, notes and purpose-limited navigation acceptance."""
from datetime import timedelta
from uuid import uuid4
from unittest import skipUnless
from unittest.mock import patch
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TestCase,Client,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User,ClientProfile,PhotographerProfile
from .customer_segments import refresh_customer_segments,segment_report
from .customer_command import utc_day
from .customer_notes import append_note,notes_context
from .customer_links import account_link,workspace_link,approval_target_link
from .models import CustomerSegmentSnapshot,CustomerOperationalNote,InternalAuditEvent,Department,InternalRole,EmployeeProfile,SupportTicket,ApprovalRequest

class SegmentsGovernanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw611-admin@example.invalid",password="test")
        cls.staff={}
        for code in ("customer-support","executive","engineering"):
            d,_=Department.objects.get_or_create(code=code,defaults={"name":code})
            role=InternalRole.objects.create(code="iw611-"+code,name="IW611 "+code,department=d)
            u=User.objects.create_user(email=f"iw611-{code}@example.invalid",password="test",account_status="active",email_verified=True)
            EmployeeProfile.objects.create(user=u,department=d,role=role,employee_id="IW611-"+code,status="active")
            cls.staff[code]=u
        now=timezone.now()
        cls.recent=User.objects.create_user(email="iw611-recent@example.invalid",password="test",date_joined=now-timedelta(days=2),onboarding_completed=True)
        cls.stalled=User.objects.create_user(email="iw611-stalled@example.invalid",password="test",date_joined=now-timedelta(days=12),onboarding_completed=False)
        cls.old=User.objects.create_user(email="iw611-old@example.invalid",password="test",date_joined=now-timedelta(days=50),onboarding_completed=True)
        cls.bare=User.objects.create_user(email="iw611-bare@example.invalid",password="test")
        ClientProfile.objects.create(user=cls.recent)
        ClientProfile.objects.create(user=cls.stalled)
        cls.studio=PhotographerProfile.objects.create(user=cls.old,slug="iw611-studio",business_name="Segment studio")
        cls.ticket=SupportTicket.objects.create(requester=cls.recent,subject="Synthetic",description="Synthetic",category="other",assignee=cls.staff["engineering"].employee_profile,queue=cls.staff["engineering"].employee_profile.department)
    def setUp(self):
        self.support=self.staff["customer-support"]
        self.client.force_login(self.support)
        self.url=reverse("internal_ops:customer_segments")
        self.day=utc_day(timezone.now()).isoformat()
    def cohort(self,key,**params):
        return self.client.get(reverse("internal_ops:customer_segment_detail",args=[key]),{"as_of":self.day,**params})
    def test_snapshot_counts_and_live_drilldown(self):
        refresh_customer_segments()
        with CaptureQueriesContext(connection) as queries:
            response=self.client.get(self.url)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context["population"],3)
        cards={x["key"]:x for x in response.context["segments"]}
        self.assertEqual(cards["new_30d"]["value"],2)
        self.assertEqual(cards["onboarding_7d"]["value"],1)
        self.assertNotIn("unverified",cards)
        self.assertFalse(any("accounts_user" in q["sql"].lower() and "count(" in q["sql"].lower() for q in queries))
        for key,expected in (("new_30d",{self.recent.pk,self.stalled.pk}),("onboarding_7d",{self.stalled.pk})):
            result=self.cohort(key)
            self.assertEqual(result.status_code,200)
            self.assertEqual({row["pk"] for row in result.context["rows"]},expected)
            self.assertEqual(result.context["customer_tab"],"segments")
        self.assertEqual(self.cohort("new_30d",q=self.old.email).context["rows"],[])
    def test_unavailable_stale_and_failed_refresh(self):
        self.assertEqual(self.client.get(self.url).context["status"],"unavailable")
        refresh_customer_segments()
        with patch("apps.internal_ops.customer_segments._valid",return_value=False):
            from django.core.exceptions import ValidationError
            with self.assertRaises(ValidationError):
                refresh_customer_segments()
        report=segment_report(self.support)
        self.assertEqual(report["status"],"stale")
        self.assertEqual(report["population"],3)
        CustomerSegmentSnapshot.objects.filter(version=1).update(payload={"bad":True})
        self.assertEqual(segment_report(self.support)["status"],"unavailable")
    def test_segment_permissions_date_and_methods(self):
        self.assertEqual(self.cohort("unverified").status_code,403)
        self.assertEqual(self.cohort("new_30d",as_of="bad").status_code,400)
        self.assertEqual(self.cohort("unknown").status_code,400)
        self.assertEqual(self.client.post(self.url).status_code,405)
        self.client.force_login(self.staff["executive"])
        self.assertEqual(self.cohort("unverified").status_code,200)
        self.client.force_login(self.staff["engineering"])
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.cohort("new_30d").status_code,403)
    def test_notes_read_scope_and_feature_gate(self):
        note=CustomerOperationalNote.objects.create(customer=self.recent,author=self.support,body="<script>internal marker</script>")
        other=CustomerOperationalNote.objects.create(customer=self.old,author=self.support,body="Other target note")
        url=reverse("internal_ops:customer_notes",args=[self.recent.pk])
        response=self.client.get(url)
        self.assertContains(response,"&lt;script&gt;internal marker&lt;/script&gt;")
        self.assertNotContains(response,"Other target note")
        self.assertFalse(response.context["can_write"])
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.customer.note.view",target_id=str(self.recent.pk)).count(),1)
        self.client.head(url)
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.customer.note.view",target_id=str(self.recent.pk)).count(),1)
        self.assertEqual(self.client.get(reverse("internal_ops:customer_notes",args=[self.bare.pk])).status_code,404)
        self.assertEqual(self.client.post(reverse("internal_ops:customer_note_create",args=[self.recent.pk]),{"submission_id":str(uuid4()),"body":"Disabled"}).status_code,403)
        self.client.force_login(self.staff["engineering"])
        self.assertEqual(self.client.get(url).status_code,403)
    @skipUnless(connection.vendor=="postgresql","Notes write locks require PostgreSQL")
    @override_settings(IW612_NOTES_WRITE_ENABLED=True)
    def test_append_idempotency_revocation_and_atomic_audit(self):
        nonce=uuid4()
        note=append_note(self.support,self.recent.pk,nonce,"Synthetic internal note")
        self.assertEqual(append_note(self.support,self.recent.pk,nonce,"Synthetic internal note"),note)
        self.assertEqual(CustomerOperationalNote.objects.count(),1)
        audit=InternalAuditEvent.objects.get(action="internal.customer.note.create")
        self.assertNotIn("Synthetic internal note",str(audit.metadata)+audit.reason+audit.summary)
        with self.assertRaises(ValueError):
            append_note(self.support,self.old.pk,nonce,"Synthetic internal note")
        with patch("apps.internal_ops.customer_notes.record_audit",side_effect=RuntimeError("Synthetic rollback")):
            with self.assertRaises(RuntimeError):
                append_note(self.support,self.recent.pk,uuid4(),"Rollback")
        self.assertEqual(CustomerOperationalNote.objects.count(),1)
        EmployeeProfile.objects.filter(user=self.support).update(status="suspended")
        with self.assertRaises(PermissionDenied):
            append_note(self.support,self.recent.pk,uuid4(),"Revoked")
    def test_note_pagination_and_validation(self):
        CustomerOperationalNote.objects.bulk_create([CustomerOperationalNote(customer=self.recent,author=self.support,body=f"Note {i}") for i in range(31)])
        first=notes_context(self.support,self.recent.pk)
        second=notes_context(self.support,self.recent.pk,first["next_before"])
        self.assertEqual(len(first["notes"]),25)
        self.assertEqual(len(second["notes"]),6)
        self.assertFalse({n["pk"] for n in first["notes"]}&{n["pk"] for n in second["notes"]})
        self.assertEqual(self.client.get(reverse("internal_ops:customer_notes",args=[self.recent.pk]),{"before":"-1"}).status_code,400)
    @skipUnless(connection.vendor=="postgresql","Notes write locks require PostgreSQL")
    @override_settings(IW612_NOTES_WRITE_ENABLED=True)
    def test_note_post_csrf_and_validation(self):
        url=reverse("internal_ops:customer_note_create",args=[self.recent.pk])
        payload={"submission_id":str(uuid4()),"body":"Synthetic submission"}
        strict=Client(enforce_csrf_checks=True);strict.force_login(self.support)
        self.assertEqual(strict.post(url,payload).status_code,403)
        self.assertEqual(self.client.get(url).status_code,405)
        self.assertEqual(self.client.post(url,{**payload,"body":"x"*2001}).status_code,400)
        self.assertEqual(self.client.post(url,payload).status_code,302)
        self.assertEqual(self.client.post(url,payload).status_code,302)
        self.assertEqual(CustomerOperationalNote.objects.count(),1)
    def test_cross_module_navigation_no_permission_bridge(self):
        account=reverse("internal_ops:customer_detail",args=[self.recent.pk])
        workspace=reverse("internal_ops:photographer_detail",args=[self.studio.pk])
        self.assertEqual(account_link(self.support,self.recent.pk),account)
        self.assertEqual(account_link(self.support,self.bare.pk),"")
        self.assertEqual(workspace_link(self.support,self.studio.pk),workspace)
        self.assertEqual(workspace_link(self.staff["engineering"],self.studio.pk),"")
        self.assertEqual(account_link(self.staff["engineering"],self.recent.pk),"")
        url=reverse("internal_ops:ticket_detail",args=[self.ticket.reference])
        self.assertContains(self.client.get(url),account)
        self.client.force_login(self.staff["engineering"])
        self.assertNotContains(self.client.get(url),account)
        self.assertEqual(self.client.get(account).status_code,403)
        from types import SimpleNamespace
        self.assertEqual(approval_target_link(self.staff["engineering"],SimpleNamespace(target_type="accounts.User",target_id=str(self.recent.pk))),"")
