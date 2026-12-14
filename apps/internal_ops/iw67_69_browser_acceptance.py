"""Local browser coverage for new Customer and Photographer 360 routes."""
from urllib.parse import urlsplit
from importlib import import_module
from django.apps import apps
from apps.billing.models import Plan
from unittest import skipUnless
from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from apps.accounts.models import User, PhotographerProfile
from apps.dashboard.models import StudioMembership
try:
    from playwright.sync_api import sync_playwright,expect
except ImportError:
    sync_playwright=None

@skipUnless(sync_playwright is not None,"Install Playwright and Chromium")
class Operations360BrowserTests(StaticLiveServerTestCase):
    def test_directory_workspace_account_navigation(self):
        # Live-server tests flush migration-seeded rows between cases.
        if not Plan.objects.filter(code="free", is_active=True).exists():
            import_module("apps.billing.migrations.0002_seed_launch_plans").seed_plans(apps, None)
            import_module("apps.billing.migrations.0003_expand_higher_plan_entitlements").expand_entitlements(apps, None)
            import_module("apps.billing.migrations.0006_refresh_paid_plan_pricing").refresh_paid_plan_pricing(apps, None)
        admin=User.objects.create_superuser(email="iw679-browser@example.invalid",password="test")
        owner=User.objects.create_user(email="iw679-browser-owner@example.invalid",password="test",first_name="Long"*30)
        studio=PhotographerProfile.objects.create(user=owner,slug="iw679-browser",business_name="Browser studio")
        member=User.objects.create_user(email="iw679-browser-member@example.invalid",password="test")
        StudioMembership.objects.create(user=member,studio=studio,status="active")
        client=Client();client.force_login(admin)
        cookie={"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":self.live_server_url}
        origin=urlsplit(self.live_server_url)
        def local_only(route):
            target=urlsplit(route.request.url)
            if (target.scheme,target.netloc)==(origin.scheme,origin.netloc): route.continue_()
            else: route.abort()
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                for width in (1440,768,390,320):
                    context=browser.new_context(viewport={"width":width,"height":900})
                    context.add_cookies([cookie]);context.route("**/*",local_only)
                    page=context.new_page()
                    for name,args in (("photographer_list",[]),("photographer_detail",[studio.pk]),("customer_detail",[owner.pk]),("customer_detail",[member.pk])):
                        response=page.goto(self.live_server_url+reverse("internal_ops:"+name,args=args),wait_until="load")
                        self.assertEqual(response.status,200)
                        page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                        expect(page.locator("main h1")).to_have_count(1)
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"),(width,name))
                    expect(page.get_by_text("Delegated membership",exact=False)).to_be_visible()
                    context.close()
            finally:
                browser.close()
