"""Integrated canonical account, workspace, resource and privacy contracts."""
from uuid import uuid4
from django.test import TestCase
from django.urls import reverse
from django.db import connection
from django.test.utils import CaptureQueriesContext
from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.dashboard.models import StudioMembership
from apps.billing.models import Subscription, AIUsageAccount, AIUsagePeriod
from apps.galleries.models import Gallery
from .models import Department, InternalRole, EmployeeProfile, InternalAuditEvent, SupportTicket

class Operations360Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw679-admin@example.invalid",password="test")
        cls.staff={}
        for code in ("customer-support","executive","finance","engineering","ai-operations"):
            d,_=Department.objects.get_or_create(code=code,defaults={"name":code})
            role=InternalRole.objects.create(name="IW679 "+code,code="iw679-"+code,department=d)
            u=User.objects.create_user(email=f"iw679-{code}@example.invalid",password="test",
                account_status="active",email_verified=True)
            EmployeeProfile.objects.create(user=u,department=d,role=role,employee_id="IW679-"+code,status="active")
            cls.staff[code]=u
        def user(name):
            return User.objects.create_user(email=f"iw679-{name}@example.invalid",password="test",
                account_status="active",email_verified=True)
        cls.owner=user("owner")
        cls.client_user=user("client")
        cls.member=user("member")
        cls.bare=user("bare")
        cls.other=user("other")
        ClientProfile.objects.create(user=cls.owner,marketing_emails=True)
        ClientProfile.objects.create(user=cls.client_user)
        cls.studio=PhotographerProfile.objects.create(user=cls.owner,business_name="Northstar Studio",slug="iw679-studio",business_type="studio")
        cls.studio2=PhotographerProfile.objects.create(user=cls.other,business_name="Other Studio",slug="iw679-other")
        StudioMembership.objects.create(user=cls.member,studio=cls.studio,status="active")
        StudioMembership.objects.create(user=cls.owner,studio=cls.studio2,status="active")
        Gallery.objects.create(photographer=cls.studio,name="SECRET GALLERY IW679",slug="iw679-gallery",storage_used=4096)
        Gallery.objects.create(photographer=cls.studio2,name="OTHER GALLERY IW679",slug="iw679-other-gallery",storage_used=9999)
        SupportTicket.objects.create(requester=cls.owner,subject="SECRET SUBJECT IW679",description="SECRET BODY IW679",category="other")

    def detail(self,user):
        return reverse("internal_ops:customer_detail",args=[user.pk])

    def workspace(self,studio):
        return reverse("internal_ops:photographer_detail",args=[studio.pk])

    def test_all_operational_identities_and_missing(self):
        self.client.force_login(self.staff["customer-support"])
        for user,kind in ((self.owner,"Dual Profile"),(self.other,"Photographer Only"),(self.member,"Membership Only"),(self.client_user,"Client Only")):
            response=self.client.get(self.detail(user))
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.context["customer"]["classification"],kind)
        for pk in (self.bare.pk,uuid4()):
            self.assertEqual(self.client.get(reverse("internal_ops:customer_detail",args=[pk])).status_code,404)

    def test_resource_and_security_scope(self):
        self.client.force_login(self.staff["customer-support"])
        for url in (self.detail(self.owner),self.workspace(self.studio)):
            response=self.client.get(url)
            self.assertEqual(response.context["resources"],{})
            self.assertNotContains(response,"SECRET GALLERY IW679")
            self.assertNotContains(response,"Email verification")
        self.assertNotContains(self.client.get(self.detail(self.owner)),"Marketing emails")
        self.client.force_login(self.staff["executive"])
        response=self.client.get(self.detail(self.owner))
        self.assertContains(response,"Marketing emails")
        self.assertContains(response,"Email verification")
        self.assertEqual(response.context["resources"]["storage"],{"galleries":1,"bytes":4096})
        self.assertNotContains(response,"SECRET SUBJECT IW679")
        self.assertEqual(self.client.get(self.workspace(self.studio2)).context["resources"]["storage"]["bytes"],9999)

    def test_member_cannot_inherit_resources_and_revocation(self):
        self.client.force_login(self.admin)
        response=self.client.get(self.detail(self.member))
        self.assertEqual(response.context["resources"],{})
        self.assertEqual(response.context["memberships"][0]["studio_id"],self.studio.pk)
        StudioMembership.objects.filter(user=self.member).update(status="access_suspended")
        self.assertEqual(self.client.get(self.detail(self.member)).status_code,404)

    def test_photographer_directory_grain_search_and_links(self):
        self.client.force_login(self.staff["customer-support"])
        url=reverse("internal_ops:photographer_list")
        response=self.client.get(url)
        self.assertEqual({row["workspace_id"] for row in response.context["rows"]},{self.studio.pk,self.studio2.pk})
        self.assertContains(response,self.workspace(self.studio))
        self.assertEqual([row["workspace_id"] for row in self.client.get(url,{"q":"Northstar","workspace":"studio"}).context["rows"]],[self.studio.pk])
        self.assertEqual(self.client.get(url,{"metric":"operational","q":self.member.email}).context["rows"],[])
        self.assertNotContains(self.client.get(reverse("internal_ops:customers")),"<th scope=\"col\">Plan</th>")

    def test_denied_routes_do_not_write_audit(self):
        before=InternalAuditEvent.objects.count()
        for actor in (self.bare,self.staff["finance"],self.staff["engineering"],self.staff["ai-operations"]):
            self.client.force_login(actor)
            for url in (self.detail(self.owner),self.workspace(self.studio),reverse("internal_ops:photographer_list")):
                self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(InternalAuditEvent.objects.count(),before)

    def test_read_only_methods_and_audit(self):
        self.client.force_login(self.admin)
        before=InternalAuditEvent.objects.count()
        for url in (self.detail(self.owner),self.workspace(self.studio)):
            self.assertEqual(self.client.post(url).status_code,405)
            self.assertEqual(self.client.head(url).status_code,200)
        self.assertEqual(InternalAuditEvent.objects.count(),before)
        self.assertEqual(self.client.get(self.detail(self.owner)).status_code,200)
        self.assertEqual(self.client.get(self.workspace(self.studio)).status_code,200)
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.customer.view",target_id=str(self.owner.pk)).count(),1)
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.photographer.view",target_id=str(self.studio.pk)).count(),1)

    def test_no_provisioning_or_unbounded_rows(self):
        Subscription.objects.filter(photographer=self.studio).delete()
        AIUsagePeriod.objects.filter(account__photographer=self.studio).delete()
        before=(Subscription.objects.count(),AIUsageAccount.objects.count(),AIUsagePeriod.objects.count())
        self.client.force_login(self.admin)
        for url in (self.detail(self.owner),self.workspace(self.studio)):
            with CaptureQueriesContext(connection) as queries:
                response=self.client.get(url)
            self.assertEqual(response.status_code,200)
            self.assertLessEqual(len(queries),15)
            self.assertIsNone(response.context["resources"]["billing"])
            self.assertIsNone(response.context["resources"]["ai"])
        self.assertEqual(before,(Subscription.objects.count(),AIUsageAccount.objects.count(),AIUsagePeriod.objects.count()))

    def test_legacy_intelligence_population_unchanged(self):
        from .customer_views import _customer_queryset
        from .intelligence_customers import _customer_readings
        from types import SimpleNamespace
        from datetime import timedelta
        from django.utils import timezone
        self.assertEqual(set(_customer_queryset().values_list("pk", flat=True)),
            {self.owner.pk, self.other.pk, self.client_user.pk})
        now = timezone.now()
        readings = {r.key: r.value for r in _customer_readings(
            SimpleNamespace(start=now-timedelta(days=1), end=now))}
        self.assertEqual(readings["customer.registered"], 3)
        self.assertEqual(readings["customer.photographers"], 2)
        self.assertEqual(readings["customer.clients"], 2)
        self.assertEqual(readings["customer.overlap"], 1)
