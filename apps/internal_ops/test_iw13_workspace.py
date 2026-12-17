"""HTTP security and workflow acceptance for the IW13 presentation adapters."""
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from .iw13_models import PrivacyRequest, SecurityIncident
from .iw13_services import open_case, assign_case
from .models import Department, EmployeeProfile, InternalRole, SupportTicket

User = get_user_model()


class WorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw13e-admin@example.test")
        cls.customer = User.objects.create_user(email="iw13e-customer@example.test", email_verified=True,
            account_status=User.AccountStatus.ACTIVE)
        for name, code in (("owner","trust-safety"),("peer","trust-safety"),("executive","executive"),("support","customer-support")):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=name,code="iw13e-"+name,department=dept)
            user = User.objects.create_user(email=name+"@iw13e.example.test",email_verified=True,account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user,employee_id="iw13e-"+name,role=role,department=dept,status=EmployeeProfile.Status.ACTIVE)
            setattr(cls,name,user)
        cls.case = open_case(cls.owner,"security","account")
        cls.foreign = open_case(cls.peer,"security","media")
        cls.ticket = SupportTicket.objects.create(requester=cls.customer,category="account",subject="Private subject",description="Secret ticket body")

    def url(self,name="security",case=None):
        return reverse("internal_ops:iw13_detail",args=[name,case.pk]) if case else reverse("internal_ops:iw13_register",args=[name])

    def action(self,response,key):
        return next(a["version"] for a in response.context["actions"] if a["key"] == key)

    def test_positive_navigation_and_scoped_counts(self):
        self.client.force_login(self.owner)
        r = self.client.get(reverse("internal_ops:iw13_overview"))
        self.assertEqual(r.status_code,200)
        self.assertContains(r,"Trust, Safety &amp; Compliance")
        r=self.client.get(self.url())
        self.assertEqual(r.context["stats"]["active"],1)
        self.assertContains(r,"Account security")
        self.assertNotContains(r,"Gallery access review")
        self.assertNotContains(r,str(self.foreign.pk))
        self.assertEqual(self.client.get(self.url(case=self.foreign)).status_code,404)
        self.client.force_login(self.executive)
        self.assertEqual(self.client.get(self.url()).status_code,403)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.url()).status_code,403)

    def test_create_form_retains_signed_native_submission(self):
        self.client.force_login(self.admin)
        url=self.url("security")
        response=self.client.get(url)
        self.assertContains(response,"data-i13-create-form")
        self.assertContains(response,'name="action" value="create"')
        self.assertContains(response,'name="version" value="'+response.context["create_version"]+'"')
        self.assertContains(response,"csrfmiddlewaretoken")
        self.assertEqual(self.client.post(url,{"action":"create","kind":"account"}).status_code,400)
        response=self.client.post(url,{"action":"create","kind":"account",
            "version":response.context["create_version"]})
        self.assertEqual(response.status_code,302)
        self.assertEqual(self.client.get(response.url).status_code,200)
        self.assertNotContains(self.client.get(self.url("privacy")),"data-i13-create-form")

    def test_signed_transition_and_stale_revision(self):
        self.client.force_login(self.owner)
        url=self.url(case=self.case)
        r=self.client.get(url)
        token=self.action(r,"acknowledge")
        self.assertEqual(self.client.post(url,{"action":"acknowledge","severity":"medium"}).status_code,400)
        self.assertEqual(self.client.post(url,{"action":"acknowledge","severity":"medium","version":token}).status_code,302)
        self.case.refresh_from_db()
        self.assertEqual(self.case.status,"investigating")
        self.assertEqual(self.client.post(url,{"action":"escalate","severity":"high","version":token}).status_code,400)
        self.assertEqual(self.client.post(url,{"action":"execute","version":token}).status_code,403)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(url,{"action":"escalate","severity":"high","version":token}).status_code,403)

    def test_token_is_actor_and_target_bound(self):
        self.client.force_login(self.owner)
        r=self.client.get(self.url(case=self.case))
        token=self.action(r,"acknowledge")
        self.client.force_login(self.peer)
        self.assertEqual(self.client.post(self.url(case=self.foreign),{"action":"acknowledge","severity":"low","version":token}).status_code,400)
        self.assertEqual(self.client.post(self.url(case=self.case),{"action":"acknowledge","severity":"low","version":token}).status_code,404)

    def test_customer_html_intake_and_minimal_admin_case(self):
        self.client.force_login(self.customer)
        url=reverse("support_ticket_detail",args=[self.ticket.reference])
        response=self.client.get(url)
        self.assertContains(response,"Submit a privacy request")
        data={"action":"privacy_request","presentation":"html","kind":"access","reply_token":response.context["privacy_token"]}
        response=self.client.post(url,data,follow=True)
        self.assertContains(response,"Privacy request received")
        row=PrivacyRequest.objects.get(source_ticket=self.ticket)
        self.assertContains(response,str(row.pk))
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url("privacy",row)).status_code,404)
        self.client.force_login(self.admin)
        response=self.client.get(self.url("privacy",row))
        self.assertContains(response,"Authenticated account linked")
        self.assertNotContains(response,"Secret ticket body")
        self.assertNotContains(response,self.customer.email)
        self.assertNotContains(response,self.ticket.reference)
        self.assertEqual(self.client.post(self.url("privacy",row),{"action":"assign","assignee":self.owner.employee_profile.pk,
             "version":self.action(response,"assign")}).status_code,302)
        self.client.force_login(self.owner)
        response=self.client.get(self.url("privacy",row))
        self.assertContains(response,"Configure review")
        self.assertEqual(self.client.post(self.url("privacy",row),{"action":"configure","deadline_days":"10","version":self.action(response,"configure")}).status_code,302)
        row.refresh_from_db()
        self.assertEqual(row.status,"review")
        self.assertIsNotNone(row.due_at)

    def test_promotes_only_authorized_minimized_referral(self):
        from .iw13_safety import refer_ticket
        from .iw13_models import SafetyReferral, TrustSafetyCase
        refer_ticket(self.admin,self.ticket.pk,kind="copyright")
        referral=SafetyReferral.objects.get(ticket=self.ticket)
        self.client.force_login(self.owner)
        url=self.url("safety")
        r=self.client.get(url)
        self.assertContains(r,"Copyright concern")
        self.assertNotContains(r,"Secret ticket body")
        self.assertNotContains(r,self.ticket.reference)
        item=r.context["intake"][0]
        self.assertEqual(item["id"],referral.pk)
        response=self.client.post(url,{"action":"promote","target":referral.pk,"version":item["version"]})
        case=TrustSafetyCase.objects.get(support_referral=referral)
        self.assertRedirects(response,self.url("safety",case),fetch_redirect_response=False)
        self.assertEqual(self.client.get(url).context["intake"],[])
        self.client.force_login(self.peer)
        self.assertEqual(self.client.get(self.url("safety",case)).status_code,404)

    def test_retention_review_actions_never_dispose(self):
        self.client.force_login(self.admin)
        case=open_case(self.admin,"compliance","retention")
        url=self.url("compliance",case)
        r=self.client.get(url)
        self.assertEqual(self.client.post(url,{"action":"configure","deadline_days":"10","retention_days":"100",
            "data_class":"gallery","version":self.action(r,"configure")}).status_code,302)
        response=self.client.get(url)
        self.assertContains(response,"Disposal authorized")
        self.assertContains(response,"Advisory cutoff")
        self.assertEqual(self.client.post(url,{"action":"place_hold","version":self.action(response,"place_hold")}).status_code,302)
        case.refresh_from_db()
        self.assertTrue(case.hold_active)
        r=self.client.get(url)
        self.assertEqual(self.client.post(url,{"action":"release_hold","version":self.action(r,"release_hold")}).status_code,400)
        self.assertEqual(self.client.post(url,{"action":"dispose","version":self.action(r,"release_hold")}).status_code,403)
        case.refresh_from_db()
        self.assertTrue(case.hold_active)

    def test_register_query_growth_is_bounded(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.client.force_login(self.owner)
        with CaptureQueriesContext(connection) as baseline:
            self.assertEqual(self.client.get(self.url()).status_code,200)
        for _ in range(35):
            open_case(self.owner,"security","account")
        with CaptureQueriesContext(connection) as growth:
            response=self.client.get(self.url())
        self.assertEqual(len(response.context["rows"]),30)
        self.assertTrue(response.context["navigation"]["next_url"])
        self.assertLessEqual(len(growth),len(baseline)+1)
        page2=self.client.get(self.url()+response.context["navigation"]["next_url"])
        self.assertEqual(len(page2.context["rows"]),6)
        self.assertFalse({r["pk"] for r in response.context["rows"]}&{r["pk"] for r in page2.context["rows"]})
