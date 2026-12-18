"""Explicit real-browser reporting gate; no skip or external delivery."""
from datetime import timedelta
from pathlib import Path
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .iw3_fixtures import assert_test_database
from .intelligence_contracts import Period, Reading
from .intelligence_snapshots import _current_day, _publish, sync_registry
from .models import MetricAggregationRun
from .reporting.workspace import TABS


@override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
class ReportingBrowserTests(StaticLiveServerTestCase):
    def test_reporting_responsive_themes_and_generation(self):
        assert_test_database()
        from playwright.sync_api import sync_playwright, expect
        admin=get_user_model().objects.create_superuser(email="iw15-browser@example.test")
        end=_current_day(timezone.now()).start
        period=Period(end-timedelta(days=1),end)
        run=MetricAggregationRun.objects.create(requested_start=period.start,requested_end=period.end,
                status=MetricAggregationRun.Status.SUCCEEDED,finished_at=timezone.now())
        definitions=sync_registry()
        with transaction.atomic():
            _publish(run,definitions,[Reading("customer.registrations",0)],period,timezone.now())
        earlier=Period(end-timedelta(days=3),end-timedelta(days=2))
        other_run=MetricAggregationRun.objects.create(requested_start=earlier.start,requested_end=earlier.end,
                status=MetricAggregationRun.Status.SUCCEEDED,finished_at=timezone.now())
        with transaction.atomic():
            _publish(other_run,definitions,[Reading("customer.registrations",12)],earlier,timezone.now())
        client=Client()
        client.force_login(admin)
        cookie={"name":settings.SESSION_COOKIE_NAME,"value":client.cookies[settings.SESSION_COOKIE_NAME].value,
                "url":self.live_server_url}
        root=self.live_server_url+reverse("internal_ops:reporting")
        artifacts=os.environ.get("IW15_BROWSER_ARTIFACT_DIR")
        if artifacts:
            Path(artifacts).mkdir(parents=True,exist_ok=True)
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            context=browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
            context.add_cookies([cookie])
            page=context.new_page()
            page_errors=[]
            page.on("pageerror",lambda error: page_errors.append(str(error)))
            for width in (1440,1024,768,390,320):
                page.set_viewport_size({"width":width,"height":900})
                for tab, _, _ in (*TABS,("preview","","")):
                    with self.subTest(width=width,tab=tab):
                        query="?tab=catalog&report=GR01" if tab=="preview" else "?tab="+tab
                        self.assertEqual(page.goto(root+query,wait_until="load").status,200)
                        page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                        expect(page.get_by_role("heading",name="Reporting Center",exact=True)).to_be_visible()
                        expect(page.get_by_role("navigation",name="Reporting workspace").locator('[aria-current="page"]')).to_have_count(1)
                        self.assertEqual(page.evaluate("[...document.querySelectorAll('link[rel=stylesheet]')].filter(l=>!l.disabled&&!l.sheet).map(l=>l.href)"),[])
                        for theme in ("light","dark"):
                            page.evaluate("(t)=>document.body.setAttribute('data-workspace-theme',t)",theme)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"))
                            # Heading color must resolve to the semantic foreground token in both themes.
                            self.assertTrue(page.evaluate("""() => {
                                const root=document.querySelector('.reporting-workspace');
                                const sample=document.createElement('span');
                                sample.style.color='var(--lp-text-primary)';
                                root.append(sample);
                                const expected=getComputedStyle(sample).color;
                                sample.remove();
                                return [...root.querySelectorAll('h2,h3')].every(h=>getComputedStyle(h).color===expected);
                            }"""))
                            if tab in ("overview","preview"):
                                canvas=page.locator("[data-reporting-chart]")
                                expect(canvas).to_have_attribute("data-rendered","true")
                                expect(canvas).to_have_attribute("data-theme",theme)
                                self.assertTrue(page.evaluate("""() => {
                                    const plot=document.querySelector('.reporting-chart-wrap');
                                    return plot.scrollWidth <= plot.clientWidth+1 && plot.scrollHeight <= plot.clientHeight+1;
                                }"""))
                                self.assertEqual(page.locator(".reporting-metric-table tbody th").first.evaluate("(e)=>getComputedStyle(e).textAlign"),"start")
                                self.assertEqual(page.locator(".reporting-metric-table tbody td").first.evaluate("(e)=>getComputedStyle(e).textAlign"),"end")
                            if width==1440:
                                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.reporting-form')].every(form => {
                                    const fields=[...form.querySelectorAll('input:not([type=hidden]), select, button')].filter(e=>e.offsetWidth);
                                    const rects=fields.map(e=>e.getBoundingClientRect());
                                    return rects.every(r=>Math.abs(r.height-44)<=1 && Math.abs(r.bottom-rects[0].bottom)<=1);
                                })"""))
                            if tab=="preview" and width==1440:
                                for field in ("Start date (UTC)","End date (UTC)"):
                                    a=page.get_by_label(field,exact=True).bounding_box()
                                    b=page.get_by_role("button",name="Apply",exact=True).bounding_box()
                                    self.assertAlmostEqual(a["height"],b["height"],delta=1)
                                    self.assertAlmostEqual(a["y"]+a["height"],b["y"]+b["height"],delta=1)
                            if artifacts:
                                page.screenshot(path=str(Path(artifacts)/f"reporting-{tab}-{width}-{theme}.png"),full_page=True)
            page.set_viewport_size({"width":1440,"height":900})
            page.goto(root+"?tab=catalog&report=GR01")
            yesterday=(timezone.now().date()-timedelta(days=1)).isoformat()
            page.get_by_label("Start date (UTC)").fill(yesterday)
            page.get_by_label("End date (UTC)").fill(yesterday)
            page.get_by_role("button",name="Apply",exact=True).click()
            expect(page.get_by_label("Start date (UTC)")).to_have_value(yesterday)
            expect(page.get_by_role("heading",name="Retained customer account registrations trend")).to_be_visible()
            disclosure=page.get_by_text("Daily observations",exact=True)
            disclosure.focus()
            page.keyboard.press("Enter")
            expect(page.get_by_role("region",name="Daily observations")).to_be_visible()
            expect(page.locator("[data-reporting-chart]")).to_have_attribute("data-rendered","true")
            plot=page.locator("#reporting-plot").text_content()
            import json
            doc=json.loads(plot)
            self.assertEqual(doc["points"],[doc["zero"]])
            lineage=page.get_by_text("Metric definitions & data evidence",exact=True)
            lineage.focus()
            page.keyboard.press("Enter")
            expect(page.locator(".reporting-lineage")).to_have_attribute("open","")
            page.get_by_label("Export format",exact=True).select_option("csv")
            page.get_by_role("button",name="Generate report",exact=True).click()
            expect(page.get_by_role("region",name="Report requests")).to_be_visible()
            expect(page.get_by_text("Queued",exact=True)).to_be_visible()
            self.assertEqual(page_errors,[])
            browser.close()
