"""IW6.3 classification, bounded reads, authorization and reconciliation."""
from datetime import timedelta
from itertools import product
from uuid import uuid4

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.billing.models import Subscription, AIUsageAccount
from apps.clients.models import Client
from apps.dashboard.models import StudioMembership, StudioRole
from .models import Department, InternalRole, EmployeeProfile, InternalAuditEvent
from .customer_identity import (
    CustomerClass, IdentityFilter, classify, identity_for, identity_by_email,
    identity_page, membership_page, population_counts, membership_diagnostics,
)
from .customer_views import _customer_queryset


class IdentityServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        joined = timezone.now()-timedelta(days=1)
        def user(label, **kw):
            return User.objects.create(email=f"iw63-{label}@example.invalid", password="!",
                                       date_joined=joined, **kw)
        cls.admin = User.objects.create_superuser(email="iw63-admin@example.invalid", password="test")
        cls.client_user = user("client")
        cls.owner = user("owner")
        cls.dual = user("dual", is_active=False, account_status=User.AccountStatus.SUSPENDED)
        cls.member = user("member", is_active=False, account_status=User.AccountStatus.SUSPENDED)
        cls.bare = user("bare")
        cls.historical = user("historical")
        cls.bad = user("bad")
        cls.archived = user("archived")
        cls.invalid_role = user("invalid-role")
        cls.delegated_owner = user("delegated-owner")
        cls.owner_code = user("owner-code")
        cls.crm = user("crm")
        for u in (cls.client_user, cls.dual):
            ClientProfile.objects.create(user=u)
        cls.studio = PhotographerProfile.objects.create(user=cls.owner, slug="iw63-owner")
        cls.studio2 = PhotographerProfile.objects.create(user=cls.dual, slug="iw63-dual")
        active = StudioMembership.Status.ACTIVE
        def membership(u, studio, **kw):
            return StudioMembership.objects.create(user=u, studio=studio, **kw)
        cls.valid_role = StudioRole.objects.create(studio=cls.studio, code="assistant", name="Assistant")
        archived_role = StudioRole.objects.create(studio=cls.studio, code="archived", name="Archived", archived=True)
        owner_role = StudioRole.objects.create(studio=cls.studio, code="owner", name="Owner")
        membership(cls.member, cls.studio, status=active, access_role=cls.valid_role)
        membership(cls.member, cls.studio2, status=active, role=StudioMembership.Role.MANAGER)
        membership(cls.client_user, cls.studio, status=active)
        membership(cls.owner, cls.studio2, status=active)
        membership(cls.dual, cls.studio, status=active)
        membership(cls.owner, cls.studio, status=active, role=StudioMembership.Role.OWNER, access_role=owner_role)
        membership(cls.historical, cls.studio, status=StudioMembership.Status.SUSPENDED)
        membership(cls.client_user, cls.studio2, status=StudioMembership.Status.INACTIVE)
        membership(cls.bad, cls.studio2, status=active, access_role=cls.valid_role)
        membership(cls.archived, cls.studio, status=active, access_role=archived_role)
        membership(cls.invalid_role, cls.studio, status=active, role="unknown")
        membership(cls.delegated_owner, cls.studio, status=active, role=StudioMembership.Role.OWNER)
        membership(cls.owner_code, cls.studio, status=active, access_role=owner_role)
        membership(None, cls.studio, status=active, invitation_email="iw63-null@example.invalid")
        membership(None, cls.studio, status=StudioMembership.Status.INVITED, invitation_email=cls.bare.email)
        for studio in (cls.studio, cls.studio2):
            Client.objects.create(photographer=studio, user=cls.crm, first_name="Synthetic", email=cls.crm.email)
        cls.staff = {}
        for code in ("customer-support", "executive", "finance"):
            dept, _ = Department.objects.get_or_create(code=code, defaults={"name": code})
            role = InternalRole.objects.create(name=f"IW63 {code}", code=f"iw63-{code}", department=dept)
            u = user(code, email_verified=True, account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=u, employee_id=f"IW63-{code}", department=dept,
                                           role=role, status=EmployeeProfile.Status.ACTIVE)
            cls.staff[code] = u
        # Employee status does not erase independent customer identity.
        ClientProfile.objects.create(user=cls.staff["customer-support"])

    def test_complete_truth_table(self):
        expected = {(False,False,False):"noncustomer",(False,False,True):"membership_only",
                    (False,True,False):"photographer_only",(False,True,True):"photographer_only",
                    (True,False,False):"client_only",(True,False,True):"client_only",
                    (True,True,False):"dual_profile",(True,True,True):"dual_profile"}
        for c,p,m in product((False,True), repeat=3):
            self.assertEqual(classify(client=c, owner=p, member=m).value, expected[c,p,m])

    def test_exact_uuid_and_email_lookup(self):
        row = identity_for(self.admin,self.member.pk)
        self.assertEqual(row.classification, CustomerClass.MEMBERSHIP_ONLY)
        self.assertFalse(row.is_active)
        self.assertIsNone(row.owned_workspace_id)
        self.assertFalse(row.in_legacy_population)
        self.assertEqual(identity_by_email(self.admin," "+self.member.email.upper()+" "),row)
        self.assertIsNone(identity_by_email(self.admin,self.member.email.split("@")[0]))
        self.assertIsNone(identity_for(self.admin,uuid4()))
        for u in (self.bare,self.historical,self.bad,self.archived,self.invalid_role,
                  self.delegated_owner,self.owner_code,self.crm):
            self.assertIsNone(identity_for(self.admin,u.pk))
            self.assertIsNone(identity_by_email(self.admin,u.email))

    def test_owner_and_member_are_independent(self):
        row = identity_for(self.admin,self.owner.pk)
        self.assertEqual(row.owned_workspace_id,self.studio.pk)
        self.assertTrue(row.has_qualifying_membership)
        self.assertEqual(row.classification,CustomerClass.PHOTOGRAPHER_ONLY)
        self.assertEqual(identity_for(self.admin,self.dual.pk).classification,CustomerClass.DUAL_PROFILE)
        self.assertEqual(identity_for(self.admin,self.staff["customer-support"].pk).classification,CustomerClass.CLIENT_ONLY)

    def test_membership_pages_are_bounded_and_minimal(self):
        first = membership_page(self.admin,self.member.pk,size=1)
        self.assertEqual(len(first.rows),1)
        second = membership_page(self.admin,self.member.pk,size=1,after_id=first.next_after_id)
        self.assertIsNone(second.next_after_id)
        self.assertEqual({first.rows[0].workspace_id,second.rows[0].workspace_id},{self.studio.pk,self.studio2.pk})
        self.assertTrue(first.rows[0].qualifies and second.rows[0].qualifies)
        rows = membership_page(self.admin,self.client_user.pk).rows
        self.assertEqual(sum(r.qualifies for r in rows),1)
        self.assertIsNone(membership_page(self.admin,self.historical.pk))
        self.assertFalse(hasattr(first.rows[0],"invitation_email"))

    def test_all_filters_and_tied_keyset(self):
        expected = {
            IdentityFilter.ALL:{self.client_user.pk,self.owner.pk,self.dual.pk,self.member.pk,self.staff["customer-support"].pk},
            IdentityFilter.CLIENT:{self.client_user.pk,self.dual.pk,self.staff["customer-support"].pk},
            IdentityFilter.PHOTOGRAPHER:{self.owner.pk,self.dual.pk},
            IdentityFilter.CLIENT_ONLY:{self.client_user.pk,self.staff["customer-support"].pk},
            IdentityFilter.PHOTOGRAPHER_ONLY:{self.owner.pk},
            IdentityFilter.DUAL_PROFILE:{self.dual.pk},
            IdentityFilter.MEMBERSHIP_ONLY:{self.member.pk},
            IdentityFilter.MEMBER:{self.member.pk,self.owner.pk,self.dual.pk,self.client_user.pk},
        }
        for kind, ids in expected.items():
            seen, cursor = [], None
            for _ in range(len(ids)+1):
                page = identity_page(self.admin,kind=kind,size=1,after=cursor)
                seen.extend(row.user_id for row in page.rows)
                cursor = page.next_cursor
                if cursor is None:
                    break
            else:
                self.fail("Cursor did not terminate")
            self.assertEqual(seen,sorted(ids,reverse=True),kind)

    def test_reconciliation_and_exceptions(self):
        c = population_counts(self.admin)
        self.assertEqual(c["legacy"],_customer_queryset().count())
        self.assertEqual(c["legacy"],4)
        self.assertEqual(c["operational"],5)
        self.assertEqual(c["client_only"],2)
        self.assertEqual(c["photographer_only"],1)
        self.assertEqual(c["dual_profile"],1)
        self.assertEqual(c["membership_only"],1)
        self.assertEqual(c["client_profiles"],3)
        self.assertEqual(c["photographer_profiles"],2)
        self.assertEqual(c["member_accounts"],4)
        self.assertEqual(c["operational"],c["legacy"]+c["membership_only"])
        d = membership_diagnostics(self.admin)
        self.assertEqual(d["qualifying_rows"],5)
        self.assertEqual(d["owner_markers"],1)
        self.assertEqual(d["invalid_active_rows"],6)
        self.assertEqual(d["active_rows"],12)
        self.assertEqual(d["unknown_status_rows"],0)

    def test_permission_boundaries_and_revocation(self):
        for actor in (AnonymousUser(),self.bare,self.staff["finance"]):
            for call in (lambda:identity_for(actor,self.member.pk),
                         lambda:identity_by_email(actor,self.member.email),
                         lambda:identity_page(actor),lambda:population_counts(actor),
                         lambda:membership_diagnostics(actor),lambda:membership_page(actor,self.member.pk)):
                with self.assertRaises(PermissionDenied):
                    call()
        for actor in (self.staff["customer-support"],self.staff["executive"]):
            self.assertIsNotNone(identity_for(actor,self.member.pk))
        actor = self.staff["customer-support"]
        _ = actor.employee_profile
        EmployeeProfile.objects.filter(user=actor).update(status=EmployeeProfile.Status.SUSPENDED)
        with self.assertRaises(PermissionDenied):
            identity_page(actor)

    def test_current_membership_changes_without_stale_projection(self):
        StudioMembership.objects.filter(user=self.member).update(status=StudioMembership.Status.INACTIVE)
        self.assertIsNone(identity_for(self.admin,self.member.pk))
        self.assertEqual(population_counts(self.admin)["operational"],4)
        self.assertEqual(_customer_queryset().count(),4)

    def test_read_only_query_budgets_and_invalid_inputs(self):
        before = tuple(m.objects.count() for m in (User,ClientProfile,PhotographerProfile,
            StudioMembership,Subscription,AIUsageAccount,InternalAuditEvent))
        with self.assertNumQueries(5):
            page = identity_page(self.admin,size=2)
        with self.assertNumQueries(3):
            identity_page(self.admin,kind=IdentityFilter.PHOTOGRAPHER,size=2)
        with self.assertNumQueries(2):
            identity_by_email(self.admin,self.owner.email)
        with self.assertNumQueries(2):
            population_counts(self.admin)
        self.assertEqual(before,tuple(m.objects.count() for m in (User,ClientProfile,PhotographerProfile,
            StudioMembership,Subscription,AIUsageAccount,InternalAuditEvent)))
        for size in (0,101,True):
            with self.assertRaises(ValueError):
                identity_page(self.admin,size=size)
        with self.assertRaises(ValueError):
            identity_page(self.admin,kind=IdentityFilter.CLIENT,after=page.next_cursor)
        with self.assertRaises(ValueError):
            identity_for(self.admin,str(self.owner.pk))

    def test_membership_candidate_prefix_deduplicates_before_limit(self):
        # Each identity has two active relationships; ties span multiple pages.
        joined = self.member.date_joined
        users = [User.objects.create(email=f"iw63-extra-member-{i}@example.invalid",
                                     password="!", date_joined=joined)
                 for i in range(7)]
        StudioMembership.objects.bulk_create([
            StudioMembership(user=u, studio=studio, status=StudioMembership.Status.ACTIVE)
            for u in users for studio in (self.studio, self.studio2)])
        expected = {u.pk for u in users} | {self.member.pk}
        for kind in (IdentityFilter.MEMBERSHIP_ONLY, IdentityFilter.MEMBER, IdentityFilter.ALL):
            ids = set(expected)
            if kind == IdentityFilter.MEMBER:
                ids.update((self.client_user.pk, self.owner.pk, self.dual.pk))
            elif kind == IdentityFilter.ALL:
                ids.update((self.client_user.pk, self.owner.pk, self.dual.pk,
                            self.staff["customer-support"].pk))
            seen, cursor = [], None
            for _ in range(len(ids)+1):
                page = identity_page(self.admin, kind=kind, size=2, after=cursor)
                seen.extend(r.user_id for r in page.rows)
                cursor = page.next_cursor
                if cursor is None:
                    break
            else:
                self.fail("Membership pagination did not terminate")
            self.assertEqual(seen, sorted(ids, reverse=True), kind)
