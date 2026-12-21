"""Explicit HC6 browser gate (run with Playwright/Chromium installed)."""
from importlib import import_module
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.apps import apps
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.contrib.auth import get_user_model
from django.test import Client, override_settings
from django.urls import reverse

from apps.internal_ops.models import SupportTicketComment

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@skipUnless(sync_playwright is not None, "Install Playwright and Chromium to run HC6 browser gate")
class SupportBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        # TransactionTestCase.flush removes data-migration rows. This live
        # server fixture must work after other transactional/worker tests.
        seed = import_module("apps.internal_ops.migrations.0002_seed_departments")
        seed.seed_departments(apps, None)
        User = get_user_model()
        self.owner = User.objects.create_user(email="hc6-browser@example.com", password="Browser-test-123",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.admin = User.objects.create_superuser(email="hc6-browser-admin@example.com", password="Browser-test-123")
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        override = override_settings(MEDIA_ROOT=Path(self.temp.name)/"public",
            PRIVATE_MEDIA_ROOT=Path(self.temp.name)/"private", USER_UPLOAD_STORAGE_BACKEND="local", SUPPORT_REQUIRE_SIGNED_MUTATIONS=True)
        override.enable()
        self.addCleanup(override.disable)
        self.owner_cookie = self.cookie_for(self.owner)
        self.admin_cookie = self.cookie_for(self.admin)
        # Domain mutations persist for this live-server test. Do not dispatch mail.
        for target in ("apps.core.support_views.attempt_event", "apps.internal_ops.ticket_views.attempt_event"):
            mock = patch(target)
            mock.start()
            self.addCleanup(mock.stop)

    def cookie_for(self, user):
        client = Client()
        client.force_login(user)
        return {"name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": self.live_server_url}

    def test_responsive_intake_and_full_support_lifecycle(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True,
                                          reduced_motion="reduce")
            context.add_cookies([self.owner_cookie])
            page = context.new_page()
            home = self.live_server_url + reverse("support_help_center")
            for width in (1440, 768, 390, 320):
                with self.subTest(width=width):
                    page.set_viewport_size({"width": width, "height": 900})
                    self.assertEqual(page.goto(home, wait_until="load").status, 200)
                    expect(page.locator(".hc2-hero h1")).to_be_visible()
                    page.wait_for_function("document.querySelector('.lpp-nav')?.hasAttribute('data-lpp-enhanced')")
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"))
                    self.assertTrue(page.evaluate("""() => {
                        const nav = document.querySelector('.lpp-nav').getBoundingClientRect();
                        const hero = document.querySelector('.hc2-hero').getBoundingClientRect();
                        return hero.top >= nav.bottom - 1;
                    }"""))
                    category = page.locator('input[name="category"][value="technical"]')
                    category.focus()
                    page.keyboard.press("Space")
                    expect(category).to_be_checked()
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator('textarea[name="description"]').fill("Browser support issue")
            page.locator('input[name="attachment"]').set_input_files({
                "name": "report.txt", "mimeType": "text/plain", "buffer": b"browser fixture"})
            expect(page.locator("[data-hc2-filename]")).to_contain_text("report.txt")
            page.get_by_role("button", name="Submit Request").click()
            page.wait_for_url("**/resources/help-center/tickets/**/")
            expect(page.get_by_text("Browser support issue")).to_be_visible()
            detail = page.url
            reference = detail.rstrip("/").split("/")[-1]
            with page.expect_download() as download:
                page.get_by_role("link", name="report.txt", exact=False).click()
            self.assertEqual(download.value.suggested_filename, "report.txt")

            staff = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
            staff.add_cookies([self.admin_cookie])
            staff_page = staff.new_page()
            for width in (1440, 768, 390, 320):
                staff_page.set_viewport_size({"width": width, "height": 900})
                for route, heading in (("support_command", "Support Command Center"), ("support_queues", "Support Queues"), ("support_sla_policies", "SLA Policies"), ("support_intelligence", "Support Intelligence"), ("support_reply_library", "Reply Library"), ("tickets", "All Tickets")):
                    self.assertEqual(staff_page.goto(self.live_server_url + reverse("internal_ops:" + route),
                                                     wait_until="load").status, 200)
                    staff_page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                    missing = staff_page.evaluate("""() => [...document.querySelectorAll('link[rel="stylesheet"]')]
                        .filter(link => !link.disabled && !link.sheet).map(link => link.href)""")
                    self.assertEqual(missing, [], f"Missing stylesheets: {route}, width={width}")
                    expect(staff_page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
                    self.assertTrue(staff_page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"))
                    expect(staff_page.get_by_role("navigation",name="Support module navigation").locator('[aria-current="page"]')).to_have_count(1)
                    if route in ("support_command","support_queues","support_intelligence"):
                        heights=staff_page.locator(".iw8-metric").evaluate_all("(cards)=>cards.map(card=>card.getBoundingClientRect().height)")
                        self.assertGreater(len(heights),1)
                        self.assertLessEqual(max(heights)-min(heights),2)
                    if route in ("support_command","support_queues","support_intelligence") and width==1440:
                        grid=staff_page.locator(".iw8-metrics")
                        columns=grid.evaluate("(grid)=>getComputedStyle(grid).gridTemplateColumns.split(' ').length")
                        expected={"support_command":5,"support_queues":4,"support_intelligence":3}[route]
                        self.assertEqual(columns,expected)
                    if route in ("support_command","support_intelligence"):
                        select=staff_page.locator(".iw8-period select")
                        apply=staff_page.get_by_role("button",name="Apply",exact=True)
                        a,b=select.bounding_box(),apply.bounding_box()
                        self.assertAlmostEqual(a["height"],b["height"],delta=1)
                        if width==1440:
                            self.assertAlmostEqual(a["y"],b["y"],delta=1)
                        expect(select).to_have_css("background-color", "rgb(44, 48, 59)")
                        expect(apply).to_have_css("background-color", "rgb(215, 0, 6)")
                        expect(staff_page.locator(".iw8-period-chevron")).to_be_visible()
                    if route=="tickets":
                        expect(staff_page.get_by_role("link",name="View command center")).to_have_class("lp-button lp-button--outline lp-button--md lp-internal-control iw8-hero-action iw8-hero-action--secondary")
                    if route in ("support_reply_library","support_sla_policies"):
                        marks=staff_page.locator(".iw8-form-field label .iw8-required")
                        self.assertEqual(marks.count(),3 if route=="support_reply_library" else 7)
                    if route=="support_intelligence":
                        expect(staff_page.locator(".iw8-chart")).to_be_visible()
                        table=staff_page.get_by_role("table",name="Daily UTC demand and recorded resolutions")
                        disclosure=staff_page.locator(".iw8-trend-details summary")
                        disclosure.focus()
                        staff_page.keyboard.press("Enter")
                        expect(table).to_be_visible()
                        if width==1440:
                            staff_page.locator(".iw8-period select").select_option("90")
                            with staff_page.expect_navigation(wait_until="load") as navigation:
                                staff_page.get_by_role("button",name="Apply",exact=True).click()
                            self.assertEqual(navigation.value.status, 200)
                            staff_page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                            self.assertIn("days=90",staff_page.url)
                            self.assertGreaterEqual(staff_page.locator(".iw8-chart-day").count(),90)
                            self.assertTrue(staff_page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"))
                staff_page.locator(".iw8-advanced summary").focus()
                staff_page.keyboard.press("Enter")
                expect(staff_page.locator('select[name="category"]')).to_be_visible()
                staff_page.goto(self.live_server_url + reverse("internal_ops:ticket_detail", args=[reference]))
                expect(staff_page.get_by_role("heading", name="Related requests")).to_be_visible()
                expect(staff_page.get_by_role("navigation",name="Ticket sections")).to_be_visible()
                expect(staff_page.locator("#staff-reply-body")).to_have_attribute("aria-describedby","staff-reply-visibility")
                expect(staff_page.locator("#staff-note-body")).to_have_attribute("aria-describedby","staff-note-visibility")
                self.assertTrue(staff_page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"))
            staff_page.set_viewport_size({"width": 1440, "height": 900})
            staff_page.get_by_role("button",name="Find employees").click()
            expect(staff_page.locator("[data-assignee-status]")).to_contain_text("eligible employees found")
            staff_page.locator('textarea[id="staff-note-body"]').fill("Private investigation")
            with staff_page.expect_response(lambda response: response.request.method == "POST"
                    and response.url == self.live_server_url + reverse("internal_ops:ticket_detail", args=[reference])) as note_response:
                staff_page.get_by_role("button", name="Add internal note").click()
            self.assertEqual(note_response.value.status, 302)
            expect(staff_page.get_by_text("Private investigation")).to_be_visible()
            staff_page.locator("#iw8-public-draft").select_option(index=1)
            staff_page.locator('[data-target="staff-reply-body"] [data-insert-draft]').click()
            expect(staff_page.locator("#staff-reply-body")).to_have_value("Thank you for reaching out to LumisPixel Support. We are reviewing your request and will follow up here.")
            staff_page.locator('textarea[id="staff-reply-body"]').fill("Public support response")
            staff_page.get_by_role("button", name="Send customer reply").click()
            expect(staff_page.get_by_text("Public support response")).to_be_visible()
            page.goto(home + "?tab=requests")
            expect(page.locator("#hc4-status")).to_be_visible()
            page.locator("#hc4-status").select_option("waiting_customer")
            page.get_by_role("button", name="Search", exact=True).click()
            expect(page.get_by_text("New reply")).to_be_visible()
            page.goto(detail)
            expect(page.get_by_text("Public support response")).to_be_visible()
            expect(page.get_by_text("Private investigation")).to_have_count(0)
            page.locator("#hc4-reply").fill("Thank you. More information.")
            page.get_by_role("button", name="Send Reply").click()
            expect(page.get_by_text("Thank you. More information.")).to_be_visible()
            staff_page.reload()
            staff_page.locator('select[name="status"]').select_option("resolved")
            staff_page.locator('textarea[name="resolution_reason"]').fill("Browser fixture resolved")
            staff_page.get_by_role("button", name="Save ticket").click()
            page.reload()
            page.get_by_role("button", name="Reopen Request").click()
            expect(page.get_by_text("Request received", exact=True)).to_be_visible()
            staff.close()
            context.close()
            browser.close()

        # Playwright's sync API runs an event loop; use Django's synchronous
        # ORM only after that context exits. Retain durable evidence as well
        # as the immediate visible-note and customer-isolation assertions.
        self.assertEqual(SupportTicketComment.objects.filter(ticket__reference=reference,
            body="Private investigation", is_internal=True).count(), 1,
            "Staff note POST must persist exactly one private comment")
