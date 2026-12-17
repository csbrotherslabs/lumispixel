"""Responsive IW13 workspace acceptance using synthetic records and isolated Chromium."""
import os
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from playwright.sync_api import expect, sync_playwright

from .iw3_fixtures import assert_test_database
from .iw13_services import open_case
from .models import Department, SupportTicket


class WorkspaceBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def test_responsive_workspace(self):
        Department.objects.get_or_create(code="executive",defaults={"name":"Executive"})
        admin = get_user_model().objects.create_superuser(email="iw13e-browser@example.invalid",password="test")
        client=Client()
        client.force_login(admin)
        incident = open_case(admin,"security","account")
        for name,kind in (("safety","copyright"),("privacy","erasure"),("compliance","retention")):
            open_case(admin,name,kind)
        user_model=get_user_model()
        customer=user_model.objects.create_user(email="iw13e-privacy-browser@example.invalid",password="test",
            email_verified=True,account_status=user_model.AccountStatus.ACTIVE)
        ticket=SupportTicket.objects.create(requester=customer,category="account",subject="Privacy browser fixture",description="Synthetic")
        customer_client=Client()
        customer_client.force_login(customer)
        root=reverse("internal_ops:iw13_overview")
        detail=reverse("internal_ops:iw13_detail",args=["security",incident.pk])
        routes=[root]+[reverse("internal_ops:iw13_register",args=[name]) for name in ("security","safety","privacy","compliance")]+[detail]
        origin=urlsplit(self.live_server_url)
        def local(route):
            target=urlsplit(route.request.url)
            route.continue_() if (target.scheme,target.netloc)==(origin.scheme,origin.netloc) else route.abort()
        with sync_playwright() as p:
            executable=os.getenv("IW13_LOCAL_CHROMIUM")
            browser=p.chromium.launch(headless=True,**({"executable_path":executable} if executable else {}))
            try:
                context=browser.new_context(reduced_motion="reduce")
                context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":self.live_server_url}])
                context.route("**/*",local)
                page=context.new_page()
                for width in (1440,1024,768,390,320):
                    page.set_viewport_size({"width":width,"height":900})
                    for path in routes:
                        with self.subTest(width=width,path=path):
                            self.assertEqual(page.goto(self.live_server_url+path).status,200)
                            if os.getenv("IW13_BROWSER_SCREENSHOT_DIR"):
                                route_slug = path.strip("/").replace("/", "-")
                                page.screenshot(path=os.path.join(os.environ["IW13_BROWSER_SCREENSHOT_DIR"],f"iw13-{route_slug}-{width}.png"),full_page=True)
                            expect(page.locator("#internalMainContent h1")).to_have_count(1)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                            expect(page.locator(".i13-tabs [aria-current]")).to_have_count(1)
                            errors=page.locator(".i13-filter").evaluate_all("""forms => forms.flatMap(form => {
                              const r=[...form.querySelectorAll('select,input:not([type=hidden]),button,a')].map(e=>e.getBoundingClientRect()).filter(r=>r.width&&r.height);
                              return r.flatMap(a=>r.filter(b=>Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>24 && Math.abs(a.bottom-b.bottom)>2).map(b=>[a.bottom,b.bottom]));
                            })""")
                            self.assertEqual(errors,[])
                    page.goto(self.live_server_url+detail)
                    summary=page.locator(".i13-action summary").first
                    summary.focus()
                    self.assertTrue(summary.evaluate("e=>e === document.activeElement"))
                    page.keyboard.press("Enter")
                    expect(page.locator(".i13-action").first).not_to_have_attribute("open","")
                    page.keyboard.press("Enter")
                    expect(page.get_by_label("Severity",exact=True)).to_be_visible()
                    expect(page.get_by_role("combobox",name="Severity",exact=True)).to_be_visible()
                    if os.getenv("IW13_BROWSER_SCREENSHOT_DIR"):
                        page.screenshot(path=os.path.join(os.environ["IW13_BROWSER_SCREENSHOT_DIR"],f"iw13-detail-{width}.png"),full_page=True)
                page.set_viewport_size({"width":1440,"height":900})
                page.goto(self.live_server_url+root)
                if os.getenv("IW13_BROWSER_SCREENSHOT_DIR"):
                    page.screenshot(path=os.path.join(os.environ["IW13_BROWSER_SCREENSHOT_DIR"],"iw13-overview.png"),full_page=True)
                page.goto(self.live_server_url+detail)
                page.get_by_label("Severity",exact=True).select_option("medium")
                page.locator(".i13-action form").first.get_by_role("button",name="Begin investigation").click()
                expect(page.get_by_text("Investigating",exact=True)).to_be_visible()
                customer_context=browser.new_context(viewport={"width":390,"height":844},reduced_motion="reduce")
                customer_context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,"value":customer_client.cookies[settings.SESSION_COOKIE_NAME].value,"url":self.live_server_url}])
                customer_context.route("**/*",local)
                customer_page=customer_context.new_page()
                self.assertEqual(customer_page.goto(self.live_server_url+reverse("support_ticket_detail",args=[ticket.reference])).status,200)
                customer_page.get_by_text("Submit a privacy request",exact=True).click()
                customer_page.get_by_label("Request type").select_option("access")
                self.assertTrue(customer_page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                customer_page.get_by_role("button",name="Submit for review").click()
                expect(customer_page.get_by_text("Privacy request received",exact=True)).to_be_visible()
                customer_context.close()
            finally:
                browser.close()
