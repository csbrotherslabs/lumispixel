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
                            with self.subTest(theme=theme):
                                page.evaluate("""(t) => {
                                    document.body.setAttribute('data-workspace-theme',t);
                                    return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                                }""",theme)
                                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2"))
                                # Check the element-scoped semantic color and its contrast against
                                # the actual opaque card. Normalize via canvas, not a temporary
                                # inline-style DOM element that can be styled by other rules.
                                # Heading contrast must switch with the surface, without the
                                # public-site all-property transition (even in reduced motion).
                                heading_check=page.evaluate("""() => {
                                    const root=document.querySelector('.reporting-workspace');
                                    const ctx=document.createElement('canvas').getContext('2d');
                                    const canonical=value => {
                                        ctx.fillStyle='#010203';
                                        ctx.fillStyle=value;
                                        return ctx.fillStyle;
                                    };
                                    const luminance=color => {
                                        const hex=canonical(color);
                                        if (!/^#[0-9a-f]{6}$/i.test(hex)) return null;
                                        const rgb=[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255)
                                            .map(v=>v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4);
                                        return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
                                    };
                                    const headers=[...root.querySelectorAll('h2,h3')];
                                    const mismatches=headers.flatMap(h=>{
                                        const style=getComputedStyle(h);
                                        const token=getComputedStyle(root).getPropertyValue('--lp-text-primary').trim();
                                        const card=h.closest('.lp-internal-panel');
                                        let background='';
                                        for(let node=h;node;node=node.parentElement) {
                                            const color=getComputedStyle(node).backgroundColor;
                                            if (color!=='rgba(0, 0, 0, 0)' && color!=='transparent') {
                                                background=color;
                                                break;
                                            }
                                        }
                                        const fg=luminance(style.color), bg=background && luminance(background);
                                        const ratio=fg===null||bg===null||bg===''?0:(Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05);
                                        return token && card && canonical(style.color)===canonical(token) && ratio>=4.5
                                            && style.transitionProperty==='none'
                                            ? [] : [{heading:h.textContent.trim(),actual:style.color,token,background,ratio,transition:style.transition}];
                                    });
                                    return {count:headers.length,mismatches};
                                }""")
                                self.assertGreater(heading_check["count"],0)
                                self.assertEqual(heading_check["mismatches"],[], f"{theme}: {heading_check}")
                                # All top-level headers/controls are backed by a shared surface.
                                self.assertTrue(page.evaluate("""() => {
                                    const root=document.querySelector('.reporting-workspace');
                                    const nav=root.querySelector('.reporting-tabs');
                                    const heading=root.querySelector('h2');
                                    return nav.classList.contains('lp-internal-panel') &&
                                        !!heading.closest('.lp-internal-panel') &&
                                        getComputedStyle(nav).backgroundColor!=='rgba(0, 0, 0, 0)';
                                }"""))
                                if tab=="catalog":
                                    catalog_check=page.evaluate("""() => {
                                        const root=document.querySelector('.reporting-workspace');
                                        const cards=[...root.querySelectorAll('.reporting-category')];
                                        const rows=[];
                                        for (const card of cards) {
                                            const rect=card.getBoundingClientRect();
                                            const first=card.querySelector('.reporting-report-list a').getBoundingClientRect();
                                            let row=rows.find(r=>Math.abs(r.top-rect.top)<=1);
                                            if (!row) {row={top:rect.top,cards:[]};rows.push(row);}
                                            row.cards.push({bottom:rect.bottom,width:rect.width,first:first.top});
                                        }
                                        const expected=root.clientWidth>900?3:root.clientWidth>580?2:1;
                                        return {expected,rows:rows.map(r=>r.cards.length),
                                            aligned:rows.every(r=>r.cards.every(c=>
                                                Math.abs(c.bottom-r.cards[0].bottom)<=1 &&
                                                Math.abs(c.width-r.cards[0].width)<=1 &&
                                                (expected===1||Math.abs(c.first-r.cards[0].first)<=1)))};
                                    }""")
                                    self.assertEqual(catalog_check["rows"],[catalog_check["expected"]]*(6//catalog_check["expected"]))
                                    self.assertTrue(catalog_check["aligned"],str(catalog_check))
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
