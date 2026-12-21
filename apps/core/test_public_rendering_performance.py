"""MP7.13.5.5 — request-level query and authorization regression budgets."""
from types import SimpleNamespace

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import ClientProfile, PhotographerProfile, User
from apps.accounts.views import AUTH_NEXT_SESSION_KEY, SIGNUP_INTENT_SESSION_KEY
from apps.billing.models import PlanPrice
from apps.core.context_processors import marketing_pricing
from apps.dashboard.access import access_for, available_studio_accesses
from apps.dashboard.models import StudioMembership, StudioRole


class PublicRenderingPerformanceTests(TestCase):
    def test_authenticated_public_navigation_defers_profile_photo_and_uses_subset(self):
        user = User.objects.create_user(
            email="public-avatar@example.com", password="StrongPass123!",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
            required_password_reset=False,
        )
        profile, _ = ClientProfile.objects.update_or_create(
            user=user, defaults={"profile_photo": "client-profiles/public-avatar-test.jpg",
                                 "onboarding_completed": True},
        )
        self.client.force_login(user)
        response = self.client.get(reverse("core:products"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-public-icons")
        self.assertNotContains(response, 'rel="stylesheet" href="/static/fonts/bootstrap-icons-1.1/font/bootstrap-icons.css"')
        self.assertContains(response, f'data-lpp-nav-image="{profile.profile_photo.url}"')
        self.assertNotContains(response, f'src="{profile.profile_photo.url}"')
        self.assertContains(response, 'data-notification-open')
        self.assertContains(response, 'data-notification-drawer')
        self.assertContains(response, reverse("accounts:account-settings"))
        self.assertContains(response, reverse("accounts:logout"))
        # The shared account navigation reserves a 36px square avatar.
        # Check the dimensions on the deferred profile image itself.
        self.assertContains(response,
            f'data-lpp-nav-image="{profile.profile_photo.url}" width="36" height="36"',
            count=1)

    def test_authenticated_public_snapshot_reduces_queries_and_stays_fresh(self):
        from unittest.mock import patch
        from apps.notifications.models import Notification

        user = User.objects.create_user(
            email="public-snapshot@example.com", password="StrongPass123!",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
            required_password_reset=False,
        )
        ClientProfile.objects.update_or_create(user=user, defaults={"onboarding_completed": True})
        notification = Notification.objects.create(recipient=user, title="New photo", message="Ready")
        self.client.force_login(user)
        for route in ("core:products", "core:index", "core:pricing"):
            with self.subTest(route=route):
                with patch("apps.core.public_navigation_data.PUBLIC_NAV_SNAPSHOT_ROUTES", frozenset()):
                    with CaptureQueriesContext(connection) as legacy:
                        before = self.client.get(reverse(route))
                with CaptureQueriesContext(connection) as optimized:
                    after = self.client.get(reverse(route))
                self.assertEqual(before.status_code, 200)
                self.assertEqual(after.status_code, 200)
                self.assertContains(after, "Notifications, 1 unread")
                self.assertContains(after, "Client Dashboard")
                self.assertNotContains(after, "My Professional Space")
                self.assertLessEqual(len(optimized), len(legacy) - 3,
                                     [q["sql"] for q in optimized])
        notification.mark_read()
        self.assertNotContains(self.client.get(reverse("core:products")), "Notifications, 1 unread")

    def test_audited_public_font_preloads_match_initial_typography(self):
        for route in ("core:index", "core:pricing", "accounts:get-started", "core:products"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "sora-latin-wght-normal.woff2")
                self.assertContains(response, "playfair-display-latin-wght-normal.woff2")
                if route == "core:products":
                    self.assertNotContains(response, "playfair-display-latin-wght-italic.woff2")
                else:
                    self.assertContains(response, "playfair-display-latin-wght-italic.woff2")
                self.assertNotContains(response, "dm-sans-latin-standard-normal.woff2")
                html = response.content.decode()
                self.assertLess(html.index("playfair-display-latin-wght-normal.woff2"), html.index("sora-latin-wght-normal.woff2"))

    def test_catalog_css_isolation_and_authenticated_cascade(self):
        home = self.client.get(reverse("core:index"))
        self.assertContains(home, "css/public_catalog_shell.bundle.css", count=1)
        self.assertNotContains(home, "css/public_shell.bundle.css")
        pricing = self.client.get(reverse("core:pricing"))
        self.assertContains(pricing, "css/public_pricing.bundle.css", count=1)
        self.assertNotContains(pricing, "css/public_pricing_experience.css")
        self.assertNotContains(pricing, "css/public_shell.bundle.css")
        self.assertContains(self.client.get(reverse("core:products")), "css/public_shell.bundle.css")
        user = User.objects.create_user(
            email="catalog-css@example.com", password="StrongPass123!",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
            required_password_reset=False,
        )
        self.client.force_login(user)
        for route in ("core:index", "core:pricing"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "css/public_account.bundle.css")
                self.assertContains(response, "css/public_shell.bundle.css")
                self.assertNotContains(response, "css/public_catalog_shell.bundle.css")
                self.assertNotContains(response, "css/public_pricing.bundle.css")
                html = response.content.decode()
                self.assertLess(html.index("css/public_account.bundle.css"), html.index("css/public_shell.bundle.css"))
                if route == "core:pricing":
                    self.assertLess(html.index("css/public_pricing_experience.css"), html.index("css/public_account.bundle.css"))

    def test_get_started_initial_native_navigation_and_lcp_contract(self):
        response = self.client.get(reverse("accounts:get-started"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-lpp-native-menu")
        self.assertContains(response, 'alt="Mountain landscape at sunset" loading="eager" decoding="async" fetchpriority="high"')
        self.assertContains(response, 'playfair-display-latin-wght-italic.woff2')
        self.assertContains(response, 'rel="preload" as="image" fetchpriority="high" ', count=1)
        self.assertNotContains(response, 'rel="preload" as="image" fetchpriority="high" media=')
        self.assertContains(response, "css/public_get_started.bundle.css", count=1)
        self.assertContains(response, "css/public_core.bundle.css", count=1)
        self.assertNotContains(response, "css/public_get_started.css")
        self.assertNotContains(response, "css/public_shell.bundle.css")
        homepage = self.client.get(reverse("core:index"))
        self.assertNotContains(homepage, "data-lpp-native-menu")
        self.assertNotContains(homepage, "css/public_get_started.bundle.css")

    def test_products_initial_native_navigation_contract(self):
        response = self.client.get(reverse("core:products"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-lpp-native-menu', count=1)
        self.assertContains(response, 'aria-controls="lpp-nav-content"', count=1)
        self.assertContains(response, 'id="lpp-nav-content"', count=1)
        self.assertNotContains(self.client.get(reverse("core:pricing")), "data-lpp-native-menu")

    def test_public_subset_covers_account_and_notification_icons(self):
        import re
        from pathlib import Path
        root = Path(settings.BASE_DIR)
        css = (root / "static/css/public_icons.css").read_text(encoding="utf-8")
        known = set(re.findall(r"\.((?:bi-)[\w-]+)::before\s*\{\s*--lpp-icon-shape:", css))
        for path in ("templates/partials/premium_home_navigation.html",
                     "templates/partials/workspace_switcher.html",
                     "templates/notifications/_drawer.html",
                     "templates/notifications/_preview.html"):
            with self.subTest(path=path):
                icons = set(re.findall(r"\bbi-[\w-]+", (root / path).read_text(encoding="utf-8")))
                self.assertFalse(icons - known, icons - known)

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

    def test_catalog_reads_and_formatting_are_distinguished_in_diagnostics(self):
        request = SimpleNamespace(
            resolver_match=SimpleNamespace(view_name="core:pricing"),
            _public_db_diagnostics={"db_queries": 0, "db_ms": 0.0, "phases": {}},
        )
        with self.assertNumQueries(4):
            result = marketing_pricing(request)
        self.assertTrue(result["marketing_pricing_plans"])
        self.assertEqual(set(request._public_db_diagnostics["phases"]),
                         {"pricing", "pricing_read", "pricing_format"})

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
