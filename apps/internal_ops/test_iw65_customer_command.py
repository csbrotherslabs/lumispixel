"""IW6.5 aggregate, privacy, bounded HTTP and snapshot integrity contracts."""
from datetime import timedelta
from unittest.mock import patch
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.dashboard.models import StudioMembership
from .models import CustomerCommandSnapshot, Department, InternalRole, EmployeeProfile, MetricSnapshot
from .customer_command import refresh_customer_command, command_snapshot, VERSION, utc_day


class CustomerCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw65-admin@example.invalid",password="test")
        cls.staff={}
        for code in ("customer-support","executive","finance","engineering","marketing"):
            dept,_=Department.objects.get_or_create(code=code,defaults={"name":code})
            role=InternalRole.objects.create(name=f"IW65 {code}",code=f"iw65-{code}",department=dept)
            u=User.objects.create_user(email=f"iw65-{code}@example.invalid",password="test",
                account_status=User.AccountStatus.ACTIVE,email_verified=True)
            EmployeeProfile.objects.create(user=u,department=dept,role=role,
                employee_id=f"IW65-{code}",status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code]=u
        def user(label,days=2,**kw):
            return User.objects.create_user(email=f"iw65-{label}@example.invalid",password="test",
                date_joined=timezone.now()-timedelta(days=days),**kw)
        cls.client_user=user("client",account_status=User.AccountStatus.ACTIVE,email_verified=True)
        cls.owner=user("owner",days=10,account_status=User.AccountStatus.RESTRICTED)
        cls.dual=user("dual",days=40,account_status=User.AccountStatus.SUSPENDED,is_active=False)
        cls.member=user("member",days=100)
        cls.bare=user("bare")
        cls.unknown=user("unknown",days=1,account_status="unexpected")
        for u in (cls.client_user,cls.dual,cls.unknown):
            ClientProfile.objects.create(user=u)
        cls.studio=PhotographerProfile.objects.create(user=cls.owner,slug="iw65-owner",
            business_type=PhotographerProfile.BusinessType.STUDIO)
        cls.studio2=PhotographerProfile.objects.create(user=cls.dual,slug="iw65-dual")
        StudioMembership.objects.create(user=cls.member,studio=cls.studio,status=StudioMembership.Status.ACTIVE)
        StudioMembership.objects.create(user=cls.member,studio=cls.studio2,status=StudioMembership.Status.ACTIVE)
        StudioMembership.objects.create(user=cls.client_user,studio=cls.studio,status=StudioMembership.Status.ACTIVE)
        StudioMembership.objects.create(user=cls.bare,studio=cls.studio,status=StudioMembership.Status.INACTIVE)

    def setUp(self):
        self.url=reverse("internal_ops:customer_command")
        self.cohort=reverse("internal_ops:customer_cohort")
        self.client.force_login(self.staff["customer-support"])

    def test_population_and_period_reconciliation(self):
        refresh_customer_command()
        data=command_snapshot(self.admin,90)
        counts={key:metric["value"] for key,metric in data["metrics"].items()}
        expected={"operational":5,"legacy":4,"client_only":2,"photographer_only":1,
                  "dual_profile":1,"membership_only":1,"client_profiles":3,
                  "photographer_profiles":2,"member_accounts":2,"login_eligible":3,
                  "attention":3,"unverified":4,"studio":1,"individual":1,"business_unknown":0,
                  "status_unknown":1}
        for key,value in expected.items():
            self.assertEqual(counts[key],value,key)
        self.assertEqual(data["registrations"],4)
        self.assertEqual(command_snapshot(self.admin,30)["registrations"],3)
        self.assertEqual(command_snapshot(self.admin,7)["registrations"],2)
        self.assertEqual(len(data["trend"]),90)
        self.assertEqual(data["status"],"measured")
        self.assertEqual(MetricSnapshot.objects.count(),0)
        payload=CustomerCommandSnapshot.objects.get(pk=VERSION).payload
        self.assertNotIn("@example",repr(payload))
        self.assertNotIn(str(self.owner.pk),repr(payload))

    def test_missing_invalid_and_measured_zero(self):
        self.assertContains(self.client.get(self.url),"Customer metrics are unavailable")
        self.assertIsNone(command_snapshot(self.admin)["metrics"]["operational"]["value"])
        refresh_customer_command()
        self.assertEqual(command_snapshot(self.admin)["metrics"]["business_unknown"]["value"],0)
        CustomerCommandSnapshot.objects.filter(pk=VERSION).update(payload={"invalid":True})
        self.assertEqual(command_snapshot(self.admin)["status"],"unavailable")

    def test_stale_and_failed_refresh_preserve_last_good(self):
        refresh_customer_command()
        before=CustomerCommandSnapshot.objects.get(pk=VERSION)
        with patch("apps.internal_ops.customer_command._collect",side_effect=RuntimeError("synthetic")):
            with self.assertRaises(RuntimeError):
                refresh_customer_command()
        row=CustomerCommandSnapshot.objects.get(pk=VERSION)
        self.assertEqual(row.payload,before.payload)
        self.assertEqual(row.calculated_at,before.calculated_at)
        self.assertIsNotNone(row.refresh_failed_at)
        self.assertEqual(command_snapshot(self.admin)["status"],"stale")
        refresh_customer_command()
        self.assertEqual(command_snapshot(self.admin)["status"],"measured")
        with patch("apps.internal_ops.customer_command.timezone.now",return_value=timezone.now()+timedelta(hours=2)):
            self.assertEqual(command_snapshot(self.admin)["status"],"stale")

    def test_dashboard_authorization_and_field_projection(self):
        refresh_customer_command()
        response=self.client.get(self.url)
        self.assertContains(response,"Customer Command Center")
        self.assertNotContains(response,"Email not verified")
        self.assertNotContains(response,"Billing &amp; usage")
        self.assertNotContains(response,self.owner.email)
        self.assertNotIn("unverified",command_snapshot(self.staff["customer-support"])["metrics"])
        self.assertEqual(self.client.get(self.cohort,{"metric":"unverified"}).status_code,403)
        self.client.force_login(self.staff["executive"])
        self.assertContains(self.client.get(self.url),"Email not verified")
        self.assertEqual(self.client.get(self.cohort,{"metric":"unverified"}).status_code,200)
        for actor in (self.bare,self.staff["finance"],self.staff["engineering"],self.staff["marketing"]):
            self.client.force_login(actor)
            self.assertEqual(self.client.get(self.url).status_code,403)
            self.assertEqual(self.client.get(self.cohort).status_code,403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code,302)

    def test_live_cohort_matches_snapshot_and_membership_only(self):
        refresh_customer_command()
        report=command_snapshot(self.admin)
        self.client.force_login(self.admin)
        for key,metric in report["metrics"].items():
            response=self.client.get(self.cohort,{"metric":key})
            self.assertEqual(response.status_code,200,key)
            self.assertEqual(len(response.context["rows"]),metric["value"],key)
        response=self.client.get(self.cohort,{"metric":"membership_only"})
        self.assertEqual([row["pk"] for row in response.context["rows"]],[self.member.pk])
        self.assertContains(response,"Customer 360 pending")
        self.assertNotContains(response,reverse("internal_ops:customer_detail",args=[self.member.pk]))
        end=utc_day(timezone.now())
        response=self.client.get(self.cohort,{"metric":"operational","start":(end-timedelta(days=7)).isoformat(),"end":end.isoformat()})
        self.assertEqual(len(response.context["rows"]),2)

    def test_cohort_keyset_and_filter_tampering(self):
        users=User.objects.bulk_create([User(email=f"iw65-page-{i}@example.invalid",password="!",
            date_joined=self.client_user.date_joined) for i in range(55)])
        ClientProfile.objects.bulk_create([ClientProfile(user=u) for u in users])
        first=self.client.get(self.cohort,{"metric":"client_only"})
        self.assertEqual(len(first.context["rows"]),50)
        next_url=first.context["navigation"]["next_url"]
        self.assertTrue(next_url)
        second=self.client.get(self.cohort+next_url)
        ids=lambda response:{r["pk"] for r in response.context["rows"]}
        self.assertFalse(ids(first)&ids(second))
        self.assertEqual(len(ids(first)|ids(second)),57)
        changed=self.client.get(self.cohort+next_url.replace("client_only","membership_only"))
        self.assertEqual([r["pk"] for r in changed.context["rows"]],[self.member.pk])
        self.assertEqual(self.client.get(self.cohort,{"metric":"unknown"}).status_code,400)

    def test_dashboard_get_is_bounded_read_only(self):
        refresh_customer_command()
        before=CustomerCommandSnapshot.objects.get(pk=VERSION).payload
        with CaptureQueriesContext(connection) as probe:
            response=self.client.get(self.url,{"days":90})
        self.assertEqual(response.status_code,200)
        self.assertLessEqual(len(probe),12)
        for q in probe.captured_queries:
            sql=q["sql"].lower()
            self.assertNotIn("accounts_clientprofile",sql)
            self.assertNotIn("dashboard_studiomembership",sql)
            self.assertNotIn("accounts_photographerprofile",sql)
        self.assertEqual(CustomerCommandSnapshot.objects.get(pk=VERSION).payload,before)
        self.assertEqual(self.client.post(self.url).status_code,405)
        self.assertEqual(self.client.post(self.cohort).status_code,405)
        self.assertEqual(self.client.get(self.url,{"days":365}).status_code,400)
        self.assertEqual(self.client.get(self.cohort,{"start":"bad","end":"bad"}).status_code,400)

    def test_revoked_assignment_denied(self):
        EmployeeProfile.objects.filter(user=self.staff["customer-support"]).update(status=EmployeeProfile.Status.SUSPENDED)
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.client.get(self.cohort).status_code,403)

    def test_single_customer_sidebar_and_shared_module_navigation(self):
        self.client.force_login(self.admin)
        from django.utils.html import escape
        for path in (self.url,self.cohort,reverse("internal_ops:customers"),
                     reverse("internal_ops:customer_detail",args=[self.owner.pk])):
            response=self.client.get(path)
            self.assertContains(response,'aria-label="Customers"',count=1)
            self.assertNotContains(response,'aria-label="Customer Overview"')
            self.assertContains(response,'aria-label="Customer module navigation"',count=1)
            self.assertContains(response,'title="Customers" aria-label="Customers"')
            self.assertContains(response,'href="'+escape(self.url)+'" title="Customers"')
            self.assertContains(response,"Coming later")
        self.client.force_login(self.staff["finance"])
        response=self.client.get(reverse("internal_ops:dashboard"))
        self.assertNotContains(response,'aria-label="Customers"')

    def test_visualization_preserves_counts_and_missing_state(self):
        missing=self.client.get(self.url)
        self.assertIsNone(missing.context["total"])
        self.assertEqual(missing.context["trend_ticks"],[])
        self.assertContains(missing,"Unavailable")
        refresh_customer_command()
        response=self.client.get(self.url,{"days":90})
        self.assertEqual(sum(m["value"] for m in response.context["composition"]),5)
        self.assertEqual(sum(m["value"] for m in response.context["status_cards"]),5)
        self.assertAlmostEqual(sum(m["percent"] for m in response.context["composition"]),100)
        self.assertEqual(len(response.context["trend"]),90)
        self.assertTrue(all(0<=d["bar_height"]<=126 for d in response.context["trend"]))
        self.assertNotIn("unverified",{m["key"] for m in response.context["definitions"]})
        self.assertNotIn("unverified",{m["key"] for m in response.context["attention_cards"]})
        self.assertEqual(response.context["headline"][0]["value"],5)
        self.assertContains(response,"Population reconciliation &amp; metric definitions")
        self.assertContains(response,"Customer composition")
