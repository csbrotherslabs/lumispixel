"""IW4.10 browser acceptance: local synthetic fixtures, no provider calls or mutations."""
from urllib.parse import urlsplit
from unittest import skipUnless

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse

from apps.accounts.models import ClientProfile
from apps.internal_ops.models import Department, SupportTicket, MetricAggregationRun, MetricSnapshot
from apps.internal_ops.intelligence_snapshots import sync_registry, _current_day
from apps.internal_ops.intelligence_dashboard import SECTIONS, ATTENTION
from django.utils import timezone
from datetime import timedelta

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


MAIN_ROUTES = (
    "dashboard", "customers", "employees", "tickets", "ai_operations",
    "storage_operations", "billing_operations", "automation_center",
    "email_exceptions", "email_operations", "approvals", "audit", "system",
)


@skipUnless(sync_playwright is not None, "Install Playwright and Chromium for IW4 browser acceptance")
class InternalWorkspaceBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        User = get_user_model()
        admin = User.objects.create_superuser(
            email="iw4-browser-admin@example.invalid", password="Browser-test-123",
        )
        customer = User.objects.create_user(
            email="longcustomer-" + "x" * 48 + "@example.invalid",
            password="Browser-test-123", first_name="Long" * 20, last_name="Customer",
            account_status=User.AccountStatus.ACTIVE, email_verified=True,
        )
        ClientProfile.objects.create(user=customer, display_name="Long customer")
        # TransactionTestCase flushes can remove migration-seeded departments.
        # Supply deterministic data instead of relying on suite execution order.
        for index in range(3):
            Department.objects.update_or_create(
                code=f"iw4-browser-{index}",
                defaults={
                    "name": f"IW4 Browser Department {index}",
                    "description": "Synthetic department for mobile scroll acceptance.",
                    "is_active": True,
                },
            )
        ticket = SupportTicket.objects.create(
            requester=customer, requester_type="client", category=SupportTicket.Category.ACCOUNT,
            subject="Long subject " + "x" * 90, description="Synthetic " + "x" * 250,
        )
        definitions = sync_registry()
        now = timezone.now()
        today = _current_day(now).start
        yesterday = today - timedelta(days=1)
        run = MetricAggregationRun.objects.create(requested_start=yesterday, requested_end=today, status="partial", finished_at=now)
        for key, start, value in (("customer.registered", today, 1234), ("customer.registrations", yesterday, 18), ("system.critical", today, 2)):
            MetricSnapshot.objects.create(definition=definitions[key], run=run, period_start=start, period_end=start+timedelta(days=1), calculated_at=now, status="measured", value=value)
        self.paths = [reverse("internal_ops:" + route) for route in MAIN_ROUTES] + [
            reverse("internal_ops:customer_detail", args=[customer.pk]),
            reverse("internal_ops:ticket_detail", args=[ticket.reference]),
            reverse("internal_ops:employee_create"),
            reverse("internal_ops:approval_create"),
        ]
        client = Client()
        client.force_login(admin)
        self.cookie = {
            "name": settings.SESSION_COOKIE_NAME,
            "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
            "url": self.live_server_url,
        }

    def context(self, browser, **kwargs):
        context = browser.new_context(**kwargs)
        context.add_cookies([self.cookie])
        origin = urlsplit(self.live_server_url)
        def local_only(route):
            target = urlsplit(route.request.url)
            if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                route.continue_()
            else:
                route.abort()
        context.route("**/*", local_only)
        return context

    def open_page(self, page, path, enhanced=True):
        response = page.goto(self.live_server_url + path, wait_until="load")
        self.assertIsNotNone(response)
        self.assertEqual(response.status, 200)
        expect(page.locator("#internalMainContent h1")).to_have_count(1)
        expect(page.locator("#internalMainContent h1")).to_be_visible()
        if enhanced:
            page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
        result = page.evaluate("""() => ({
            width: document.documentElement.clientWidth,
            scroll: document.documentElement.scrollWidth
        })""") if enhanced else None
        if result:
            self.assertLessEqual(result["scroll"], result["width"] + 2, f"{path}: {result}")

    def assert_command_center(self, page, width):
        headline = page.locator(".iw513-headline-grid > [data-metric]")
        expect(headline).to_have_count(6)
        expect(page.locator(".iw513-domain")).to_have_count(len(SECTIONS))
        expected = {spec[0] for _, specs in SECTIONS for spec in specs}
        actual = page.locator("[data-metric]").evaluate_all("(els) => els.map(el => el.dataset.metric)")
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))
        expect(page.locator(".iw513-attention > .iw513-attention-grid > article")).to_have_count(4)
        expect(page.locator(".iw513-exception")).to_have_count(len(ATTENTION))
        expect(page.locator(".iw513-domain[open]")).to_have_count(0)
        value = headline.first.locator(".iw5-value").first
        expect(value).to_have_css("font-size", "24px" if width > 760 else "21px")
        definition = headline.first.locator(".iw5-definition > summary")
        definition.focus()
        page.keyboard.press("Enter")
        expect(headline.first.locator(".iw513-observed")).to_be_visible()
        page.keyboard.press("Enter")
        expect(headline.first.locator(".iw5-definition")).not_to_have_attribute("open", "")
        domain = page.locator(".iw513-domain").first
        summary = domain.locator(":scope > summary")
        summary.focus()
        page.keyboard.press("Space")
        expect(domain).to_have_attribute("open", "")
        expect(domain.locator("[data-metric]").first).to_be_visible()
        more = page.locator(".iw513-more-attention")
        more.locator(":scope > summary").click()
        expect(more.locator("article").first).to_be_visible()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
        summary.focus()
        page.keyboard.press("Space")
        expect(domain).not_to_have_attribute("open", "")
        more.locator(":scope > summary").click()
        expect(more).not_to_have_attribute("open", "")

    def assert_sidebar_group_spacing(self, nav, *, collapsed=False):
        groups = nav.evaluate("""el => [...el.querySelectorAll(':scope > .li-nav__section')]
            .filter(label => label.previousElementSibling)
            .map(label => {
                const first = label.nextElementSibling;
                const previous = label.previousElementSibling;
                const style = getComputedStyle(label);
                return {
                    label: label.textContent.trim(),
                    hidden: style.display === 'none',
                    border: parseFloat(style.borderTopWidth),
                    padding: parseFloat(style.paddingTop),
                    margin: parseFloat(style.marginTop),
                    linkGap: first.getBoundingClientRect().top - previous.getBoundingClientRect().bottom,
                    railDivider: getComputedStyle(first, '::before').content,
                    railDividerHeight: parseFloat(getComputedStyle(first, '::before').height),
                    transitionProperty: getComputedStyle(first).transitionProperty,
                };
            })""")
        self.assertEqual([group["label"] for group in groups], ["Operations", "Intelligence", "Governance"])
        for group in groups:
            with self.subTest(group=group["label"], collapsed=collapsed):
                self.assertGreaterEqual(group["linkGap"], 16)
                if collapsed:
                    self.assertTrue(group["hidden"])
                    self.assertEqual(group["transitionProperty"], "none")
                    self.assertEqual(group["railDivider"], '""')
                    self.assertGreaterEqual(group["railDividerHeight"], 1)
                else:
                    self.assertFalse(group["hidden"])
                    self.assertGreaterEqual(group["border"], 1)
                    self.assertGreaterEqual(group["padding"] + group["margin"], 20)

    def test_internal_pages_responsive_and_keyboard_navigation(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = self.context(browser, viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                page = context.new_page()
                for width in (1440, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    for path in self.paths:
                        with self.subTest(width=width, path=path):
                            self.open_page(page, path)
                            # Shared theme is present on each internal module; the
                            # reference warm hero must not regress to legacy navy.
                            theme = page.locator('link[href$="internal_command_theme.css"]')
                            expect(theme).to_have_count(1)
                            self.assertTrue(theme.evaluate("el => !!el.sheet"))
                            for hero in page.locator("#internalMainContent .lp-internal-header--hero").all():
                                expect(hero).to_have_css("background-color", "rgb(36, 33, 29)")
                                expect(hero.locator("h1")).to_have_css("color", "rgb(255, 255, 255)")
                # Exercise tablet and smallest mobile widths with dense data and forms.
                for width in (1024, 768, 320):
                    page.set_viewport_size({"width": width, "height": 900})
                    for path in (self.paths[0], self.paths[1], self.paths[5], *self.paths[-3:]):
                        with self.subTest(width=width, path=path):
                            self.open_page(page, path)

                page.set_viewport_size({"width": 1440, "height": 900})
                self.open_page(page, self.paths[0])
                expect(page.get_by_role("heading", name="Executive Command Center")).to_be_visible()
                expect(page.locator('[data-metric="customer.registered"] .iw5-value')).to_have_text("1,234")
                page.get_by_role("navigation", name="Reporting period").get_by_role("link", name="7 days", exact=True).click()
                expect(page.get_by_role("navigation", name="Reporting period").get_by_role("link", name="7 days", exact=True)).to_have_attribute("aria-current", "page")
                chart = page.locator(".iw5-chart").first
                chart.get_by_text("View daily values", exact=True).click()
                expect(chart.get_by_role("table")).to_be_visible()
                self.assert_command_center(page, 1440)
                desktop = page.locator(".li-sidebar__desktop-toggle")
                desktop.click()
                expect(desktop).to_have_attribute("aria-expanded", "false")
                # Check the live toggle as well as the restored collapsed rail:
                # layout spacing must not wait for a public anchor transition.
                self.assert_sidebar_group_spacing(page.locator("[data-sidebar-nav]"), collapsed=True)
                page.reload(wait_until="load")
                page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                expect(desktop).to_have_attribute("aria-expanded", "false")
                self.assert_sidebar_group_spacing(page.locator("[data-sidebar-nav]"), collapsed=True)
                desktop.click()
                expect(desktop).to_have_attribute("aria-expanded", "true")

                topbar = page.locator(".li-topbar")
                expect(topbar).to_have_css("background-color", "rgb(250, 248, 245)")
                expect(page.locator("#internalSidebar")).to_have_css("background-color", "rgb(20, 19, 19)")
                self.assertLessEqual(topbar.bounding_box()["height"], 76)
                nav = page.locator("[data-sidebar-nav]")
                # Evaluate the final post-expansion layout, including loaded
                # font metrics. Keep the same two-pixel fit requirement.
                page.evaluate("""async () => {
                    await document.fonts.ready;
                    await new Promise(resolve => requestAnimationFrame(resolve));
                }""")
                geometry = nav.evaluate("""el => ({
                    scrollHeight: el.scrollHeight,
                    clientHeight: el.clientHeight,
                    itemCount: el.children.length,
                    sidebarHeight: el.closest('.li-sidebar').clientHeight,
                })""")
                self.assertLessEqual(geometry["scrollHeight"], geometry["clientHeight"] + 2, geometry)
                self.assert_sidebar_group_spacing(nav)
                logo = page.locator(".li-brand__logo")
                expect(logo).to_be_visible()
                expect(logo).to_have_css("object-fit", "cover")
                self.assertGreaterEqual(logo.bounding_box()["width"], 140)
                self.assertGreaterEqual(logo.bounding_box()["height"], 40)

                page.locator(".li-skip-link").focus()
                page.keyboard.press("Enter")
                self.assertEqual(page.evaluate("document.activeElement.id"), "internalMainContent")

                account = page.locator("[data-internal-account] > summary")
                account.click()
                expect(page.locator("[data-internal-account]")).to_have_attribute("open", "")
                switcher = page.locator("[data-internal-account] [data-workspace-switcher]")
                trigger = switcher.locator("summary")
                trigger.click()
                expect(switcher).to_have_attribute("data-workspace-loaded", "true")
                expect(switcher.locator('[data-workspace-kind="internal"]')).to_have_attribute("aria-current", "page")
                expect(switcher.locator(".lp-switcher__panel")).to_be_visible()
                self.assertIn("rgb(42, 37, 34)", switcher.locator(".lp-switcher__panel").evaluate("(el) => getComputedStyle(el).backgroundImage"))
                trigger.focus()
                page.keyboard.press("Escape")
                self.assertFalse(switcher.evaluate("(el) => el.open"))
                expect(page.locator("[data-internal-account]")).to_have_attribute("open", "")
                page.keyboard.press("Escape")
                self.assertFalse(page.locator("[data-internal-account]").evaluate("(el) => el.open"))
                expect(account).to_be_focused()

                page.set_viewport_size({"width": 390, "height": 844})
                self.open_page(page, self.paths[0])
                closed_drawer = page.locator("#internalSidebar")
                expect(closed_drawer).to_have_css("box-shadow", "none")
                expect(closed_drawer).to_have_css("visibility", "hidden")
                self.assert_command_center(page, 390)
                for name in ("Internal workspaces", "Department directory"):
                    region = page.get_by_role("region", name=name, exact=True)
                    dimensions = region.evaluate("""(el) => ({
                        cards: el.querySelectorAll(':scope > article').length,
                        scroll: el.scrollWidth,
                        width: el.clientWidth
                    })""")
                    self.assertGreaterEqual(dimensions["cards"], 2, name)
                    self.assertLessEqual(dimensions["scroll"], dimensions["width"] + 2, name)
                    region.focus()
                    expect(region).to_be_focused()
                expect(page.locator(".li-activity-list")).not_to_have_css("overflow-x", "auto")
                opener = page.locator(".li-topbar__menu")
                expect(opener).to_have_attribute("aria-label", "Open navigation")
                expect(page.locator(".li-topbar__context .li-kicker")).to_be_visible()
                self.assertLessEqual(page.locator(".li-topbar").bounding_box()["height"], 72)
                # The expanded account panel must remain inside a narrow viewport.
                mobile_account = page.locator("[data-internal-account] > summary")
                mobile_account.click()
                panel = page.locator("#internal-account-panel")
                expect(panel).to_be_visible()
                bounds = panel.bounding_box()
                self.assertGreaterEqual(bounds["x"], 0)
                self.assertLessEqual(bounds["x"] + bounds["width"], 392)
                page.keyboard.press("Escape")
                opener.click()
                drawer = page.locator("#internalSidebar")
                expect(drawer).to_have_attribute("aria-modal", "true")
                expect(drawer).to_have_css("visibility", "visible")
                expect(opener).to_have_attribute("aria-label", "Close navigation")
                self.assertGreaterEqual(drawer.get_by_role("link", name="Command Center", exact=True).bounding_box()["height"], 40)
                self.assertLessEqual(drawer.bounding_box()["height"], 844)
                nav = drawer.locator("[data-sidebar-nav]")
                self.assert_sidebar_group_spacing(nav)
                nav.get_by_role("link", name="System", exact=True).scroll_into_view_if_needed()
                expect(nav.get_by_role("link", name="System", exact=True)).to_be_in_viewport()
                expect(drawer.locator("[data-sidebar-close]")).to_be_focused()
                self.assertTrue(page.locator("#internalMainShell").evaluate("(el) => el.inert"))
                drawer.locator(".li-brand").focus()
                page.keyboard.press("Shift+Tab")
                expect(drawer.locator(".li-sidebar__footer a")).to_be_focused()
                page.keyboard.press("Tab")
                expect(drawer.locator(".li-brand")).to_be_focused()
                page.keyboard.press("Escape")
                expect(opener).to_be_focused()
                expect(opener).to_have_attribute("aria-expanded", "false")
                self.assertFalse(page.locator("#internalMainShell").evaluate("(el) => el.inert"))
                expect(drawer).to_have_css("box-shadow", "none")
                expect(drawer).to_have_css("visibility", "hidden")

                self.open_page(page, self.paths[1])
                table = page.get_by_role("region", name="Customer accounts table scroll area")
                table.focus()
                expect(table).to_be_focused()
                self.assertTrue(table.evaluate("(el) => el.scrollWidth > el.clientWidth"))
                context.close()

                fallback = self.context(browser, viewport={"width": 320, "height": 800}, java_script_enabled=False)
                page = fallback.new_page()
                self.open_page(page, self.paths[0], enhanced=False)
                link = page.locator("#internalSidebar").get_by_role("link", name="Customers", exact=True)
                expect(link).to_be_visible()
                bounds = link.bounding_box()
                self.assertIsNotNone(bounds)
                self.assertGreaterEqual(bounds["x"], 0)
                self.assertLessEqual(bounds["x"] + bounds["width"], 322)
                domain = page.locator(".iw513-domain").first
                domain.locator(":scope > summary").click()
                expect(domain).to_have_attribute("open", "")
                expect(domain.locator("[data-metric]").first).to_be_visible()
                fallback.close()
            finally:
                browser.close()
