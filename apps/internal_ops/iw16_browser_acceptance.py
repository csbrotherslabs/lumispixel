"""Integrated Command Center and shared-shell browser acceptance."""
from datetime import timedelta
import os
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from .iw3_fixtures import assert_test_database
from .models import Department, SupportTicket


@override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
class IntegratedWorkspaceBrowserTests(StaticLiveServerTestCase):
    def test_command_sections_five_widths_themes_and_sidebar(self):
        assert_test_database()
        from playwright.sync_api import sync_playwright, expect
        User = get_user_model()
        admin = User.objects.create_superuser(email="iw16-browser-admin@example.invalid")
        customer = User.objects.create_user(email="iw16-browser-customer@example.invalid")
        ticket = SupportTicket.objects.create(requester=customer, category="technical",
            priority="urgent", subject="PRIVATE SYNTHETIC SUBJECT", description="PRIVATE SYNTHETIC BODY",
            queue=Department.objects.get(code="customer-support"), due_at=timezone.now()-timedelta(days=1))
        client = Client()
        client.force_login(admin)
        cookie = {"name": settings.SESSION_COOKIE_NAME,
                  "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": self.live_server_url}
        dashboard = self.live_server_url + reverse("internal_ops:dashboard")
        artifacts = os.environ.get("IW16_BROWSER_ARTIFACT_DIR")
        if artifacts:
            Path(artifacts).mkdir(parents=True, exist_ok=True)
        pages = (("overview", "", "Executive Command Center"),
                 ("visible", "?view=priorities&scope=visible", "Operational priorities"),
                 ("mine", "?view=priorities&scope=mine", "Operational priorities"),
                 ("governance", "?view=governance", "Governance controls"))
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width":1440,"height":900}, reduced_motion="reduce")
            context.add_cookies([cookie])
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            for width in (1440, 1024, 768, 390, 320):
                page.set_viewport_size({"width":width,"height":900})
                for section, query, heading in pages:
                    with self.subTest(width=width, section=section):
                        self.assertEqual(page.goto(dashboard+query, wait_until="load").status, 200)
                        page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                        expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
                        expect(page.locator("main h1")).to_have_count(1)
                        command_nav = page.get_by_role("navigation", name="Command Center sections")
                        expect(command_nav.locator('[aria-current="page"]')).to_have_count(1)
                        expect(page.locator(".li-nav [aria-current='location']")).to_have_count(1)
                        self.assertEqual(page.evaluate("[...document.querySelectorAll('link[rel=stylesheet]')].filter(l=>!l.disabled&&!l.sheet).map(l=>l.href)"), [])
                        if section == "visible":
                            expect(page.get_by_text(ticket.reference, exact=False).first).to_be_visible()
                            expect(page.get_by_text("PRIVATE SYNTHETIC SUBJECT")).to_have_count(0)
                            expect(page.get_by_text("PRIVATE SYNTHETIC BODY")).to_have_count(0)
                        elif section == "mine":
                            expect(page.get_by_role("heading", name="No matching operational priorities")).to_be_visible()
                        elif section == "governance":
                            expect(page.locator(".iw16-governance .lp-badge--neutral")).to_have_count(17)
                        for theme in ("light", "dark"):
                            with self.subTest(theme=theme):
                                page.evaluate("""theme => {
                                    document.body.setAttribute('data-workspace-theme',theme);
                                    return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                                }""", theme)
                                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.iw16-command-nav a,.iw16-priority-filter nav a,.iw16-priority-heading > a')].every(a=>{
                                    const r=a.getBoundingClientRect();
                                    return r.height>=43&&r.left>=-1&&r.right<=innerWidth+1;
                                })"""))
                                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.iw16-priority-group,.iw16-priority-filter,.iw16-command-nav')].every(e=>e.scrollWidth<=e.clientWidth+1)"""))
                                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('.iw16-priority-group h2,.iw16-priority-empty h2')].every(e=>{
                                    const css=getComputedStyle(e);
                                    const canvas=document.createElement('canvas').getContext('2d');
                                    canvas.fillStyle=css.getPropertyValue('--lp-text-primary').trim();
                                    const expected=canvas.fillStyle;
                                    canvas.fillStyle=css.color;
                                    return canvas.fillStyle===expected;
                                })"""))
                                contrast=page.evaluate("""() => {
                                    const canvas=document.createElement('canvas').getContext('2d');
                                    const lum=value=>{
                                        canvas.fillStyle=value;
                                        const channels=canvas.fillStyle.slice(1).match(/../g).map(x=>parseInt(x,16)/255);
                                        const rgb=channels.map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
                                        return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
                                    };
                                    return [...document.querySelectorAll('.iw16-command-nav a,.iw16-priority-filter nav a,.iw16-priority-heading > a,.iw16-priority-time .lp-badge')].map(e=>{
                                        const fg=getComputedStyle(e).color;
                                        let bg;
                                        for(let n=e;n;n=n.parentElement){
                                            bg=getComputedStyle(n).backgroundColor;
                                            if(bg!=='rgba(0, 0, 0, 0)'&&bg!=='transparent')break;
                                        }
                                        const a=lum(fg),b=lum(bg);
                                        return {label:e.textContent.trim(),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};
                                    }).filter(x=>!(x.ratio>=4.5));
                                }""")
                                self.assertEqual(contrast, [], f"{theme}: {contrast}")
                                active=command_nav.locator('[aria-current="page"]')
                                page.keyboard.press("Tab")
                                active.focus()
                                self.assertTrue(active.evaluate("e=>getComputedStyle(e).outlineStyle!=='none'"))
                                if width <= 390:
                                    boxes=[link.bounding_box() for link in command_nav.locator("a").all()]
                                    self.assertLessEqual(max(b["width"] for b in boxes)-min(b["width"] for b in boxes),1)
                                if artifacts:
                                    page.screenshot(path=str(Path(artifacts)/f"iw16-{section}-{width}-{theme}.png"), full_page=True)
            page.set_viewport_size({"width":390,"height":480})
            self.assertEqual(page.goto(self.live_server_url+reverse("internal_ops:audit")).status, 200)
            page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
            menu=page.get_by_role("button",name="Open navigation")
            menu.click()
            dialog=page.get_by_role("dialog",name="LumisPixel Internal sidebar")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_role("button",name="Close navigation")).to_be_focused()
            selected=dialog.locator('.li-nav [aria-current="location"]')
            self.assertTrue(selected.evaluate("""e=>{
                const nav=e.closest('nav'),a=e.getBoundingClientRect(),b=nav.getBoundingClientRect();
                return nav.scrollTop>0&&a.top>=b.top-1&&a.bottom<=b.bottom+1;
            }"""))
            page.keyboard.press("Escape")
            expect(menu).to_be_focused()
            expect(dialog).to_have_count(0)
            page.set_viewport_size({"width":1440,"height":480})
            page.wait_for_function("!document.getElementById('internalSidebar').inert")
            self.assertTrue(page.locator('.li-nav [aria-current="location"]').evaluate("""e=>{
                const nav=e.closest('nav'),a=e.getBoundingClientRect(),b=nav.getBoundingClientRect();
                return a.top>=b.top-1&&a.bottom<=b.bottom+1;
            }"""))
            self.assertEqual(errors, [])
            browser.close()
