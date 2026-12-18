"""Explicit no-skips Chromium growth workspace gate; synthetic snapshots only."""
import os
from pathlib import Path
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django.db import transaction

from .intelligence_contracts import Period, Reading
from .intelligence_snapshots import _current_day, _publish, sync_registry
from .models import MetricAggregationRun
from .iw14_workspace import TABS
from .iw3_fixtures import assert_test_database


class GrowthBrowserTests(StaticLiveServerTestCase):
    def test_workspace_five_widths_and_themes(self):
        assert_test_database()
        from playwright.sync_api import sync_playwright, expect
        admin=get_user_model().objects.create_superuser(email="growth-browser@example.test")
        client=Client()
        client.force_login(admin)
        cookie={"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url":self.live_server_url}
        end=_current_day(timezone.now()).start
        definitions=sync_registry()
        for i in range(7,0,-1):
            start=end-timedelta(days=i)
            period=Period(start,start+timedelta(days=1))
            run=MetricAggregationRun.objects.create(requested_start=period.start,requested_end=period.end,
                status=MetricAggregationRun.Status.SUCCEEDED,finished_at=timezone.now())
            with transaction.atomic():
                _publish(run,definitions,[Reading("customer.registrations",i),Reading("growth.observed_events",i)],period,timezone.now())
        artifacts=os.environ.get("IW14_BROWSER_ARTIFACT_DIR")
        if artifacts:
            Path(artifacts).mkdir(parents=True,exist_ok=True)
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            context=browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
            context.add_cookies([cookie])
            page=context.new_page()
            for width in (1440,1024,768,390,320):
                page.set_viewport_size({"width":width,"height":900})
                for tab in TABS:
                    with self.subTest(width=width,tab=tab):
                        url=self.live_server_url+reverse("internal_ops:growth")+"?tab="+tab+"&days=7"
                        self.assertEqual(page.goto(url,wait_until="load").status,200)
                        page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                        expect(page.get_by_role("heading",name="Growth Intelligence",exact=True)).to_be_visible()
                        expect(page.get_by_role("navigation",name="Growth workspace").locator('[aria-current="page"]')).to_have_count(1)
                        self.assertEqual(page.evaluate("[...document.querySelectorAll('link[rel=stylesheet]')].filter(l=>!l.disabled&&!l.sheet).map(l=>l.href)"),[])
                        for theme in ("light","dark"):
                            page.evaluate("(t)=>document.body.setAttribute('data-workspace-theme',t)",theme)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"))
                            if tab!="strategy":
                                select=page.get_by_label("Period",exact=True)
                                button=page.get_by_role("button",name="Apply",exact=True)
                                a,b=select.bounding_box(),button.bounding_box()
                                self.assertAlmostEqual(a["height"],b["height"],delta=1)
                                if width==1440:
                                    self.assertAlmostEqual(a["y"]+a["height"],b["y"]+b["height"],delta=1)
                            if artifacts:
                                page.screenshot(path=str(Path(artifacts)/f"growth-{tab}-{width}-{theme}.png"),full_page=True)
            page.set_viewport_size({"width":1440,"height":900})
            page.goto(self.live_server_url+reverse("internal_ops:growth")+"?days=7")
            expect(page.get_by_role("heading",name="New registrations trend")).to_be_visible()
            disclosure=page.get_by_text("View daily values",exact=True)
            disclosure.focus()
            page.keyboard.press("Enter")
            expect(page.get_by_role("region",name="Daily observations")).to_be_visible()
            page.get_by_label("Period",exact=True).select_option("30")
            page.get_by_role("button",name="Apply",exact=True).click()
            expect(page.get_by_label("Period",exact=True)).to_have_value("30")
            browser.close()
