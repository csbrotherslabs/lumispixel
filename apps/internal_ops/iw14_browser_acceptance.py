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
                            headings=page.evaluate("""() => {
                                const root=document.querySelector('.growth-workspace');
                                const ctx=document.createElement('canvas').getContext('2d');
                                const canonical=v=>{ctx.fillStyle='#010203';ctx.fillStyle=v;return ctx.fillStyle};
                                const token=canonical(getComputedStyle(root).getPropertyValue('--lp-text-primary').trim());
                                const lum=v=>{const rgb=canonical(v).slice(1).match(/../g).map(x=>parseInt(x,16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2]};
                                return [...root.querySelectorAll('h2,h3,h4')].filter(h=>h.getClientRects().length).map(h=>{
                                    const css=getComputedStyle(h);let bg;
                                    for(let n=h;n;n=n.parentElement){bg=getComputedStyle(n).backgroundColor;if(bg!=='rgba(0, 0, 0, 0)'&&bg!=='transparent')break;}
                                    const ratio=(Math.max(lum(css.color),lum(bg))+.05)/(Math.min(lum(css.color),lum(bg))+.05);
                                    return {name:h.textContent,color:css.color,ok:canonical(css.color)===token&&css.transition==='none'&&ratio>=4.5,ratio};
                                }).filter(h=>!h.ok);
                            }""")
                            self.assertEqual(headings,[],f"{theme}: {headings}")
                            self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.growth-tabs a')].every(a=>a.getBoundingClientRect().height>=43)"""))
                            self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.growth-chart-wrap')].every(el=>el.scrollWidth<=el.clientWidth+1&&el.scrollHeight<=el.clientHeight+1)"""))
                            if width <= 390:
                                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.growth-metric-table,.growth-strategy-table')].every(t=>t.scrollWidth<=t.clientWidth+1)"""))
                                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.growth-kpis,.growth-metric-group')].every(e=>getComputedStyle(e).paddingBlockStart==='0px')"""))
                            if tab in ("overview","acquisition"):
                                expect(page.locator('[data-growth-chart]')).to_have_attribute("data-rendered","true")
                                expect(page.locator('[data-growth-chart]')).to_have_attribute("data-theme",theme)

                            if tab!="strategy":
                                select=page.get_by_label("Period",exact=True)
                                button=page.get_by_role("button",name="Apply",exact=True)
                                expect(select).to_be_visible()
                                expect(button).to_be_visible()
                                # The shared grid row fixes both controls' layout.
                                # Web-font swaps can move the entire toolbar between
                                # separate Playwright bounding_box() calls. Sample
                                # both real border boxes in one browser task after
                                # fonts and a rendered frame settle, not a retry
                                # until an alignment assertion happens to pass.
                                page.evaluate("""async () => {
                                    await document.fonts.ready;
                                    await new Promise(resolve => requestAnimationFrame(resolve));
                                }""")
                                geometry=page.evaluate("""controls => {
                                    const measure=el=>{
                                        const rect=el.getBoundingClientRect();
                                        const css=getComputedStyle(el);
                                        return {y:rect.y,height:rect.height,bottom:rect.bottom,
                                            gridRow:css.gridRow,alignSelf:css.alignSelf,
                                            transform:css.transform,marginBlock:css.marginBlock};
                                    };
                                    return {period:measure(controls[0]),apply:measure(controls[1]),
                                        fontStatus:document.fonts.status,scrollY:window.scrollY};
                                }""",[select.element_handle(),button.element_handle()])
                                a,b=geometry["period"],geometry["apply"]
                                diagnostic=f"{theme}, {width}px, {tab}: {geometry}"
                                self.assertAlmostEqual(a["height"],b["height"],delta=1,msg=diagnostic)
                                if width==1440:
                                    self.assertAlmostEqual(a["y"],b["y"],delta=1,msg=diagnostic)
                                    self.assertAlmostEqual(a["bottom"],b["bottom"],delta=1,msg=diagnostic)
                            if width == 1440 and tab != "strategy":
                                cards=page.locator(".growth-kpi").all()
                                if len(cards)>1:
                                    boxes=[item.bounding_box() for item in cards]
                                    self.assertLessEqual(max(b["height"] for b in boxes)-min(b["height"] for b in boxes),1)
                            if artifacts:
                                page.screenshot(path=str(Path(artifacts)/f"growth-{tab}-{width}-{theme}.png"),full_page=True)
            page.set_viewport_size({"width":1440,"height":900})
            page.goto(self.live_server_url+reverse("internal_ops:growth")+"?days=7")
            expect(page.get_by_role("heading",name="New registrations trend")).to_be_visible()
            disclosure=page.get_by_text("View daily values",exact=True)
            disclosure.focus()
            page.keyboard.press("Enter")
            expect(page.get_by_role("region",name="Daily observations")).to_be_visible()
            page.emulate_media(reduced_motion="no-preference")
            page.evaluate("document.body.setAttribute('data-workspace-theme','dark')")
            self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.growth-workspace h2,.growth-workspace h3,.growth-workspace h4')].every(h=>getComputedStyle(h).transition==='none')"""))
            page.get_by_label("Metric",exact=True).select_option("growth.activation_rate")
            page.get_by_role("button",name="View",exact=True).click()
            expect(page.get_by_role("heading",name="Activation rate trend")).to_be_visible()
            expect(page.get_by_role("heading",name="No measured daily trend")).to_be_visible()
            page.get_by_label("Period",exact=True).select_option("30")
            page.get_by_role("button",name="Apply",exact=True).click()
            expect(page.get_by_label("Period",exact=True)).to_have_value("30")
            expect(page.get_by_label("Metric",exact=True)).to_have_value("growth.activation_rate")
            browser.close()
