from html.parser import HTMLParser

from django.test import TestCase
from django.urls import NoReverseMatch, resolve, reverse

from . import views


class _PrimaryNavParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_nav = False
        self.current_li = None
        self.current_link = None
        self.items = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav" and attrs.get("aria-label") == "Primary navigation":
            self.in_nav = True
            return
        if not self.in_nav:
            return
        if tag == "li":
            self.current_li = set((attrs.get("class") or "").split())
        elif tag == "a" and self.current_li is not None:
            self.current_link = {
                "href": attrs.get("href"),
                "aria_current": attrs.get("aria-current"),
                "aria_haspopup": attrs.get("aria-haspopup"),
            }

    def handle_endtag(self, tag):
        if not self.in_nav:
            return
        if tag == "a" and self.current_link is not None:
            item = dict(self.current_link)
            item["classes"] = set(self.current_li or set())
            self.items.append(item)
            self.current_link = None
        elif tag == "li":
            self.current_li = None
        elif tag == "nav":
            self.in_nav = False


class MarketingBehaviorTests(TestCase):
    top_level_routes = (
        "core:index",
        "core:products",
        "core:solutions",
        "core:business_hub",
        "core:pricing",
        "core:resources",
        "core:company",
    )

    company_routes = (
        "core:about",
        "core:our_story",
        "core:careers",
        "core:partners",
        "core:contact",
        "core:privacy_policy",
        "core:terms_of_service",
        "core:cookie_policy",
        "core:accessibility",
    )

    resource_routes = (
        "core:resources_blog",
        "core:resources_photography_guides",
        "core:resources_business_guides",
        "core:resources_ai_learning_center",
        "core:resources_templates",
        "core:resources_free_downloads",
        "core:resources_video_tutorials",
        "core:resources_webinars_events",
        "core:resources_success_stories",
        "core:resources_help_center",
        "core:resources_release_notes",
        "core:resources_learning_hub",
    )

    business_hub_routes = (
        "core:business_hub_dashboard",
        "core:business_hub_client_crm",
        "core:business_hub_booking_calendar",
        "core:business_hub_ai_business_assistant",
        "core:business_hub_contracts",
        "core:business_hub_invoices_payments",
        "core:business_hub_workflow_automation",
        "core:business_hub_analytics_reports",
        "core:business_hub_marketing_growth",
        "core:business_hub_team_operations",
    )

    def primary_nav(self, response):
        parser = _PrimaryNavParser()
        parser.feed(response.content.decode(response.charset or "utf-8"))
        return parser.items

    def nav_item(self, response, route_name):
        href = reverse(route_name)
        matches = [item for item in self.primary_nav(response) if item["href"] == href]
        self.assertEqual(len(matches), 1)
        return matches[0]

    # Independent expectations for the intentionally bundled routes. Legacy
    # marketing/account pages must retain their individual stylesheet links.
    bundled_shell_routes = {
        "core:index": "public_catalog_shell.bundle.css",
        "core:pricing": "public_pricing.bundle.css",
        "accounts:get-started": "public_get_started.bundle.css",
        **dict.fromkeys((
            "core:gallery_demo", "core:products", "core:for_photographers",
            "galleries:client_galleries", "ai_engine:photo_search",
            "ai_engine:editing_culling", "photographers:websites",
            "clients:for_clients", "marketplace:find_photographer",
            "marketplace:marketplace", "accounts:find-photos-placeholder",
            "accounts:password-reset", "accounts:password-reset-done",
            "accounts:password-reset-confirm", "accounts:password-reset-complete",
        ), "public_shell.bundle.css"),
    }

    def assert_bundled_style(self, response, source, *bundles):
        from scripts.build_public_css import BUNDLES
        from django.templatetags.static import static

        self.assertNotContains(response, static("css/" + source))
        for bundle in bundles:
            self.assertIn(source, BUNDLES[bundle])
            url = static("css/" + bundle)
            if bundle in ("public_home_mobile.bundle.css", "public_home_desktop.bundle.css"):
                # One preload, one loader URL and one no-script stylesheet;
                # the browser activates only the matching breakpoint.
                self.assertContains(response, url, count=3)
                self.assertContains(response, f'href="{url}"', count=2)
                key = "mobile" if "mobile" in bundle else "desktop"
                self.assertContains(response, f'data-{key}="{url}"', count=1)
            else:
                self.assertContains(response, f'href="{url}"', count=1)

    def assert_shell_style(self, response, route, source):
        bundle = self.bundled_shell_routes.get(route)
        if bundle:
            self.assert_bundled_style(response, source, bundle)
        else:
            from django.templatetags.static import static
            self.assertContains(response, f'href="{static("css/" + source)}"', count=1)

    def test_public_top_level_routes_render(self):
        expected_templates = {
            "core:index": "index.html",
            "core:products": "products.html",
            "core:solutions": "solutions.html",
            "core:business_hub": "business_hub.html",
            "core:pricing": "pricing.html",
            "core:resources": "resources.html",
            "core:company": "company.html",
        }
        for route_name in self.top_level_routes:
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, expected_templates[route_name])

    def test_primary_navigation_routes_are_unique_and_not_dropdowns(self):
        response = self.client.get(reverse("core:index"))
        for route_name in self.top_level_routes:
            with self.subTest(route_name=route_name):
                item = self.nav_item(response, route_name)
                self.assertEqual(item["href"], reverse(route_name))
                self.assertIsNone(item["aria_haspopup"])

    def test_home_and_pricing_active_state_is_semantic(self):
        home = self.client.get(reverse("core:index"))
        home_item = self.nav_item(home, "core:index")
        self.assertIn("active", home_item["classes"])
        self.assertIn("current", home_item["classes"])
        self.assertEqual(home_item["aria_current"], "page")

        pricing = self.client.get(reverse("core:pricing"))
        pricing_item = self.nav_item(pricing, "core:pricing")
        self.assertIn("active", pricing_item["classes"])
        self.assertIn("current", pricing_item["classes"])
        self.assertEqual(pricing_item["aria_current"], "page")
        self.assertNotIn("active", self.nav_item(pricing, "core:index")["classes"])

    def test_company_children_keep_company_navigation_active(self):
        for route_name in self.company_routes:
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                item = self.nav_item(response, "core:company")
                self.assertIn("active", item["classes"])
                self.assertIn("current", item["classes"])

    def test_resource_routes_render_and_keep_resources_active(self):
        for route_name in self.resource_routes:
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                item = self.nav_item(response, "core:resources")
                self.assertIn("active", item["classes"])
                self.assertIn("current", item["classes"])
                self.assertIsNone(item["aria_haspopup"])

    def test_business_hub_deep_links_render(self):
        for route_name in self.business_hub_routes:
            with self.subTest(route_name=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, reverse("core:business_hub"))

    def test_learning_hub_and_business_guides_resolve_to_expected_views(self):
        learning = reverse("core:resources_learning_hub")
        guides = reverse("core:resources_business_guides")
        self.assertEqual(self.client.get(learning).status_code, 200)
        self.assertIs(resolve(guides).func, views.resources_business_guides)
        self.assertEqual(self.client.get(guides).status_code, 200)

    def test_home_routes_to_get_started_and_photographer_marketing(self):
        response = self.client.get(reverse("core:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("accounts:get-started"))
        self.assertContains(response, reverse("core:for_photographers"))

    def test_obsolete_photographer_namespace_route_is_retired(self):
        with self.assertRaises(NoReverseMatch):
            reverse("photographers:for_photographers")
        self.assertEqual(self.client.get("/photographer/for-photographers/").status_code, 404)

    def test_premium_homepage_design_is_opt_in_and_preserves_cta_routes(self):
        home = self.client.get(reverse("core:index"))
        self.assertContains(home, "page-home lpp-public")
        self.assert_shell_style(home, "core:index", "public_premium_design.css")
        self.assertContains(home, 'content="width=device-width, initial-scale=1"')
        self.assertTemplateUsed(home, "components/premium_closing_experience.html")
        self.assertContains(home, "data-lpp-ending", count=1)
        self.assertNotContains(home, 'class="lumis-final-cta lpp-close"')
        self.assertNotContains(home, 'class="lpm-section lpm-close lpp-close lpp-close--mobile"')
        self.assertContains(home, "lpp-button--primary")
        self.assertContains(home, reverse("accounts:get-started"))
        self.assertContains(home, reverse("accounts:find-photos-placeholder"))
        self.assertContains(home, reverse("marketplace:find_photographer"))
        for route in ("core:pricing", "core:products"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assert_shell_style(response, route, "public_premium_design.css")
                self.assertContains(response, 'class="header lpp-nav lpp-public"')
                self.assertNotContains(response, 'class="theme-style--light lpp-public')


    def test_premium_navigation_uses_real_routes(self):
        home = self.client.get(reverse("core:index"))
        self.assertTemplateUsed(home, "partials/premium_home_navigation.html")
        self.assertNotContains(home, 'class="mr_menu"')
        self.assert_shell_style(home, "core:index", "public_premium_navigation.css")
        self.assertContains(home, "js/public_premium_navigation.js")
        for key in ("products", "solutions", "business", "resources", "company"):
            self.assertContains(home, f'id="lpp-nav-{key}"', count=1)
            self.assertContains(home, f'aria-controls="lpp-nav-{key}"', count=1)
        for route in (
            "galleries:client_galleries", "ai_engine:photo_search",
            "photographers:websites", "clients:for_clients",
            "marketplace:find_photographer", "core:solution_wedding_photography",
            "core:business_hub_booking_calendar", "core:business_hub_team_operations",
            "core:resources_learning_hub", "core:contact", "accounts:login",
            "accounts:get-started",
        ):
            with self.subTest(route=route):
                self.assertContains(home, f'href="{reverse(route)}"')
        routes = self.top_level_routes + self.company_routes + self.resource_routes + self.business_hub_routes + (
            "core:for_photographers", "core:solution_wedding_photography",
            "galleries:client_galleries", "ai_engine:photo_search", "ai_engine:editing_culling",
            "photographers:websites", "clients:for_clients", "marketplace:find_photographer",
            "marketplace:marketplace",
        )
        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "partials/premium_home_navigation.html")
                self.assert_shell_style(response, route, "public_premium_navigation.css")
                self.assertContains(response, "js/public_premium_navigation.js", count=1)
                self.assertNotContains(response, 'class="mr_menu"')
                self.assertContains(response, 'id="lpp-nav-content"', count=1)

    def test_signed_in_home_retains_account_navigation(self):
        from apps.accounts.models import PhotographerProfile, User

        user = User.objects.create_user(
            email="premium-navigation@example.com", password="TestPass123!",
            first_name="Alex", last_name="Example",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
            primary_role=User.PrimaryRole.PHOTOGRAPHER,
            last_active_workspace=User.Workspace.PHOTOGRAPHER,
        )
        PhotographerProfile.objects.create(user=user, business_name="North & Pine", onboarding_completed=True)
        self.client.force_login(user)
        for route in ("core:index", "core:pricing", "core:products", "core:for_photographers"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self._assert_public_icon_coverage(response)
                self.assertTemplateUsed(response, "partials/premium_home_navigation.html")
                self.assertTemplateNotUsed(response, "partials/navbar.html")
                self.assertContains(response, reverse("accounts:account-settings"))
                self.assertContains(response, reverse("notifications:index"))
                self.assertContains(response, 'data-notification-open')
                self.assertContains(response, 'data-workspace-switcher')
                self.assertContains(response, "js/notification_drawer.js", count=1)
                self.assertContains(response, "js/workspace_switcher.js", count=1)
                self.assert_bundled_style(response, "notification_drawer.css", "public_account.bundle.css")
                self.assert_bundled_style(response, "workspace_switcher.css", "public_account.bundle.css")
                self.assertContains(response, f'action="{reverse("accounts:logout")}"', count=1)
                self.assertNotContains(response, 'class="lpp-nav__signin"')
                self.assertTemplateUsed(response, "partials/premium_public_footer.html")
                if route == "core:for_photographers":
                    self.assertContains(response, "Open your workspace")
                    self.assertNotContains(response, f'data-photographer-action href="{reverse("accounts:get-started")}"')
                if route == "core:index":
                    self.assertContains(response, "Open your workspace")
                    self.assertNotContains(response, "Start with the essentials. Grow when")

    def test_premium_navigation_does_not_select_private_routes(self):
        from types import SimpleNamespace
        from .templatetags.premium_navigation import premium_navigation

        for route in ("accounts:account-settings",
                      "photographer_workspace:dashboard", "clients:dashboard",
                      "galleries:stable_gallery_access", "photographers:website-builder",
                      "core:robots_txt", "internal_ops:dashboard", ""):
            with self.subTest(route=route):
                request = SimpleNamespace(resolver_match=SimpleNamespace(view_name=route))
                self.assertFalse(premium_navigation(request)["enabled"])
        self.assertFalse(premium_navigation(None)["enabled"])

    def test_premium_navigation_parent_states(self):
        for route, parent in (
            ("core:for_photographers", "core:products"),
            ("core:solution_wedding_photography", "core:solutions"),
            ("core:business_hub_dashboard", "core:business_hub"),
            ("core:resources_learning_hub", "core:resources"),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertIn("active", self.nav_item(response, parent)["classes"])
                self.assertIsNone(self.nav_item(response, parent)["aria_current"])


    def test_cinematic_hero_is_homepage_only_with_four_stories(self):
        home = self.client.get(reverse("core:index"))
        self.assertTemplateUsed(home, "components/premium_cinematic_hero.html")
        self.assert_bundled_style(home, "public_cinematic_hero.css",
                                  "public_home_mobile.bundle.css", "public_home_desktop.bundle.css")
        self.assertContains(home, "js/public_cinematic_hero.js", count=1)
        self.assertNotContains(home, "homepage_hero_images_v2.js")
        self.assertNotContains(home, "wptb-swiper-slider-three")
        for key in ("platform", "clients", "photographers", "marketplace"):
            with self.subTest(key=key):
                self.assertContains(home, f'data-lpp-story="{key}"', count=1)
                self.assertContains(home, f'aria-controls="lpp-hero-{key}"', count=1)
        self.assertContains(home, 'fetchpriority="high" loading="eager"', count=1)
        self.assertContains(home, '<template data-lpp-picture>', count=3)
        self.assertContains(home, 'data-lpp-hero-fallback')
        self.assertContains(home, "Coming next")
        self.assertContains(home, "AI photo culling and editing")
        self.assertContains(home, reverse("accounts:get-started"))
        self.assertContains(home, reverse("accounts:find-photos-placeholder"))
        self.assertContains(home, reverse("marketplace:find_photographer"))
        self.assertContains(home, reverse("core:business_hub"))
        pricing = self.client.get(reverse("core:pricing"))
        self.assertTemplateNotUsed(pricing, "components/premium_cinematic_hero.html")
        self.assertNotContains(pricing, "public_cinematic_hero.")
        self.assertNotContains(pricing, "public_home_mobile.bundle.css")
        self.assertNotContains(pricing, "public_home_desktop.bundle.css")


    def test_public_account_entry_uses_shared_navbar_and_signup_styles(self):
        for route in ("accounts:get-started", "accounts:login",
                      "accounts:client-signup", "accounts:photographer-signup",
                      "accounts:password-reset", "accounts:password-reset-done",
                      "accounts:password-reset-complete"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "partials/premium_home_navigation.html")
                self.assertContains(response, 'data-lpp-public-shell', count=1)
                self.assertContains(response, 'id="lpp-nav-content"', count=1)
                self.assert_shell_style(response, route, "public_signup_action.css")
                self.assertNotContains(response, 'class="mr_menu"')
                self.assertNotContains(response, 'class="lumis-get-started__topbar"')

    def test_shared_signup_styles_are_loaded_once_on_public_pages(self):
        for route in self.top_level_routes + ("core:for_photographers",
                                               "marketplace:find_photographer"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assert_shell_style(response, route, "public_signup_action.css")
                self.assertContains(response, 'data-lpp-public-shell', count=1)
                self.assertContains(response, f'href="{reverse("accounts:get-started")}"')

    def test_public_shell_route_boundaries_for_account_and_client_workflows(self):
        from types import SimpleNamespace
        from .templatetags.premium_navigation import premium_navigation

        for route in ("accounts:professional-dashboard", "accounts:account-settings",
                      "accounts:client-dashboard", "clients:dashboard", "clients:contract-review",
                      "photographer_workspace:dashboard", "photographers:setup-dashboard",
                      "galleries:stable_gallery_access", "galleries:client_gallery_access",
                      "internal_ops:dashboard", "support_ticket_detail",
                      "public-photographer-website", "public-photographer-booking",
                      "public-booking-verify", "notifications:index"):
            with self.subTest(route=route):
                request = SimpleNamespace(resolver_match=SimpleNamespace(view_name=route))
                self.assertFalse(premium_navigation(request)["enabled"])


    def test_platform_showcase_is_shared_and_has_real_destinations(self):
        response = self.client.get(reverse("core:index"))
        self.assertTemplateUsed(response, "components/premium_platform_showcase.html")
        self.assertContains(response, 'data-lpp-showcase ', count=1)
        self.assert_bundled_style(response, "public_platform_showcase.css", "public_home_desktop.bundle.css")
        self.assertContains(response, "js/public_platform_showcase.js", count=1)
        self.assertContains(response, "Illustrative preview")
        for module, route in (
            ("overview", "core:business_hub_dashboard"),
            ("clients", "core:business_hub_client_crm"),
            ("bookings", "core:business_hub_booking_calendar"),
            ("galleries", "galleries:client_galleries"),
            ("financials", "core:business_hub_invoices_payments"),
            ("automation", "core:business_hub_workflow_automation"),
        ):
            with self.subTest(module=module):
                self.assertContains(response, f'data-lpp-module="{module}"', count=1)
                self.assertContains(response, f'data-lpp-module-panel="{module}"', count=1)
                self.assertContains(response, f'href="{reverse(route)}"')
        self.assertNotContains(response, 'aria-labelledby="lpm-intro-title"')
        self.assertNotContains(response, 'aria-labelledby="lpm-business-title"')
        pricing = self.client.get(reverse("core:pricing"))
        self.assertTemplateNotUsed(pricing, "components/premium_platform_showcase.html")


    def test_intelligence_has_one_shared_section_and_clear_release_labels(self):
        response = self.client.get(reverse("core:index"))
        self.assertTemplateUsed(response, "components/premium_intelligence.html")
        self.assert_bundled_style(response, "public_intelligence.css", "public_home_desktop.bundle.css")
        self.assertContains(response, "js/public_intelligence.js", count=1)
        for key in ("face", "semantic", "culling", "editing"):
            with self.subTest(key=key):
                self.assertContains(response, f'data-intel-tab="{key}"', count=1)
                self.assertContains(response, f'data-intel-panel="{key}"', count=1)
        self.assertContains(response, "Interactive previews, not live AI. Public release is pending.")
        self.assertContains(response, "Curated example results")
        self.assertContains(response, "Concept preview")
        self.assertContains(response, "data-intel-range")
        self.assertNotContains(response, 'data-lpm-ai-demo')
        self.assertNotContains(response, 'data-lp-ai=')
        self.assertNotContains(response, "homepage_mobile_ai_demo.js")
        self.assertNotContains(response, "From the first inquiry to the final photograph, keep the creative and business sides of photography connected in LumisPixel.")
        self.assertTemplateNotUsed(self.client.get(reverse("core:pricing")), "components/premium_intelligence.html")


    def test_workflow_journey_has_seven_connected_chapters(self):
        response = self.client.get(reverse("core:index"))
        self.assertTemplateUsed(response, "components/premium_workflow_story.html")
        self.assert_bundled_style(response, "public_workflow_story.css", "public_home_desktop.bundle.css")
        self.assertContains(response, "js/public_workflow_story.js", count=1)
        for key, route in (
            ("inquiry", "core:business_hub_client_crm"),
            ("booking", "core:business_hub_booking_calendar"),
            ("contracts", "core:business_hub_contracts"),
            ("capture", "galleries:client_galleries"),
            ("refine", "ai_engine:editing_culling"),
            ("delivery", "galleries:client_galleries"),
            ("payment", "core:business_hub_invoices_payments"),
        ):
            with self.subTest(key=key):
                self.assertContains(response, f'data-journey-step="{key}"', count=1)
                self.assertContains(response, f'data-journey-panel="{key}"', count=1)
                self.assertContains(response, f'href="{reverse(route)}"')
        self.assertContains(response, "AI culling and editing assistance — planned")
        self.assertContains(response, "deposits and payments can occur at several points")
        self.assertContains(response, "Illustrative record", count=7)
        self.assertNotContains(response, 'data-lp-flow')
        self.assertNotContains(response, 'aria-labelledby="lpm-workflow-title"')
        self.assertNotContains(response, 'lumis-photographer-workflow__carousel')
        self.assertNotContains(response, "homepage_workflow_preview.js")
        self.assertTemplateNotUsed(self.client.get(reverse("core:pricing")), "components/premium_workflow_story.html")


    def test_gallery_showroom_has_four_real_designs_and_sample_photos(self):
        from apps.galleries.models import Gallery
        response = self.client.get(reverse("core:index"))
        self.assertTemplateUsed(response, "components/premium_gallery_showroom.html")
        self.assert_bundled_style(response, "public_gallery_showroom.css", "public_home_desktop.bundle.css")
        self.assertNotContains(response, "js/public_gallery_showroom.js")
        self.assertNotContains(response, 'data-showroom-photo="')
        self.assertNotContains(response, 'data-showroom-viewer')
        for key, value in (("standard", "kimono_standard_filterable"),
                           ("story", "kimono_story"), ("masonry", "kimono_masonry"),
                           ("cinematic", "cinematic")):
            with self.subTest(key=key):
                self.assertIn(value, dict(Gallery._meta.get_field("design_template").choices))
                url = reverse("core:gallery_demo", args=[key])
                self.assertContains(response, f'href="{url}" data-showroom-design="{key}" data-design-template="{value}"', count=1)
                demo = self.client.get(url)
                self.assertTemplateUsed(demo, "gallery_demo.html")
                self.assertTemplateUsed(demo, "components/public_gallery_demo.html")
                self.assertTemplateUsed(demo, "partials/premium_public_footer.html")
                self.assertContains(demo, f'data-layout="{key}"', count=1)
                self.assertContains(demo, 'data-showroom-photo="', count=8)
                self.assertContains(demo, "Interactive sample gallery")
                self.assertContains(demo, "never modify a real gallery")
                self.assertContains(demo, "js/public_gallery_showroom.js", count=1)
                self.assertContains(demo, f'href="{reverse("core:index")}#gallery-showroom"')
        self.assertEqual(self.client.get(reverse("core:gallery_demo", args=["unknown"])).status_code, 404)
        self.assertTemplateNotUsed(self.client.get(reverse("core:pricing")), "components/premium_gallery_showroom.html")


    def test_premium_marketplace_replaces_legacy_previews(self):
        response = self.client.get(reverse("core:index"))
        self.assertTemplateUsed(response, "components/premium_marketplace_experience.html")
        self.assert_bundled_style(response, "public_marketplace_experience.css", "public_home_desktop.bundle.css")
        self.assertContains(response, "js/public_marketplace_experience.js", count=1)
        for key in ("all", "wedding", "portrait", "events"):
            self.assertContains(response, f'data-market-category="{key}"', count=1)
        for key in ("wedding", "portrait", "events"):
            self.assertContains(response, f'data-market-card="{key}"', count=2)
        self.assertContains(response, "not live photographer listings")
        self.assertContains(response, f'href="{reverse("marketplace:find_photographer")}"')
        self.assertContains(response, f'href="{reverse("core:for_photographers")}"')
        self.assertNotContains(response, 'class="lp-marketplace"')
        self.assertNotContains(response, 'aria-labelledby="lpm-market-title"')
        self.assertNotContains(response, "homepage_marketplace_preview.css")
        self.assertTemplateNotUsed(self.client.get(reverse("core:pricing")), "components/premium_marketplace_experience.html")


    def test_premium_footer_shared_across_public_routes(self):
        for route in ("core:index", "core:pricing", "core:products", "accounts:login"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "partials/premium_public_footer.html")
                self.assertTemplateNotUsed(response, "partials/footer.html")
                self.assertContains(response, "data-lpp-footer", count=1)
                self.assert_shell_style(response, route, "public_premium_footer.css")
                self.assertContains(response, 'aria-label="Footer navigation"', count=1)
                self.assertContains(response, 'aria-label="Legal and accessibility"', count=1)
                self.assertNotContains(response, 'class="newsletter-form lumis-footer-newsletter"')
                self.assertNotContains(response, 'href="https://www.instagram.com/"')
                for target in ("core:resources_learning_hub", "core:privacy_policy",
                               "core:terms_of_service", "core:cookie_policy", "core:accessibility"):
                    self.assertContains(response, f'href="{reverse(target)}"')

    def test_homepage_closing_is_unique_and_follows_pricing(self):
        response = self.client.get(reverse("core:index"))
        content = response.content.decode()
        self.assertContains(response, "data-lpp-ending", count=1)
        self.assert_bundled_style(response, "public_closing_experience.css", "public_home_desktop.bundle.css")
        for path in ("photographers", "clients", "marketplace"):
            self.assertContains(response, f'data-ending-path="{path}"', count=1)
        self.assertLess(content.index("data-lpp-pricing"), content.index("data-lpp-ending"))
        self.assertLess(content.index("data-lpp-ending"), content.index("data-lpp-footer"))
        self.assertNotContains(response, 'aria-labelledby="lumis-audiences-title"')
        self.assertNotContains(response, "homepage_final_cta.css")
        self.assertTemplateNotUsed(self.client.get(reverse("core:pricing")), "components/premium_closing_experience.html")


    def test_public_accessibility_hooks_and_semantics(self):
        for route in ("core:index", "core:pricing", "core:products"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assert_shell_style(response, route, "public_accessibility.css")
                self.assertContains(response, 'href="#main-content">Skip to main content', count=1)
                self.assertContains(response, 'id="main-content" tabindex="-1"', count=1)
                self.assertContains(response, 'aria-label="Back to top"', count=1)
        home = self.client.get(reverse("core:index"))
        demo = self.client.get(reverse("core:gallery_demo", args=["standard"]))
        self.assertContains(demo, 'data-showroom-viewer-status role="status"', count=1)
        self.assertContains(home, 'data-pricing-announcement role="status"', count=1)


    def _assert_public_icon_coverage(self, response):
        import re
        from pathlib import Path
        from django.contrib.staticfiles import finders

        css = Path(finders.find("css/public_icons.css")).read_text(encoding="utf-8")
        available = set(re.findall(r"\.bi-([a-z0-9-]+)::before", css))
        used = set(re.findall(r"\bbi-([a-z0-9-]+)\b", response.content.decode()))
        self.assertFalse(used - available, f"Public SVG icons missing: {sorted(used - available)}")
        self.assertLess(len(css.encode("utf-8")), 98_255)
        self.assertNotIn("@font-face", css)
        self.assertNotIn("@import", css)

    def test_public_fonts_are_local_and_licensed(self):
        import re
        from pathlib import Path
        from django.contrib.staticfiles import finders

        css = Path(finders.find("css/public_fonts.css")).read_text(encoding="utf-8")
        self.assertNotIn("https://", css)
        self.assertNotIn("@import", css)
        self.assertEqual(css.count("@font-face"), 14)
        filenames = re.findall(r"url\(\.\./fonts/public/([^)]*)\)", css)
        self.assertEqual(len(filenames), 14)
        for filename in filenames:
            path = Path(finders.find("fonts/public/" + filename))
            self.assertEqual(path.read_bytes()[:4], b"wOF2")
        for family in ("sora", "playfair-display", "dm-sans"):
            license_file = Path(finders.find(f"fonts/public/{family}-LICENSE.txt"))
            self.assertIn("SIL OPEN FONT LICENSE", license_file.read_text(encoding="utf-8").upper())

    def test_modern_public_routes_exclude_legacy_assets(self):
        from pathlib import Path
        from django.contrib.staticfiles import finders

        legacy_scripts = (
            "js/jquery-3.6.0.min.js", "js/bootstrap.min.js", "plugins/wow/wow.min.js",
            "plugins/swiper/swiper-bundle.min.js", "plugins/swiper/swiper-gl.min.js",
            "plugins/odometer/appear.js", "plugins/odometer/odometer.js",
            "plugins/isotope/isotope.pkgd.min.js", "plugins/isotope/imagesloaded.pkgd.min.js",
            "plugins/isotope/tilt.jquery.js", "plugins/isotope/isotope-init.js",
            "plugins/fancybox/jquery.fancybox.min.js", "plugins/flatpickr/flatpickr.min.js",
            "plugins/nice-select/jquery.nice-select.min.js", "plugins/cursor-effect/cursor-effect.js",
            "js/theme.js", "js/homepage_pricing.js",
        )
        for route, args in (("core:index", []), ("core:pricing", []),
                            ("core:gallery_demo", ["standard"]), ("core:products", []),
                            ("core:for_photographers", []), ("galleries:client_galleries", []),
                            ("ai_engine:photo_search", []), ("ai_engine:editing_culling", []),
                            ("photographers:websites", []), ("clients:for_clients", []),
                            ("marketplace:find_photographer", []), ("marketplace:marketplace", []),
                            ("accounts:find-photos-placeholder", [])):
            with self.subTest(route=route):
                response = self.client.get(reverse(route, args=args))
                self.assertContains(response, "js/public_lean_shell.js", count=1)
                self.assert_shell_style(response, route, "public_lean_shell.css")
                self.assert_bundled_style(response, "public_foundation.css", "public_core.bundle.css")
                self.assert_bundled_style(response, "public_fonts.css", "public_core.bundle.css")
                self.assert_bundled_style(response, "public_icons.css", "public_core.bundle.css")
                self.assertNotContains(response, "fonts.googleapis.com")
                self.assertNotContains(response, '<link rel="stylesheet" href="/static/fonts/bootstrap-icons-1.1/font/bootstrap-icons.css"')
                self._assert_public_icon_coverage(response)
                self.assertNotContains(response, "css/main.css")
                self.assertNotContains(response, "css/bootstrap.min.css")
                self.assertNotContains(response, "plugins/wow/animate.css")
                self.assertNotContains(response, 'id="preloader"')
                self.assertNotContains(response, 'id="marketing-pricing-data"')
                for asset in legacy_scripts:
                    self.assertNotContains(response, asset)
        # Legacy pages still have their original theme and plugin dependencies.
        legacy = self.client.get(reverse("core:solutions"))
        self.assertContains(legacy, "js/theme.js", count=1)
        self.assertContains(legacy, "plugins/swiper/swiper-bundle.min.js", count=1)
        self.assertNotContains(legacy, "js/public_lean_shell.js")
        self.assertContains(legacy, "css/main.css", count=1)
        self.assertNotContains(legacy, "css/public_foundation.css")
        self.assertNotContains(legacy, "css/public_core.bundle.css")
        for route in ("accounts:get-started", "accounts:password-reset",
                      "accounts:password-reset-done", "accounts:password-reset-complete",
                      "accounts:login", "accounts:client-signup",
                      "accounts:photographer-signup", "accounts:verification-pending"):
            with self.subTest(route=route):
                entry = self.client.get(reverse(route))
                self.assertContains(entry, "js/public_lean_shell.js", count=1)
                self.assertNotContains(entry, 'id="preloader"')
                self.assertNotContains(entry, 'id="bnz-pointer"')
                self.assertNotContains(entry, 'id="marketing-pricing-data"')
                for asset in legacy_scripts:
                    if route == "accounts:login" and asset == "plugins/swiper/swiper-bundle.min.js":
                        self.assertContains(entry, "js/public_login_carousel.js", count=1)
                        self.assertContains(entry, "data-swiper-src=")
                        continue
                    self.assertNotContains(entry, asset)
                if route == "accounts:get-started" or route.startswith("accounts:password-reset"):
                    self.assert_bundled_style(entry, "public_foundation.css", "public_core.bundle.css")
                    self.assert_bundled_style(entry, "public_fonts.css", "public_core.bundle.css")
                    self.assert_bundled_style(entry, "public_icons.css", "public_core.bundle.css")
                    self._assert_public_icon_coverage(entry)
                    self.assertNotContains(entry, "css/main.css")
                else:
                    self.assertContains(entry, "css/main.css", count=1)
                    self.assertNotContains(entry, "css/public_foundation.css")
                    self.assertNotContains(entry, "css/public_core.bundle.css")
                if route in ("accounts:login", "accounts:client-signup", "accounts:photographer-signup"):
                    self.assertContains(entry, "js/password_visibility.js", count=1)
                else:
                    self.assertNotContains(entry, "js/password_visibility.js")
        foundation = Path(finders.find("css/public_foundation.css"))
        self.assertLess(foundation.stat().st_size, 12_000)
        self.assertNotIn("@import", foundation.read_text(encoding="utf-8"))
        self.assertGreater(sum(Path(finders.find(asset)).stat().st_size for asset in legacy_scripts), 500_000)


    def test_products_overview_is_a_compact_public_directory(self):
        from types import SimpleNamespace
        from apps.core.context_processors import marketing_pricing

        response = self.client.get(reverse("core:products"))
        self.assertTemplateUsed(response, "products.html")
        self.assert_bundled_style(response, "public_products_overview.css", "public_products.bundle.css")
        self.assertContains(response, "data-product-card=", count=6)
        for key, target in (
            ("workspace", "core:for_photographers"), ("galleries", "galleries:client_galleries"),
            ("ai", "ai_engine:photo_search"), ("websites", "photographers:websites"),
            ("clients", "clients:for_clients"), ("marketplace", "marketplace:find_photographer"),
        ):
            with self.subTest(key=key):
                self.assertContains(response, f'data-product-card="{key}" href="{reverse(target)}"', count=1)
        self.assertContains(response, "In development")
        self.assertContains(response, 'class="lpp-products__status">Preview')
        self.assertNotContains(response, "lp-products-command")
        self.assertNotContains(response, "lp-products-flow")
        self.assertNotContains(response, "css/products.css")
        request = SimpleNamespace(resolver_match=SimpleNamespace(view_name="core:products"))
        with self.assertNumQueries(0):
            self.assertEqual(marketing_pricing(request), {
                "marketing_pricing_plans": [], "marketing_pricing_comparison": [],
            })


    def test_photographer_workspace_marketing_is_concise_and_linked(self):
        from types import SimpleNamespace
        from apps.core.context_processors import marketing_pricing

        response = self.client.get(reverse("core:for_photographers"))
        self.assertTemplateUsed(response, "for_photographers.html")
        self.assertTemplateUsed(response, "components/public_photographer_action.html")
        self.assertContains(response, "data-lpp-workspace-marketing", count=1)
        self.assertContains(response, "data-workspace-feature=", count=6)
        self.assertContains(response, "css/public_product_detail.css", count=1)
        self.assertTemplateUsed(response, "components/public_workspace_dashboard_preview.html")
        self.assertContains(response, "data-workspace-dashboard-preview", count=1)
        self.assertContains(response, "Illustrative sample data")
        self.assertNotContains(response, "lpp-marketing-hero-art")
        self.assertNotContains(response, "workflow-business-dashboard.webp")
        self.assertContains(response, f'data-photographer-action href="{reverse("accounts:get-started")}"', count=1)
        for target in ("core:business_hub_client_crm", "core:business_hub_booking_calendar",
                       "core:business_hub_contracts", "core:business_hub_invoices_payments",
                       "galleries:client_galleries", "core:business_hub_team_operations",
                       "core:business_hub_workflow_automation"):
            self.assertContains(response, f'href="{reverse(target)}"')
        self.assertNotContains(response, "lp-phe-lens")
        self.assertNotContains(response, "css/for_photographers.css")
        request = SimpleNamespace(resolver_match=SimpleNamespace(view_name="core:for_photographers"))
        with self.assertNumQueries(0):
            self.assertEqual(marketing_pricing(request), {
                "marketing_pricing_plans": [], "marketing_pricing_comparison": [],
            })


    def test_client_galleries_marketing_links_to_four_standalone_demos(self):
        from types import SimpleNamespace
        from apps.core.context_processors import marketing_pricing

        url = reverse("galleries:client_galleries")
        response = self.client.get(url)
        self.assertTemplateUsed(response, "client_galleries.html")
        self.assertTemplateUsed(response, "components/public_photographer_action.html")
        self.assertContains(response, "data-lpp-gallery-marketing", count=1)
        self.assertContains(response, "data-gallery-design=", count=4)
        self.assertContains(response, "data-gallery-feature=", count=6)
        self.assertContains(response, "css/public_product_detail.css", count=1)
        self.assertContains(response, "css/public_gallery_marketing.css", count=1)
        self.assertNotContains(response, "css/product_deep_diverse.css")
        self.assertNotContains(response, "data-showroom-photo=")
        self.assertNotContains(response, "js/public_gallery_showroom.js")
        self.assertContains(response, f'href="{reverse("accounts:find-photos-placeholder")}"')
        for key in ("standard", "story", "masonry", "cinematic"):
            with self.subTest(key=key):
                demo_url = reverse("core:gallery_demo", args=[key])
                self.assertContains(response, f'data-gallery-design="{key}" href="{demo_url}?from=client-galleries"', count=1)
                demo = self.client.get(demo_url, {"from": "client-galleries"})
                self.assertContains(demo, f'href="{url}#gallery-designs"', count=1)
                self.assertContains(demo, f'data-layout="{key}"', count=1)
                for other in ("standard", "story", "masonry", "cinematic"):
                    self.assertContains(demo, f'href="{reverse("core:gallery_demo", args=[other])}?from=client-galleries"', count=1)
                unknown = self.client.get(demo_url, {"from": "https://example.invalid/"})
                self.assertContains(unknown, f'href="{reverse("core:index")}#gallery-showroom"')
                self.assertNotContains(unknown, "https://example.invalid/")
        request = SimpleNamespace(resolver_match=SimpleNamespace(view_name="galleries:client_galleries"))
        with self.assertNumQueries(0):
            self.assertEqual(marketing_pricing(request), {
                "marketing_pricing_plans": [], "marketing_pricing_comparison": [],
            })


    def test_ai_marketing_concepts_are_explicit_and_static(self):
        from types import SimpleNamespace
        from apps.core.context_processors import marketing_pricing

        for route, keys in (
            ("ai_engine:photo_search", ("face", "semantic", "culling", "editing")),
            ("ai_engine:editing_culling", ("culling", "editing")),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertContains(response, "data-ai-capability=", count=len(keys))
                self.assertContains(response, "Public release is pending.")
                self.assertContains(response, "These examples do not run AI.")
                self.assertContains(response, "Privacy and creative control")
                self.assertContains(response, "css/public_ai_marketing.css", count=1)
                self.assertNotContains(response, "css/product_deep_diverse.css")
                self.assertNotContains(response, "98%")
                self.assertNotContains(response, "review score")
                self.assertNotContains(response, 'type="file"')
                self.assertNotContains(response, "js/public_intelligence.js")
                for key in keys:
                    self.assertContains(response, f'data-ai-capability="{key}"', count=1)
                self.assertContains(response, "data-ai-readiness>Planned", count=2)
                self.assertContains(response, "data-ai-readiness>In development", count=2 if len(keys) == 4 else 0)
                request = SimpleNamespace(resolver_match=SimpleNamespace(view_name=route))
                with self.assertNumQueries(0):
                    self.assertEqual(marketing_pricing(request), {
                        "marketing_pricing_plans": [], "marketing_pricing_comparison": [],
                    })
        overview = self.client.get(reverse("ai_engine:photo_search"))
        self.assertContains(overview, f'href="{reverse("ai_engine:editing_culling")}"')
        self.assertContains(overview, f'href="{reverse("accounts:find-photos-placeholder")}"')
        production = self.client.get(reverse("ai_engine:editing_culling"))
        self.assertContains(production, f'href="{reverse("ai_engine:photo_search")}"')


    def test_website_marketing_and_public_theme_demos(self):
        from apps.accounts.models import PhotographerWebsiteProfile
        from apps.photographers.themes import theme_options
        from apps.photographers.templatetags.theme_preview_media import THEME_PREVIEW_MEDIA
        from django.contrib.staticfiles import finders
        from PIL import Image

        url = reverse("photographers:websites")
        response = self.client.get(url)
        self.assertContains(response, "data-website-theme=", count=6)
        self.assertContains(response, "data-marketing-feature=", count=6)
        before = PhotographerWebsiteProfile.objects.count()
        for theme in theme_options():
            with self.subTest(theme=theme["slug"]):
                demo_url = reverse("photographers:public-theme-demo", args=[theme["slug"]])
                self.assertContains(response, f'data-website-theme="{theme["slug"]}" href="{demo_url}"', count=1)
                image = finders.find(THEME_PREVIEW_MEDIA[theme["slug"]]["hero"][0])
                self.assertIsNotNone(image)
                with Image.open(image) as asset:
                    asset.verify()
                demo = self.client.get(demo_url)
                self.assertEqual(demo.status_code, 200)
                self.assertTemplateUsed(demo, theme["preview_template"])
                self.assertContains(demo, "data-public-theme-demo")
                self.assertContains(demo, "Fictional studio and example content")
                self.assertContains(demo, f'href="{url}#website-themes"')
                self.assertNotContains(demo, 'name="website_theme"')
                self.assertNotContains(demo, "verified reviews")
                self.assertNotContains(demo, "mailto:hello@example.com")
                self.assertEqual(self.client.post(demo_url).status_code, 405)
        self.assertEqual(PhotographerWebsiteProfile.objects.count(), before)
        self.assertEqual(self.client.get(reverse("photographers:public-theme-demo", args=["unknown"])).status_code, 404)

    def test_client_marketing_and_photo_access_guide(self):
        response = self.client.get(reverse("clients:for_clients"))
        self.assertContains(response, "data-client-step=", count=3)
        self.assertContains(response, "data-marketing-feature=", count=3)
        self.assertContains(response, "AI discovery — in development")
        self.assertContains(response, f'href="{reverse("accounts:find-photos-placeholder")}"')
        guide = self.client.get(reverse("accounts:find-photos-placeholder"))
        self.assertTemplateUsed(guide, "accounts/photo_access_guide.html")
        self.assertContains(guide, "Public AI photo discovery is still in development.")
        self.assertContains(guide, f'href="{reverse("accounts:login")}"')
        self.assertNotContains(guide, 'type="file"')

    def test_photo_access_guide_is_read_only_and_does_not_expose_private_access(self):
        from apps.accounts.models import ClientProfile, User

        url = reverse("accounts:find-photos-placeholder")
        anonymous = self.client.get(url)
        self.assertEqual(anonymous.status_code, 200)
        self.assertContains(anonymous, "Sign in")
        self.assertNotContains(anonymous, "Open client dashboard")
        self.assertEqual(self.client.head(url).status_code, 200)
        self.assertEqual(self.client.post(url).status_code, 405)
        for route in ("clients:dashboard", "accounts:photographer-dashboard",
                      "accounts:marketplace-request-placeholder"):
            with self.subTest(route=route):
                private = self.client.get(reverse(route))
                self.assertEqual(private.status_code, 302)
                self.assertTrue(private.url.startswith(reverse("accounts:login")))

        user = User.objects.create_user(
            email="photo-guide@example.com", password="StrongPass123!",
            email_verified=True, account_status=User.AccountStatus.ACTIVE,
        )
        self.client.force_login(user)
        non_client = self.client.get(url)
        self.assertContains(non_client, "Manage your account")
        self.assertNotContains(non_client, "Open client dashboard")

        ClientProfile.objects.create(user=user, onboarding_completed=True)
        client = self.client.get(url)
        self.assertContains(client, "Open client dashboard")
        self.assertContains(client, f'href="{reverse("clients:dashboard")}"')
        self.assertNotContains(client, 'type="file"')

    def test_marketplace_marketing_is_an_honest_preview(self):
        for route in ("marketplace:find_photographer", "marketplace:marketplace"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertTemplateUsed(response, "marketplace/find_photographer.html")
                self.assertContains(response, "data-marketplace-style=", count=3)
                self.assertContains(response, "data-marketing-feature=", count=3)
                self.assertContains(response, "Marketplace preview.")
                self.assertContains(response, "not live photographer listings")
                self.assertNotContains(response, "dpm-search")
                self.assertNotContains(response, "css/product_deep_diverse.css")
                self.assertContains(response, f'href="{reverse("core:for_photographers")}"')


    def test_marketing_mobile_rails_and_compact_headings(self):
        routes = (
            ("core:products", "Products", 1),
            ("core:for_photographers", "Photographer Workspace.", 1),
            ("galleries:client_galleries", "Client Galleries", 2),
            ("ai_engine:photo_search", "AI Photo Tools", 1),
            ("ai_engine:editing_culling", "AI Editing &amp; Culling", 1),
            ("photographers:websites", "Photographer Websites", 2),
            ("clients:for_clients", "Client Experience", 2),
            ("marketplace:find_photographer", "Find a Photographer", 2),
            ("accounts:find-photos-placeholder", "Find My Photos", 1),
        )
        for route, title, rails in routes:
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assert_shell_style(response, route, "public_marketing_mobile.css")
                self.assertContains(response, f'class="lpp-marketing-mobile-copy">{title}</span>')
                self.assertContains(response, 'lpp-marketing-rail" tabindex="0" role="region" aria-labelledby=', count=rails)
                self.assertContains(response, 'class="lpp-marketing-rail-hint"', count=rails)

    def test_marketing_mobile_copy_preserves_desktop_and_essential_notices(self):
        cases = (
            ("core:products", "Manage clients, bookings, contracts and invoices."),
            ("core:for_photographers", "Send contracts and track signatures."),
            ("galleries:client_galleries", "Control downloads, originals and watermarks."),
            ("ai_engine:photo_search", "Private gallery permissions stay in place."),
            ("ai_engine:editing_culling", "Planned tools. No live AI yet."),
            ("photographers:websites", "Fictional sample websites, not real listings."),
            ("clients:for_clients", "Browse albums and save favorites when enabled."),
            ("marketplace:find_photographer", "Marketplace preview. Live search, contact and availability are planned."),
            ("accounts:find-photos-placeholder", "Use your invitation or QR code. Public AI discovery is in development."),
        )
        for route, copy in cases:
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertContains(response, f'class="lpp-marketing-mobile-copy">{copy}</span>')
                self.assertContains(response, 'class="lpp-marketing-desktop-copy"')
