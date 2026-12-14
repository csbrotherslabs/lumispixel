"""Focused IW7 browser acceptance; synthetic local data and local requests only."""
from urllib.parse import urlsplit
from unittest import skipUnless

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse

from .employee_lifecycle import request_employee_access
from .governance import decide_approval
from .iw3_fixtures import assert_test_database
from .models import Department, EmployeeProfile, InternalRole

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@skipUnless(sync_playwright is not None, "Install Playwright and Chromium for IW7 browser acceptance")
class EmployeeWorkspaceBrowserTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        # LiveServerTestCase overrides ALLOWED_HOSTS; validate the real settings first.
        assert_test_database()
        super().setUpClass()

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(email="iw7-browser-admin@example.invalid", password="Browser-test-123")
        requester = User.objects.create_superuser(email="iw7-browser-requester@example.invalid", password="Browser-test-123")
        executive, _ = Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        engineering, _ = Department.objects.get_or_create(code="engineering", defaults={"name": "Engineering"})
        long_dept = Department.objects.create(code="iw7-browser-long", name="Department " + "Research" * 11)
        self.role = InternalRole.objects.create(code="iw7-browser-engineer", name="Engineer " + "Platform" * 8, department=engineering)
        company = InternalRole.objects.create(code="iw7-browser-company", name="Company-wide associate")
        exec_role = InternalRole.objects.create(code="iw7-browser-executive", name="Executive reviewer", department=executive, is_executive=True)

        def staff(label, dept, role, manager=None, password="Browser-test-123"):
            user = User.objects.create_user(email=f"iw7-browser-{label.lower()}@example.invalid", password=password,
                first_name="Long" * 20 if label == "TARGET" else label, last_name="Employee",
                account_status="active", email_verified=True)
            return EmployeeProfile.objects.create(user=user, employee_id=f"IW7BROWSER-{label}", department=dept,
                role=role, status="active", title="Platform employee", manager=manager)

        self.target = staff("TARGET", engineering, self.role)
        self.report = staff("REPORT", engineering, self.role, manager=self.target)
        reviewer = staff("REVIEWER", executive, exec_role)
        staff("ONBOARDING", long_dept, company, password=None)
        approval = request_employee_access(requester, self.report.employee_id,
            expected_revision=self.report.access_revision, status="leave", department_id=engineering.pk,
            role_id=self.role.pk, reason="Browser acceptance fixture")
        decide_approval(approval=approval, reviewer_user=reviewer.user,
            reviewer_employee=reviewer, decision="approved", note="Synthetic review")
        def path(route, *args):
            return reverse("internal_ops:" + route, args=args)
        self.paths = {
            "command": path("employee_command"), "directory": path("employees"),
            "profile": path("employee_detail", self.target.employee_id), "create": path("employee_create"),
            "edit": path("employee_edit", self.target.employee_id),
            "departments": path("department_list"), "department_detail": path("department_detail", engineering.pk),
            "department_create": path("department_create"), "department_edit": path("department_edit", engineering.pk),
            "roles": path("role_list"), "role_detail": path("role_detail", company.pk),
            "role_create": path("role_create"), "role_edit": path("role_edit", self.role.pk),
            "organization": path("organization_chart") + "?employee=" + self.target.employee_id,
            "manager": path("employee_manager_edit", self.report.employee_id),
            "onboarding": path("employee_onboarding"), "activity": path("employee_activity", self.target.employee_id),
            "access": path("employee_access_request", self.target.employee_id),
            "approval": path("approval_detail", approval.reference),
        }

        # Django ORM/session creation must finish before Playwright starts its event loop.
        self.admin_cookie = self.session_cookie(self.admin)
        self.employee_cookie = self.session_cookie(self.target.user)

    def session_cookie(self, user):
        client = Client()
        client.force_login(user)
        return {"name": settings.SESSION_COOKIE_NAME,
                "value": client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url": self.live_server_url}

    def context(self, browser, cookie=None, **kwargs):
        context = browser.new_context(**kwargs)
        context.add_cookies([cookie if cookie is not None else self.admin_cookie])
        origin = urlsplit(self.live_server_url)
        def local_only(route):
            target = urlsplit(route.request.url)
            if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                route.continue_()
            else:
                route.abort()
        context.route("**/*", local_only)
        return context

    def open_page(self, page, name, enhanced=True):
        response = page.goto(self.live_server_url + self.paths[name], wait_until="load")
        self.assertIsNotNone(response)
        self.assertEqual(response.status, 200, name)
        expect(page.locator("#internalMainContent h1")).to_have_count(1)
        expect(page.locator("#internalMainContent h1")).to_be_visible()
        if enhanced:
            page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
        dimensions = page.evaluate("() => ({width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth})")
        self.assertLessEqual(dimensions["scroll"], dimensions["width"] + 2, f"{name}: {dimensions}")

    def test_employee_pages_responsive_and_table_columns_retained(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = self.context(browser, viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                page = context.new_page()
                for width in (1440, 390, 768, 320):
                    page.set_viewport_size({"width": width, "height": 900})
                    names = self.paths if width in (1440, 390) else ("directory", "profile", "organization", "access", "approval")
                    for name in names:
                        with self.subTest(width=width, page=name):
                            self.open_page(page, name)
                page.set_viewport_size({"width": 390, "height": 844})
                for name, columns in (("directory", 7), ("roles", 5), ("onboarding", 6)):
                    self.open_page(page, name)
                    region = page.locator(".iw7-table-scroll")
                    headers = region.locator("th")
                    expect(headers).to_have_count(columns)
                    self.assertTrue(headers.evaluate_all("(els) => els.every(el => getComputedStyle(el).display !== 'none')"))
                    self.assertTrue(region.evaluate("(el) => el.scrollWidth > el.clientWidth"))
                    region.focus()
                    expect(region).to_be_focused()
                    region.evaluate("(el) => el.scrollLeft = el.scrollWidth")
                    self.assertGreater(region.evaluate("(el) => el.scrollLeft"), 0)
                context.close()
            finally:
                browser.close()

    def test_employee_keyboard_controls_filters_and_accessibility(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = self.context(browser, viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                page = context.new_page()
                for width in (1440, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    self.open_page(page, "directory")
                    filters = page.locator(".iw7-filters")
                    search = filters.get_by_role("searchbox", name="Search")
                    apply = filters.get_by_role("button", name="Apply filters", exact=True)
                    clear = filters.get_by_role("link", name="Clear filters")
                    for control in (search, apply, clear):
                        self.assertGreaterEqual(control.bounding_box()["height"], 44)
                    self.assertAlmostEqual(apply.bounding_box()["y"], clear.bounding_box()["y"], delta=1)
                    advanced = page.locator(".iw7-advanced-filters")
                    expect(advanced).not_to_have_attribute("open", "")
                    advanced.locator("summary").focus()
                    page.keyboard.press("Enter")
                    expect(advanced).to_have_attribute("open", "")
                    advanced.locator("select[name=sort]").select_option("newest")
                    search.fill(self.target.employee_id)
                    apply.focus()
                    page.keyboard.press("Enter")
                    expect(page.locator(".iw7-table--directory tbody tr")).to_have_count(1)
                    expect(page.locator(".iw7-table--directory tbody")).to_contain_text(self.target.employee_id)
                    expect(page.locator(".iw7-advanced-filters")).to_have_attribute("open", "")
                    expect(page.locator("select[name=sort]")).to_have_value("newest")
                    clear.click()
                    expect(page.locator(".iw7-advanced-filters")).not_to_have_attribute("open", "")
                    expect(page.locator(".iw7-table--directory tbody")).to_contain_text(self.report.employee_id)
                self.open_page(page, "command")
                expect(page.get_by_role("navigation", name="Employee module navigation").get_by_role("link", name="Command center")).to_have_attribute("aria-current", "page")
                expect(page.locator(".iw7-primary-metrics .iw7-metric")).to_have_count(3)
                expect(page.locator(".iw7-secondary-metrics .iw7-metric")).to_have_count(6)
                # Adjacent command panels track the taller sibling in either direction.
                page.set_viewport_size({"width": 1440, "height": 900})
                panels = page.locator(".iw7-command-grid > .emp-card")
                expect(panels).to_have_count(2)
                geometry = """(els) => els.map(el => {
                    const rect = el.getBoundingClientRect();
                    return {top: rect.top, bottom: rect.bottom, left: rect.left, right: rect.right};
                })"""
                baseline = panels.evaluate_all(geometry)
                self.assertLess(baseline[0]["right"], baseline[1]["left"])
                self.assertAlmostEqual(baseline[0]["top"], baseline[1]["top"], delta=1)
                self.assertAlmostEqual(baseline[0]["bottom"], baseline[1]["bottom"], delta=1)
                for index in (0, 1):
                    with self.subTest(growing_panel=index):
                        panels.nth(index).evaluate("""el => {
                            const extra = document.createElement('div');
                            extra.dataset.iw7TestGrowth = 'true';
                            extra.style.height = '600px';
                            el.append(extra);
                        }""")
                        grown = panels.evaluate_all(geometry)
                        self.assertGreater(grown[index]["bottom"] - grown[index]["top"],
                                           baseline[index]["bottom"] - baseline[index]["top"])
                        self.assertAlmostEqual(grown[0]["bottom"], grown[1]["bottom"], delta=1)
                        panels.nth(index).locator("[data-iw7-test-growth]").evaluate("el => el.remove()")
                metric = page.locator(".iw7-metric").first
                metric.focus()
                expect(metric).to_be_focused()
                self.assertNotEqual(metric.evaluate("(el) => getComputedStyle(el).outlineStyle"), "none")
                page.keyboard.press("Enter")
                expect(page.get_by_role("heading", name="Employee directory")).to_be_visible()
                page.locator(".iw7-filters input[name=q]").fill("NO-MATCH-IW7-XYZ")
                page.get_by_role("button", name="Apply filters", exact=True).click()
                expect(page.get_by_text("No employees match the current filters.", exact=True)).to_be_visible()
                expect(page.get_by_role("link", name="Reset filters")).to_be_visible()
                self.open_page(page, "departments")
                expect(page.locator(".iw7-department-card").first.locator(".iw7-department-icon")).to_be_visible()
                self.open_page(page, "onboarding")
                expect(page.locator(".iw7-evidence-panel progress")).to_have_count(2)
                self.open_page(page, "organization")
                branch = page.locator(".iw7-branch-link").first
                branch.focus()
                page.keyboard.press("Enter")
                expect(page.locator(".iw7-org-focus")).to_contain_text("REPORT Employee")
                self.open_page(page, "role_detail")
                disclosure = page.locator(".iw7-disclosure").first
                disclosure.locator("summary").focus()
                page.keyboard.press("Space")
                expect(disclosure).to_have_attribute("open", "")
                page.keyboard.press("Space")
                expect(disclosure).not_to_have_attribute("open", "")
                self.open_page(page, "edit")
                for field in ("department", "role", "status"):
                    expect(page.locator("#id_" + field)).to_be_disabled()
                expect(page.get_by_label("First name", exact=False)).to_be_enabled()
                self.open_page(page, "create")
                expect(page.get_by_label("First name", exact=False)).to_have_attribute("required", "")
                self.open_page(page, "department_create")
                expect(page.get_by_label("Active", exact=True)).to_be_checked()
                self.open_page(page, "approval")
                expect(page.get_by_text("Requested status", exact=True)).to_be_visible()
                expect(page.get_by_role("checkbox", name="Confirm reviewed employee change")).not_to_be_checked()
                expect(page.get_by_role("button", name="Execute employee change")).to_be_visible()
                context.close()
                ordinary = self.context(browser, self.employee_cookie, viewport={"width": 390, "height": 844})
                page = ordinary.new_page()
                self.open_page(page, "onboarding")
                expect(page.get_by_role("checkbox", name="I have reviewed my employee access instructions.")).not_to_be_checked()
                expect(page.get_by_role("navigation", name="Employee module navigation").get_by_role("link", name="Roles & access")).to_have_count(0)
                ordinary.close()
                fallback = self.context(browser, viewport={"width": 390, "height": 844}, java_script_enabled=False)
                page = fallback.new_page()
                self.open_page(page, "directory", enhanced=False)
                expect(page.locator(".iw7-table--directory")).to_be_visible()
                expect(page.get_by_role("link", name="Clear filters")).to_be_visible()
                fallback.close()
            finally:
                browser.close()
