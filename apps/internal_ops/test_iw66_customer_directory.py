"""IW6.6 directory behavior, security and count-free retrieval contracts."""
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.dashboard.models import StudioMembership
from apps.billing.models import Subscription
from .customer_command import refresh_customer_command, utc_day
from .models import Department, EmployeeProfile, InternalRole, CustomerCommandSnapshot, InternalAuditEvent


class CustomerDirectoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw66-admin@example.invalid",password="test")
        cls.staff={}
        for code in ("customer-support","executive","finance","engineering","marketing","ai-operations"):
            dept,_=Department.objects.get_or_create(code=code,defaults={"name":code})
            role=InternalRole.objects.create(name="IW66 "+code,code="iw66-"+code,department=dept)
            user=User.objects.create_user(email=f"iw66-{code}@example.invalid",password="test",
                account_status=User.AccountStatus.ACTIVE,email_verified=True)
            EmployeeProfile.objects.create(user=user,department=dept,role=role,
                employee_id="IW66-"+code,status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code]=user
        stamp=timezone.now()-timedelta(days=2)
        def user(name,**kw):
            return User.objects.create_user(email=f"iw66-{name}@example.invalid",password="test",
                date_joined=stamp,**kw)
        cls.client_user=user("client",first_name="Avery",last_name="Morgan",
            account_status=User.AccountStatus.ACTIVE,email_verified=True)
        cls.owner=user("owner",account_status=User.AccountStatus.RESTRICTED)
        cls.dual=user("dual",account_status=User.AccountStatus.SUSPENDED,is_active=False)
        cls.member=user("member")
        cls.bare=user("bare",first_name="Avery",last_name="Morgan")
        cls.unknown=user("unknown",account_status="unexpected")
        ClientProfile.objects.create(user=cls.client_user,display_name="Portrait Client")
        ClientProfile.objects.create(user=cls.dual,display_name="Dual Match")
        ClientProfile.objects.create(user=cls.unknown,display_name="Literal %_ Name")
        cls.studio=PhotographerProfile.objects.create(user=cls.owner,display_name="Northern Light",
            business_name="Northern Light Studio",business_type=PhotographerProfile.BusinessType.STUDIO)
        cls.studio2=PhotographerProfile.objects.create(user=cls.dual,display_name="Dual Match",
            business_name="Dual Match Studio",business_type=PhotographerProfile.BusinessType.INDIVIDUAL)
        for u,s in ((cls.member,cls.studio),(cls.member,cls.studio2),(cls.client_user,cls.studio)):
            StudioMembership.objects.create(user=u,studio=s,status=StudioMembership.Status.ACTIVE)
        StudioMembership.objects.create(user=cls.bare,studio=cls.studio,status=StudioMembership.Status.INACTIVE)

    def setUp(self):
        self.legacy=reverse("internal_ops:customers")
        self.url=reverse("internal_ops:customer_cohort")
        self.client.force_login(self.staff["customer-support"])

    def ids(self,response):
        self.assertEqual(response.status_code,200)
        return [row["pk"] for row in response.context["rows"]]

    def test_population_and_legacy_compatibility(self):
        self.assertEqual(set(self.ids(self.client.get(self.url))),
            {self.client_user.pk,self.owner.pk,self.dual.pk,self.member.pk,self.unknown.pk})
        response=self.client.get(self.legacy)
        self.assertEqual(set(self.ids(response)),{self.client_user.pk,self.owner.pk,self.dual.pk,self.unknown.pk})
        self.assertEqual([x["user"].pk for x in response.context["customer_rows"]],self.ids(response))

        self.assertContains(self.client.get(self.url,{"type":"membership_only"}),
            reverse("internal_ops:customer_detail",args=[self.member.pk]))

    def test_exact_email_uuid_and_noncustomer(self):
        for url in (self.url,self.legacy):
            for q in (self.client_user.email.upper(),str(self.client_user.pk)):
                self.assertEqual(self.ids(self.client.get(url,{"q":q})),[self.client_user.pk])
            for q in (self.bare.email,str(self.bare.pk),"absent@example.invalid"):
                self.assertEqual(self.ids(self.client.get(url,{"q":q})),[])

    def test_search_sources_literal_prefix_and_dedup(self):
        cases={"AVERY MORGAN":{self.client_user.pk},"portrait client":{self.client_user.pk},
               "Northern Light":{self.owner.pk},"dual match":{self.dual.pk},
               "av":{self.client_user.pk},"%_":set(),"Literal %_":{self.unknown.pk}}
        for query,expected in cases.items():
            self.assertEqual(set(self.ids(self.client.get(self.url,{"q":query}))),expected,query)
        self.assertEqual(self.ids(self.client.get(self.url,{"q":"Light","type":"membership_only"})),[])

    def test_inclusive_exclusive_and_combined_filters(self):
        cases=[({"type":"client"},{self.client_user.pk,self.dual.pk,self.unknown.pk}),
               ({"type":"photographer"},{self.owner.pk,self.dual.pk}),
               ({"type":"member"},{self.client_user.pk,self.member.pk}),
               ({"type":"dual_profile"},{self.dual.pk}),
               ({"type":"client_only"},{self.client_user.pk,self.unknown.pk}),
               ({"type":"photographer_only"},{self.owner.pk}),
               ({"workspace":"studio","status":"restricted","q":"Northern"},{self.owner.pk}),
               ({"status":"unknown"},{self.unknown.pk}),
               ({"type":"membership_only","workspace":"studio"},set())]
        for params,expected in cases:
            self.assertEqual(set(self.ids(self.client.get(self.url,params))),expected,params)

    def test_cohort_and_date_constraints_not_broadened(self):
        end=utc_day(timezone.now())
        params={"metric":"operational","start":(end-timedelta(days=7)).isoformat(),"end":end.isoformat()}
        self.assertEqual(len(self.ids(self.client.get(self.url,params))),5)
        self.assertEqual(self.ids(self.client.get(self.url,{"metric":"client_only","type":"photographer"})),[])
        self.assertEqual(self.client.get(self.url,{"metric":"client_only",**{k:v for k,v in params.items() if k!="metric"}}).status_code,400)
        self.assertEqual(self.client.get(self.url,{"metric":"operational","start":"bad","end":"bad"}).status_code,400)

    def test_snapshot_unavailable_measured_and_stale(self):
        response=self.client.get(self.url)
        self.assertIsNone(response.context["customer_count"])
        self.assertEqual(len(self.ids(response)),5)
        self.assertContains(response,"Population totals unavailable")
        refresh_customer_command()
        response=self.client.get(self.url,{"q":self.owner.email})
        self.assertEqual(response.context["customer_count"],5)
        self.assertEqual(len(self.ids(response)),1)
        self.assertEqual(response.context["snapshot_status"],"measured")
        self.assertEqual(self.client.get(self.legacy).context["customer_count"],4)
        later=timezone.now()+timedelta(hours=2)
        with patch("apps.internal_ops.customer_command.timezone.now",return_value=later):
            self.assertEqual(self.client.get(self.url).context["snapshot_status"],"stale")

    def test_bidirectional_keyset_with_ties_and_sort(self):
        users=User.objects.bulk_create([User(email=f"iw66-page-{i}@example.invalid",password="!",
            date_joined=self.client_user.date_joined) for i in range(112)])
        ClientProfile.objects.bulk_create([ClientProfile(user=u) for u in users])
        for sort in ("newest","oldest"):
            first=self.client.get(self.url,{"sort":sort})
            second=self.client.get(self.url+first.context["navigation"]["next_url"])
            third=self.client.get(self.url+second.context["navigation"]["next_url"])
            self.assertEqual([len(self.ids(x)) for x in (first,second,third)],[50,50,17])
            combined=self.ids(first)+self.ids(second)+self.ids(third)
            self.assertEqual(len(set(combined)),117)
            self.assertEqual(combined,sorted(combined,reverse=sort=="newest"))
            previous=self.client.get(self.url+third.context["navigation"]["previous_url"])
            self.assertEqual(self.ids(previous),self.ids(second))
            back=self.client.get(self.url+previous.context["navigation"]["previous_url"])
            self.assertEqual(self.ids(back),self.ids(first))

    def test_cursor_filter_route_actor_and_signature_binding(self):
        users=User.objects.bulk_create([User(email=f"iw66-tamper-{i}@example.invalid",password="!",
            date_joined=self.client_user.date_joined) for i in range(55)])
        ClientProfile.objects.bulk_create([ClientProfile(user=u) for u in users])
        first=self.client.get(self.url,{"metric":"operational"})
        token_url=first.context["navigation"]["next_url"]
        self.assertEqual(self.ids(self.client.get(self.url+token_url+"x")),self.ids(first))
        changed=token_url.replace("metric=operational","metric=membership_only")
        self.assertEqual(self.ids(self.client.get(self.url+changed)),[self.member.pk])
        self.assertEqual(self.ids(self.client.get(self.legacy+token_url)),self.ids(self.client.get(self.legacy)))
        self.client.force_login(self.staff["executive"])
        self.assertEqual(self.ids(self.client.get(self.url+token_url)),self.ids(first))

    def test_role_and_security_metric_gates(self):
        self.assertEqual(self.client.get(self.url,{"metric":"unverified"}).status_code,403)
        self.client.force_login(self.staff["executive"])
        self.assertEqual(self.client.get(self.url,{"metric":"unverified"}).status_code,200)
        for actor in (self.bare,*[self.staff[k] for k in ("finance","engineering","marketing","ai-operations")]):
            self.client.force_login(actor)
            for url in (self.url,self.legacy):
                self.assertEqual(self.client.get(url).status_code,403)
        self.client.force_login(self.staff["customer-support"])
        EmployeeProfile.objects.filter(user=self.staff["customer-support"]).update(status=EmployeeProfile.Status.SUSPENDED)
        self.assertEqual(self.client.get(self.url).status_code,403)

    def test_live_membership_revocation_and_projection(self):
        response=self.client.get(self.url,{"type":"member"})
        self.assertEqual(set(self.ids(response)),{self.client_user.pk,self.member.pk})
        StudioMembership.objects.filter(user=self.member).update(status=StudioMembership.Status.SUSPENDED)
        self.assertEqual(self.ids(self.client.get(self.url,{"type":"membership_only"})),[])
        for row in self.client.get(self.url).context["rows"]:
            self.assertEqual(set(row),{"pk","email","date_joined","account_status","has_member",
                "classification","legacy","display_name","business_name","status_label","plan_name"})
            self.assertIsNone(row["plan_name"])

    def test_request_query_budget_and_no_global_count_or_writes(self):
        refresh_customer_command()
        before=(Subscription.objects.count(),InternalAuditEvent.objects.count(),
                CustomerCommandSnapshot.objects.get(version=1).payload)
        for url,params in ((self.url,{}),(self.url,{"q":"Northern"}),(self.legacy,{"q":self.client_user.email})):
            with CaptureQueriesContext(connection) as captured:
                response=self.client.get(url,params)
            self.assertEqual(response.status_code,200)
            self.assertLessEqual(len(captured),10)
            for query in captured.captured_queries:
                sql=query["sql"].lower()
                self.assertNotIn(" offset ",sql)
                if "accounts_user" in sql and ("accounts_clientprofile" in sql or "accounts_photographerprofile" in sql):
                    self.assertNotIn("count(",sql)
        self.assertEqual(before,(Subscription.objects.count(),InternalAuditEvent.objects.count(),
            CustomerCommandSnapshot.objects.get(version=1).payload))

    def test_invalid_inputs_and_methods(self):
        for params in ({"q":"x"*255},{"type":"madeup"},{"status":"madeup"},{"workspace":"madeup"},
                       {"sort":"madeup"},{"metric":"madeup"},{"start":"2026-01-01"}):
            self.assertEqual(self.client.get(self.url,params).status_code,400,params)
        self.assertEqual(self.client.post(self.url).status_code,405)
        self.assertEqual(self.client.post(self.legacy).status_code,405)

    def test_additional_filter_capabilities_are_enforced_before_queries(self):
        from django.core.exceptions import PermissionDenied
        from .customer_command import live_cohort
        from .access import Capability
        from . import customer_command
        real=customer_command.has_capability
        def restricted(actor,cap,*args,**kwargs):
            return False if cap==Capability.PHOTOGRAPHER_READ else real(actor,cap,*args,**kwargs)
        with patch("apps.internal_ops.customer_command.has_capability",side_effect=restricted):
            with self.assertRaises(PermissionDenied):
                live_cohort(self.staff["customer-support"],"operational",additional_keys=("studio",))
            self.assertEqual(self.client.get(self.url,{"workspace":"studio"}).status_code,403)
            self.assertEqual(self.client.get(self.url,{"type":"member"}).status_code,403)

    def test_broad_multisource_search_keyset_applies_scope_before_limit(self):
        users=User.objects.bulk_create([User(email=f"iw66-shared-{i}@example.invalid",password="!",
            date_joined=self.client_user.date_joined) for i in range(70)])
        ClientProfile.objects.bulk_create([ClientProfile(user=u,display_name="Shared portrait")
            for u in users])
        PhotographerProfile.objects.bulk_create([PhotographerProfile(user=u,
            slug=f"iw66-shared-{i}",business_name="Shared studio") for i,u in enumerate(users[:20])])
        for sort in ("newest","oldest"):
            params={"q":"shared","sort":sort,"type":"client"}
            first=self.client.get(self.url,params)
            second=self.client.get(self.url+first.context["navigation"]["next_url"])
            combined=self.ids(first)+self.ids(second)
            self.assertEqual(len(combined),70)
            self.assertEqual(combined,sorted((u.pk for u in users),reverse=sort=="newest"))
            previous=self.client.get(self.url+second.context["navigation"]["previous_url"])
            self.assertEqual(self.ids(previous),self.ids(first))
            owners=self.client.get(self.url,{"q":"shared","type":"photographer","sort":sort})
            self.assertEqual(set(self.ids(owners)),{u.pk for u in users[:20]})

    def test_search_keyset_multiple_sources_matches_reference(self):
        from .customer_command import live_cohort
        from .customer_directory import _search
        stamp = self.client_user.date_joined
        users = User.objects.bulk_create([
            User(email=f"iw66-multi-{i}@example.invalid", password="!",
                 date_joined=stamp, first_name="Shared" if i % 2 else "")
            for i in range(123)])
        ClientProfile.objects.bulk_create([
            ClientProfile(user=u, display_name="Shared" if i % 3 else "Other")
            for i, u in enumerate(users)])
        actor = self.staff["customer-support"]
        for sort, ordering in (("newest", ("-date_joined", "-pk")),
                               ("oldest", ("date_joined", "pk"))):
            for metric in ("operational", "legacy", "client_only"):
                expected = list(_search(live_cohort(actor, metric), "Shared")
                                .order_by(*ordering).values_list("pk", flat=True))
                page = self.client.get(self.url, {"q": "Shared", "sort": sort, "metric": metric})
                actual = self.ids(page)
                while page.context["navigation"]["next_url"]:
                    page = self.client.get(self.url + page.context["navigation"]["next_url"])
                    actual.extend(self.ids(page))
                self.assertEqual(actual, expected)
                self.assertEqual(len(actual), len(set(actual)))

    def test_source_implication_preserves_all_authorized_cohort_predicates(self):
        from .customer_command import FILTERS, _authorized_cohort_predicates, _cohort_queryset
        from django.db.models import Q
        for profile in ("client_profile", "photographer_profile"):
            positive = Q(**{profile + "__isnull": False})
            for metric in FILTERS:
                predicates = _authorized_cohort_predicates(self.admin, metric)
                reference = _cohort_queryset(predicates).filter(positive)
                candidate = _cohort_queryset(predicates, matched_profile=profile).filter(positive)
                self.assertEqual(set(candidate.values_list("pk", flat=True)),
                                 set(reference.values_list("pk", flat=True)), (profile, metric))
            for additional in (("client_only",), ("photographer_only",), ("member_accounts",),
                               ("dual_profile",), ("studio",), ("status_restricted",)):
                predicates = _authorized_cohort_predicates(self.admin, "legacy", additional_keys=additional)
                reference = _cohort_queryset(predicates).filter(positive)
                candidate = _cohort_queryset(predicates, matched_profile=profile).filter(positive)
                self.assertEqual(set(candidate.values_list("pk", flat=True)),
                                 set(reference.values_list("pk", flat=True)), (profile, additional))

    def test_adaptive_prefix_fallback_and_dense_probe_preserve_exact_pages(self):
        from .customer_command import live_cohort
        from .customer_directory import _search, ORDERED_PROBE_SIZE
        now = timezone.now()
        # In both directions an entire raw-key probe may consist of unrelated
        # accounts. The fallback must not drop eligible matches beyond it.
        for label, stamp in (("old", now-timedelta(days=30)), ("new", now+timedelta(days=1))):
            User.objects.bulk_create([
                User(email=f"unrelated-{label}-{i}@example.invalid", password="!", date_joined=stamp)
                for i in range(ORDERED_PROBE_SIZE+15)])
        stamp = now-timedelta(days=10)
        users = User.objects.bulk_create([
            User(email=f"adaptive-{i}@example.invalid", password="!", date_joined=stamp,
                 first_name="ZX account" if i % 4 == 0 else "",
                 account_status=User.AccountStatus.ACTIVE)
            for i in range(135)])
        ClientProfile.objects.bulk_create([
            ClientProfile(user=u, display_name="ZX client" if i % 3 == 0 else "Unrelated")
            for i, u in enumerate(users[:110])])
        PhotographerProfile.objects.bulk_create([
            PhotographerProfile(user=u, slug=f"adaptive-{i}", business_name="ZX studio")
            for i, u in enumerate(users[70:130])])
        StudioMembership.objects.bulk_create([
            StudioMembership(user=u, studio=self.studio, status=StudioMembership.Status.ACTIVE)
            for u in users[130:]])
        actor = self.staff["customer-support"]
        def verify(query, sort, metric, kind="all"):
            from .customer_directory import TYPES
            ordering = ("-date_joined", "-pk") if sort == "newest" else ("date_joined", "pk")
            additional = (TYPES[kind],) if TYPES[kind] else ()
            expected = list(_search(live_cohort(actor, metric, additional_keys=additional), query)
                            .order_by(*ordering).values_list("pk", flat=True))
            page = self.client.get(self.url, {"q": query, "metric": metric, "sort": sort, "type": kind})
            first = self.ids(page)
            actual = list(first)
            previous = None
            while page.context["navigation"]["next_url"]:
                previous = page
                page = self.client.get(self.url+page.context["navigation"]["next_url"])
                actual.extend(self.ids(page))
            self.assertEqual(actual, expected)
            self.assertEqual(len(actual), len(set(actual)))
            if previous is not None:
                back = self.client.get(self.url+page.context["navigation"]["previous_url"])
                self.assertEqual(self.ids(back), self.ids(previous))
        for sort in ("newest", "oldest"):
            for query, metric, kind in (("ZX", "operational", "all"), ("ZX", "legacy", "all"),
                                        ("ZX", "operational", "photographer"),
                                        ("ZX", "operational", "client_only"),
                                        ("ZX", "operational", "member"),
                                        ("no-such-prefix", "operational", "all")):
                verify(query, sort, metric, kind)
        # Dense recent profile/name matches should fill the ordered window.
        dense = User.objects.bulk_create([
            User(email=f"zz-dense-{i}@example.invalid", password="!", date_joined=now+timedelta(days=2))
            for i in range(80)])
        ClientProfile.objects.bulk_create([ClientProfile(user=u) for u in dense])
        with CaptureQueriesContext(connection) as captured:
            page = self.client.get(self.url, {"q": "zz", "sort": "newest"})
        self.assertEqual(len(self.ids(page)), 50)
        self.assertLessEqual(len(captured), 10)
        verify("zz", "newest", "operational")


    def test_legacy_ordered_fallback_skips_clustered_nonprofile_accounts(self):
        from .customer_command import live_cohort
        from .customer_directory import ORDERED_PROBE_SIZE
        now = timezone.now()
        for label, stamp in (("new", now+timedelta(days=2)), ("old", now-timedelta(days=20))):
            members = User.objects.bulk_create([
                User(email=f"cluster-{label}-{i}@example.invalid", password="!", date_joined=stamp)
                for i in range(ORDERED_PROBE_SIZE*3)])
            StudioMembership.objects.bulk_create([
                StudioMembership(user=u, studio=self.studio, status=StudioMembership.Status.ACTIVE)
                for u in members])
        people = User.objects.bulk_create([
            User(email=f"legacy-cluster-{i}@example.invalid", password="!", date_joined=now)
            for i in range(125)])
        ClientProfile.objects.bulk_create([ClientProfile(user=u) for u in people])
        PhotographerProfile.objects.bulk_create([
            PhotographerProfile(user=u, slug=f"legacy-cluster-{i}", business_name="Cluster Studio")
            for i,u in enumerate(people[70:])])
        for sort, order in (("newest", ("-date_joined","-pk")), ("oldest", ("date_joined","pk"))):
            reference = list(live_cohort(self.staff["customer-support"],"legacy")
                             .order_by(*order).values_list("pk",flat=True))
            with CaptureQueriesContext(connection) as captured:
                first = self.client.get(self.legacy, {"sort": sort})
            self.assertLessEqual(len(captured),10)
            if connection.vendor == "postgresql":
                self.assertTrue(any("directory_branch_ordered" in q["sql"] for q in captured))
            self.assertEqual(self.ids(first),reference[:50])
            second = self.client.get(self.legacy+first.context["navigation"]["next_url"])
            third = self.client.get(self.legacy+second.context["navigation"]["next_url"])
            self.assertEqual(self.ids(first)+self.ids(second)+self.ids(third), reference)
            back = self.client.get(self.legacy+third.context["navigation"]["previous_url"])
            self.assertEqual(self.ids(back),self.ids(second))

    def test_two_word_source_branches_and_bounded_hydration_match_reference(self):
        from .customer_command import live_cohort
        from .customer_directory import _search
        stamp = timezone.now()
        users = User.objects.bulk_create([
            User(email=f"phrase-{i}@example.invalid",password="!",date_joined=stamp,
                 first_name="Silver" if i%3==0 else "Silver River" if i%3==1 else "",
                 last_name="River" if i%3==0 else "")
            for i in range(132)])
        ClientProfile.objects.bulk_create([
            ClientProfile(user=u,display_name="Silver River" if i%2==0 else "Unrelated")
            for i,u in enumerate(users[:100])])
        PhotographerProfile.objects.bulk_create([
            PhotographerProfile(user=u,slug=f"phrase-{i}",business_name="Silver River Studio")
            for i,u in enumerate(users[65:125])])
        # This matching account has no qualifying profile or membership.
        User.objects.create(email="phrase-bare@example.invalid",first_name="Silver",
                            last_name="River",date_joined=stamp)
        for metric,url in (("legacy",self.legacy),("operational",self.url)):
            for sort,order in (("newest",("-date_joined","-pk")),("oldest",("date_joined","pk"))):
                expected = list(_search(live_cohort(self.staff["customer-support"],metric),"Silver River")
                                .order_by(*order).values_list("pk",flat=True))
                with CaptureQueriesContext(connection) as captured:
                    response = self.client.get(url,{"q":"Silver River","sort":sort})
                self.assertLessEqual(len(captured),10)
                if connection.vendor == "postgresql":
                    self.assertTrue(any("directory_hydration" in q["sql"] for q in captured))
                actual = self.ids(response)
                while response.context["navigation"]["next_url"]:
                    response = self.client.get(url+response.context["navigation"]["next_url"])
                    actual.extend(self.ids(response))
                self.assertEqual(actual,expected)
                self.assertEqual(len(actual),len(set(actual)))


    def test_nonempty_search_and_factored_pair_preserve_original_semantics(self):
        from django.db.models import Q
        from .customer_command import live_cohort
        from .customer_directory import _search
        # Independent reference for the pre-C5.3 search contract. Do not
        # derive expected IDs from the optimized predicate builder.
        people = User.objects.bulk_create([
            User(email=f"factored-{i}@example.invalid",password="!",first_name=first,last_name=last)
            for i,(first,last) in enumerate((
                ("Silver River",""),("Silver","River"),("","Silver River"),
                ("Silver","Other"),("Other","River"),("",""),("silver RIVER",""),
                ("Silvery","Riverbank"),("Literal %_",""),("Silver  River",""),
            ))])
        ClientProfile.objects.bulk_create([
            ClientProfile(user=u,display_name="Silver River" if i==5 else "")
            for i,u in enumerate(people)])
        PhotographerProfile.objects.bulk_create([
            PhotographerProfile(user=people[4],slug="factored-owner",business_name="Silver River"),
            PhotographerProfile(user=people[5],slug="factored-dual",display_name="Silver River"),
        ])
        for metric,url in (("operational",self.url),("legacy",self.legacy)):
            scope=live_cohort(self.staff["customer-support"],metric)
            for term in ("Silver River","Silver  River","SILVER RIVER","si","%_","River","absent"," "):
                term=term.strip()
                if term:
                    lookup="istartswith" if len(term)<3 else "icontains"
                    original=Q()
                    for field in ("email","first_name","last_name","client_profile__display_name",
                                  "photographer_profile__display_name","photographer_profile__business_name"):
                        original |= Q(**{field+"__"+lookup:term})
                    parts=term.split()
                    if len(parts)==2 and all(len(p)>=3 for p in parts):
                        original |= Q(first_name__icontains=parts[0],last_name__icontains=parts[1])
                    expected=set(scope.filter(original).values_list("pk",flat=True))
                else:
                    expected=set(scope.values_list("pk",flat=True))
                self.assertEqual(set(_search(scope,term).values_list("pk",flat=True)),expected)
                self.assertEqual(set(self.ids(self.client.get(url,{"q":term}))),expected)
