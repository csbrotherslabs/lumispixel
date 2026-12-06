"""MP7.13.5.5 — request-level query and authorization regression budgets."""
from types import SimpleNamespace

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import PhotographerProfile, User
from apps.accounts.views import AUTH_NEXT_SESSION_KEY, SIGNUP_INTENT_SESSION_KEY
from apps.billing.models import PlanPrice
from apps.core.context_processors import marketing_pricing
from apps.dashboard.access import access_for, available_studio_accesses
from apps.dashboard.models import StudioMembership, StudioRole


class PublicRenderingPerformanceTests(TestCase):
    def test_nonpricing_premium_context_has_zero_catalog_queries(self):
        for route in (
            "core:products", "core:solutions", "core:business_hub",
            "core:business_hub_dashboard", "core:resources", "core:resources_learning_hub",
            "core:company", "core:solution_wedding_photography", "core:gallery_demo",
            "accounts:get-started", "accounts:login", "accounts:client-signup",
            "accounts:photographer-signup", "accounts:password-reset",
            "accounts:password-reset-done", "accounts:password-reset-confirm",
            "accounts:password-reset-complete", "accounts:verification-pending",
            "accounts:verify-email", "accounts:email-verification-required",
            "photographers:public-theme-demo",
        ):
            with self.subTest(route=route), self.assertNumQueries(0):
                request = SimpleNamespace(resolver_match=SimpleNamespace(view_name=route))
                self.assertEqual(marketing_pricing(request), {
                    "marketing_pricing_plans": [], "marketing_pricing_comparison": [],
                })

    def test_anonymous_directory_and_default_entry_do_not_query_database(self):
        for route in ("core:products", "core:for_photographers", "accounts:get-started"):
            with self.subTest(route=route):
                visitor = Client()
                with self.assertNumQueries(0):
                    response = visitor.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertNotIn(settings.SESSION_COOKIE_NAME, response.cookies)

    def test_live_pricing_is_bounded_and_changes_on_next_request(self):
        for route in ("core:index", "core:pricing"):
            with self.subTest(route=route):
                with CaptureQueriesContext(connection) as queries:
                    response = Client().get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(queries), 4, [q["sql"] for q in queries])
                self.assertContains(response, 'data-pricing-plan="pro"')
        price = PlanPrice.objects.get(
            plan__code="pro", billing_interval=PlanPrice.BillingInterval.MONTHLY,
            currency="USD",
        )
        price.amount_cents = 3300
        price.save(update_fields=["amount_cents", "updated_at"])
        for route in ("core:index", "core:pricing"):
            with self.subTest(route=route):
                self.assertContains(Client().get(reverse(route)), "$33 / month")

    def test_explicit_intent_and_safe_next_are_retained_and_cleared(self):
        visitor = Client()
        entry = reverse("accounts:get-started")
        params = {"intent": "find_photos", "next": "/galleries/"}
        self.assertEqual(visitor.get(entry, params).status_code, 200)
        session = visitor.session
        self.assertEqual(session[SIGNUP_INTENT_SESSION_KEY], "find_photos")
        self.assertEqual(session[AUTH_NEXT_SESSION_KEY], "/galleries/")
        with CaptureQueriesContext(connection) as queries:
            response = visitor.get(entry, params)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(any(q["sql"].lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))
                             for q in queries), [q["sql"] for q in queries])
        self.assertEqual(visitor.get(entry, {"next": "https://evil.example/"}).status_code, 200)
        self.assertEqual(visitor.session[SIGNUP_INTENT_SESSION_KEY], "general")
        self.assertNotIn(AUTH_NEXT_SESSION_KEY, visitor.session)

    def test_legacy_pricing_context_keeps_catalog(self):
        request = SimpleNamespace(resolver_match=SimpleNamespace(view_name="legacy:page"))
        with self.assertNumQueries(3):
            catalog = marketing_pricing(request)
        self.assertTrue(catalog["marketing_pricing_plans"])
        self.assertEqual(catalog["marketing_pricing_comparison"], [])


class StudioNavigationQueryBudgetTests(TestCase):
    def _user(self, suffix):
        return User.objects.create_user(
            email=f"render-{suffix}@example.com", password="StrongPass123!",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
            required_password_reset=False,
        )

    def _studio(self, suffix):
        return PhotographerProfile.objects.create(
            user=self._user("owner-" + suffix), slug="render-" + suffix,
            business_name="Render " + suffix, onboarding_completed=True,
        )

    def test_membership_enumeration_does_not_requery_each_studio(self):
        user = self._user("member")
        valid = [self._studio(str(i)) for i in range(3)]
        for studio in valid:
            StudioMembership.objects.create(
                user=user, studio=studio, status=StudioMembership.Status.ACTIVE,
                role=StudioMembership.Role.PHOTOGRAPHER,
            )
        suspended, archived, foreign, fake_owner = [
            self._studio(name) for name in ("suspended", "archived", "foreign", "fake-owner")
        ]
        StudioMembership.objects.create(user=user, studio=suspended,
            status=StudioMembership.Status.SUSPENDED, role=StudioMembership.Role.PHOTOGRAPHER)
        archived_role = StudioRole.objects.create(studio=archived, code="archived-role",
                                                   name="Archived", archived=True)
        foreign_role = StudioRole.objects.create(studio=valid[0], code="foreign-role", name="Foreign")
        StudioMembership.objects.create(user=user, studio=archived,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.PHOTOGRAPHER, access_role=archived_role)
        StudioMembership.objects.create(user=user, studio=foreign,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.PHOTOGRAPHER, access_role=foreign_role)
        StudioMembership.objects.create(user=user, studio=fake_owner,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.OWNER)
        fresh = User.objects.get(pk=user.pk)
        with self.assertNumQueries(2):
            accesses = available_studio_accesses(fresh)
        self.assertEqual([item.studio.pk for item in accesses], sorted(s.pk for s in valid))
        for studio in (suspended, archived, foreign, fake_owner):
            with self.subTest(studio=studio.pk), self.assertRaises(PermissionDenied):
                access_for(fresh, studio=studio)
        for studio in valid:
            self.assertEqual(access_for(fresh, studio=studio).role, StudioMembership.Role.PHOTOGRAPHER)
        # No process-wide permission cache: revocation is visible on the next lookup.
        StudioMembership.objects.filter(user=user, studio=valid[0]).update(status=StudioMembership.Status.SUSPENDED)
        self.assertNotIn(valid[0].pk, [item.studio.pk for item in available_studio_accesses(fresh)])

    def test_owned_studio_precedes_memberships_without_duplicate_access(self):
        user = self._user("owner")
        own = PhotographerProfile.objects.create(user=user, slug="render-own",
            business_name="Owned", onboarding_completed=True)
        other = self._studio("other")
        StudioMembership.objects.create(user=user, studio=own,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.OWNER)
        StudioMembership.objects.create(user=user, studio=other,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.MANAGER)
        fresh = User.objects.get(pk=user.pk)
        with self.assertNumQueries(2):
            accesses = available_studio_accesses(fresh)
        self.assertEqual([item.studio.pk for item in accesses], [own.pk, other.pk])
        self.assertIsNone(accesses[0].membership)
        self.assertEqual(accesses[0].role, StudioMembership.Role.OWNER)
        self.assertEqual(accesses[1].role, StudioMembership.Role.MANAGER)
