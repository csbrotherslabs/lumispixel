"""One focused local browser smoke test for the Batch A navigation and filters."""
from unittest import skipUnless
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Plan, PlanPrice, Subscription
from .iw3_fixtures import assert_test_database

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@skipUnless(sync_playwright is not None, "Install Playwright and Chromium for IW9 browser acceptance")
class FinancialWorkspaceBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def setUp(self):
        # TransactionTestCase flushes can remove seed data; create our own.
        Plan.objects.update_or_create(code="free", defaults={"name": "Free", "is_active": True, "customer_selectable": True})
        pro, _ = Plan.objects.update_or_create(code="pro", defaults={"name": "Pro", "is_active": True, "customer_selectable": False})
        PlanPrice.objects.update_or_create(plan=pro, billing_interval="monthly", currency="USD", defaults={"amount_cents": 2000, "is_active": True, "checkout_enabled": False})
        User = get_user_model()
        admin = User.objects.create_superuser(email="iw9-browser-admin@example.invalid", password="Browser-test-123")
        owner = User.objects.create_user(email="iw9-browser-owner@example.invalid", password="Browser-test-123",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        profile = PhotographerProfile.objects.create(user=owner, business_name="IW9 Browser Studio", display_name="IW9 Browser Studio", slug="iw9-browser-studio")
        sub = Subscription.objects.get(photographer=profile)
        self.detail = reverse("internal_ops:subscription_detail", args=[sub.pk])
        self.overview = reverse("internal_ops:billing_operations")
        client = Client()
        client.force_login(admin)
        self.cookie = {"name": settings.SESSION_COOKIE_NAME,
            "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": self.live_server_url}

    def test_overview_filter_detail_and_mobile(self):
        # All ORM and session initialization completed before Playwright.
        origin = urlsplit(self.live_server_url)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport={"width": 1366, "height": 900})
                context.add_cookies([self.cookie])
                def local_only(route):
                    target = urlsplit(route.request.url)
                    if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*", local_only)
                page = context.new_page()
                response = page.goto(self.live_server_url + self.overview, wait_until="load")
                self.assertEqual(response.status, 200)
                expect(page.locator("#internalMainContent h1")).to_have_text("Financial Operations")

                def control_rects(selector):
                    return page.locator(selector).evaluate_all("""elements => elements.map(el => {
                        const r = el.getBoundingClientRect();
                        return {height: r.height, width: r.width, bottom: r.bottom};
                    })""")

                def assert_aligned(selector, count, *, same_width=False, same_baseline=True):
                    rects = control_rects(selector)
                    self.assertEqual(len(rects), count)
                    for key in ("height", "bottom", "width"):
                        if key == "bottom" and not same_baseline or key == "width" and not same_width:
                            continue
                        values = [r[key] for r in rects]
                        self.assertLessEqual(max(values) - min(values), 1.5, (selector, rects))

                def assert_overview_spacing():
                    gaps = page.locator(".iw9-billing-overview").evaluate("""root => {
                        const rows = [...root.children].filter(el =>
                            el.matches('.opx-hero,.iw9-nav,.opx-stats,.iw9-two,.ops-panel'));
                        const rects = rows.map(el => el.getBoundingClientRect());
                        return rects.slice(1).map((r, i) => r.top - rects[i].bottom);
                    }""")
                    self.assertEqual(len(gaps), 4)
                    for gap in gaps:
                        self.assertAlmostEqual(gap, 16, delta=1.5, msg=str(gaps))

                for width in (1366, 768, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert_overview_spacing()
                page.set_viewport_size({"width": 1366, "height": 900})
                assert_aligned(".iw9-page .opx-hero__aside > a", 2, same_width=True)
                expect(page.get_by_text("Platform billing readiness", exact=True)).to_be_visible()
                expect(page.get_by_text("Photographer financial activity", exact=True)).to_be_visible()
                nav = page.get_by_role("navigation", name="Financial operations sections")
                expect(nav.get_by_role("link", name="Overview")).to_have_attribute("aria-current", "page")
                expect(page.get_by_role("form", name="Subscription filters")).to_have_count(0)
                nav.get_by_role("link", name="Subscriptions").click()
                filters = page.get_by_role("form", name="Subscription filters")
                assert_aligned(".iw9-filter > label > :is(input, select)", 5)
                assert_aligned(".iw9-filter__actions > .ops-btn", 2)
                assert_aligned(".iw9-row-actions > .iw9-action", 2)
                filters.get_by_label("Status", exact=True).select_option("past_due")
                filters.get_by_role("button", name="Apply filters").click()
                expect(page.get_by_text("No subscriptions found.", exact=True)).to_be_visible()
                page.get_by_role("link", name="Clear filters").click()
                page.locator(f'a[href="{self.detail}"]').first.click()
                profile = page.get_by_role("navigation", name="Subscription profile sections")
                expect(page.get_by_role("heading", name="Plan allowances")).to_be_visible()
                profile.get_by_role("link", name="Activity").click()
                expect(page.get_by_role("heading", name="Subscription lifecycle")).to_be_visible()
                profile.get_by_role("link", name="Entitlements").click()
                expect(page.get_by_role("heading", name="Enabled entitlements")).to_be_visible()
                profile.get_by_role("link", name="Commercial terms").click()
                expect(page.get_by_role("heading", name="Subscription pricing arrangements")).to_be_visible()
                profile.get_by_role("link", name="Overview").click()
                opener = page.get_by_role("button", name="Request managed plan override")
                opener.click()
                drawer = page.get_by_role("dialog", name="Request managed plan override")
                expect(drawer).to_be_visible()
                expect(drawer.get_by_label("Target plan")).to_be_focused()
                expect(drawer.locator("#iw9-price-note")).to_have_text("Select a plan to preview pricing.")
                expect(drawer.get_by_role("button", name="Create approval request")).to_be_in_viewport()
                expect(drawer.get_by_role("heading", name="Request managed plan override")).to_be_in_viewport()
                drawer.locator('[data-plan-code="pro"]').click()
                expect(drawer.get_by_label("Target plan")).to_have_value("pro")
                expect(drawer.locator("#iw9-base-preview")).to_have_text("$20.00")
                drawer.get_by_label("Pricing arrangement", exact=True).select_option("percent")
                drawer.locator('input[name="discount_percent"]').fill("25")
                expect(drawer.locator("#iw9-agreed-preview")).to_have_text("$15.00")
                drawer.get_by_label("Pricing arrangement", exact=True).select_option("complimentary")
                expect(drawer.locator("#iw9-agreed-preview")).to_have_text("$0.00")
                expect(drawer.locator('input[name="discount_percent"]')).not_to_be_visible()
                drawer.locator(".iw9-drawer-body").evaluate("(el) => el.scrollTop = el.scrollHeight")
                expect(drawer.get_by_role("heading", name="Request managed plan override")).to_be_in_viewport()
                expect(drawer.get_by_role("button", name="Create approval request")).to_be_in_viewport()
                page.keyboard.press("Escape")
                expect(drawer).not_to_be_visible()
                expect(opener).to_be_focused()
                opener.click()
                drawer.get_by_role("button", name="Close plan override").click()
                expect(drawer).not_to_be_visible()
                nav.get_by_role("link", name="Subscriptions", exact=True).click()
                upgrade = page.get_by_role("link", name="Request upgrade", exact=True)
                expect(upgrade).to_be_visible()
                upgrade.click()
                expect(drawer).to_be_visible()
                drawer.get_by_role("button", name="Close plan override").click()
                expect(drawer).not_to_be_visible()
                nav.get_by_role("link", name="Plans", exact=True).click()
                expect(page.get_by_role("heading", name="Plan configuration")).to_be_visible()
                nav.get_by_role("link", name="Approvals", exact=True).click()
                expect(page.get_by_role("heading", name="Plan override approvals")).to_be_visible()
                expect(page.get_by_role("link", name="New plan upgrade request")).to_be_visible()
                assert_aligned(".iw9-approval-filter > label > select, .iw9-approval-filter > .ops-btn", 3)
                nav.get_by_role("link", name="Financial Intelligence").click()
                expect(page.get_by_role("heading", name="Platform billing readiness")).to_be_visible()
                expect(page.get_by_role("heading", name="Subscription pricing intelligence")).to_be_visible()
                page.set_viewport_size({"width": 390, "height": 844})
                nav.get_by_role("link", name="Subscriptions").click()
                toggle = page.get_by_role("button", name="Filters", exact=True)
                expect(toggle).to_be_visible()
                expect(filters).not_to_be_visible()
                toggle.click()
                expect(filters).to_be_visible()
                toggle.click()
                expect(filters).not_to_be_visible()
                page.locator(f'a[href="{self.detail}"]').first.click()
                expect(page.get_by_role("link", name="Back to subscriptions")).to_be_visible()
                page.get_by_role("button", name="Request managed plan override").click()
                expect(drawer).to_be_visible()
                drawer.get_by_role("button", name="Close plan override").click()
                page.get_by_role("link", name="Back to subscriptions").click()
                expect(page.get_by_role("heading", name="Workspace subscriptions", exact=True)).to_be_visible()
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                self.assertLessEqual(overflow, 2, page.evaluate("""() => {
                    const viewport = window.innerWidth;
                    return [...document.querySelectorAll('#internalMainContent *')]
                        .filter(el => {
                            const rect = el.getBoundingClientRect();
                            if (!rect.width || rect.right <= viewport + 2) return false;
                            // Ignore content intentionally inside a bounded horizontal scroller.
                            for (let parent = el.parentElement; parent; parent = parent.parentElement) {
                                if (['auto', 'scroll', 'hidden', 'clip'].includes(getComputedStyle(parent).overflowX)
                                    && parent.getBoundingClientRect().right <= viewport + 2) return false;
                            }
                            return true;
                        }).slice(0, 20).map(el => ({
                            element: el.tagName, id: el.id, className: String(el.className),
                            right: Math.round(el.getBoundingClientRect().right)
                        }));
                }""") if overflow > 2 else "")
                table_region = page.get_by_role("region", name="Workspace subscriptions table scroll area")
                expect(table_region).to_be_visible()
                self.assertTrue(table_region.evaluate("(el) => el.scrollWidth > el.clientWidth"))
                context.close()
            finally:
                browser.close()
