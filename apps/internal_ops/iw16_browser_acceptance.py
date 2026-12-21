"""Integrated Command Center, approval lifecycle and shared-shell browser acceptance."""
from datetime import timedelta
import os
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client, override_settings
from django.urls import resolve, reverse
from django.utils import timezone

from .iw3_fixtures import assert_test_database
from .models import ApprovalRequest, Department, SupportTicket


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
                                if section == "governance" and width == 1440:
                                    # Same-row cards must share both edges, even when their
                                    # evidence lists contain unequal numbers of records.
                                    cards = page.locator(".iw16-priority-grid > .iw16-priority-group").all()
                                    self.assertEqual(len(cards), 4)
                                    boxes = [card.bounding_box() for card in cards]
                                    for left, right in zip(boxes[::2], boxes[1::2]):
                                        self.assertAlmostEqual(left["y"], right["y"], delta=1)
                                        self.assertAlmostEqual(left["y"] + left["height"], right["y"] + right["height"], delta=1)
                                        self.assertGreater(right["x"], left["x"])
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

    def test_governed_approval_experience_five_widths_and_themes(self):
        assert_test_database()
        from playwright.sync_api import sync_playwright, expect
        User = get_user_model()
        requester = User.objects.create_superuser(email="iw16-approval-creator@example.invalid")
        reviewer = User.objects.create_superuser(email="iw16-approval-reviewer@example.invalid")
        queue_url = self.live_server_url + reverse("internal_ops:approvals")
        create_url = self.live_server_url + reverse("internal_ops:approval_create")
        artifacts = os.environ.get("IW16_BROWSER_ARTIFACT_DIR")
        if artifacts:
            Path(artifacts).mkdir(parents=True, exist_ok=True)

        def session_cookie(user):
            client = Client()
            client.force_login(user)
            return {"name": settings.SESSION_COOKIE_NAME,
                    "value": client.cookies[settings.SESSION_COOKIE_NAME].value, "url": self.live_server_url}

        # Playwright's synchronous API owns an event loop inside this block.
        # Establish Django DB-backed sessions before entering it.
        requester_cookie = session_cookie(requester)
        reviewer_cookie = session_cookie(reviewer)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width":1440,"height":900}, reduced_motion="reduce")
            context.add_cookies([requester_cookie])
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            self.assertEqual(page.goto(queue_url).status, 200)
            expect(page.get_by_role("heading", name="No approval requests", exact=True)).to_be_visible()
            page.get_by_role("link", name="New request", exact=True).click()
            expect(page.get_by_role("heading", name="Request approval", exact=True)).to_be_visible()
            expect(page.locator('[name="proposed_changes"]')).to_have_count(0)
            page.get_by_label("Action type").select_option("other")
            page.get_by_label("Request title").fill("Synthetic continuity review")
            page.get_by_label("Business reason").fill("Review a documented operational exception.")
            page.get_by_label("Requested outcome").fill("Independent review only.")
            page.get_by_label("Record type").select_option("system")
            page.get_by_label("Record reference").fill("synthetic-reference")
            page.get_by_role("button", name="Submit approval request").click()
            expect(page.get_by_role("heading", name="Synthetic continuity review", exact=True)).to_be_visible()
            detail_url = page.url
            match = resolve(urlsplit(detail_url).path)
            self.assertEqual(match.view_name, "internal_ops:approval_detail")
            reference = match.kwargs['reference']
            expect(page.get_by_role("button", name="Approve", exact=True)).to_have_count(0)
            expect(page.get_by_role("button", name="Cancel request", exact=True)).to_be_visible()

            context.clear_cookies()
            context.add_cookies([reviewer_cookie])
            audit_url = self.live_server_url + reverse("internal_ops:audit") + "?q=" + reference
            self.assertEqual(page.goto(audit_url).status, 200)
            audit_link = page.get_by_role("link", name="Created approval request", exact=True)
            expect(audit_link).to_be_visible()
            audit_detail_url = self.live_server_url + audit_link.get_attribute("href")
            pages = (("queue", queue_url, "Approvals"),
                     ("create", create_url, "Request approval"),
                     ("detail", detail_url, "Synthetic continuity review"),
                     ("audit", audit_url, "Audit trail"),
                     ("audit-detail", audit_detail_url, "Created approval request"))
            for width in (1440, 1024, 768, 390, 320):
                page.set_viewport_size({"width":width,"height":900})
                for key, url, heading in pages:
                    with self.subTest(width=width, page=key):
                        self.assertEqual(page.goto(url, wait_until="load").status, 200)
                        page.wait_for_function("document.body.classList.contains('is-internal-nav-ready')")
                        expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible()
                        expect(page.locator("main h1")).to_have_count(1)
                        self.assertEqual(page.evaluate("[...document.querySelectorAll('link[rel=stylesheet]')].filter(l=>!l.disabled&&!l.sheet).map(l=>l.href)"), [])
                        for theme in ("light", "dark"):
                            with self.subTest(theme=theme):
                                page.evaluate("""theme => {
                                    document.body.setAttribute('data-workspace-theme',theme);
                                    return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                                }""", theme)
                                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                                self.assertTrue(page.evaluate("""() => [...document.querySelectorAll(
                                    '.iw16-approvals .lp-internal-control,.iw16-approval-filter select,.iw16-approval-filter input[type=search],.iw16-approval-form input:not([type=hidden]),.iw16-approval-form select,.iw16-approval-form textarea'
                                )].every(e=>{
                                    const r=e.getBoundingClientRect();
                                    return r.height>=43&&r.left>=-1&&r.right<=innerWidth+1;
                                })"""))
                                if width == 1440 and key == "queue":
                                    controls = page.locator(".iw16-approval-filter input[type=search],.iw16-approval-filter select,.iw16-approval-filter button").all()
                                    boxes = [control.bounding_box() for control in controls]
                                    self.assertLessEqual(max(b["y"]+b["height"] for b in boxes)-min(b["y"]+b["height"] for b in boxes), 1)
                                    actions = [a.bounding_box() for a in page.locator(".iw16-approval-actions a").all()]
                                    self.assertLessEqual(max(a["width"] for a in actions)-min(a["width"] for a in actions), 1)
                                if key == "queue":
                                    region = page.get_by_role("region", name="Approval requests table scroll area")
                                    expect(region).to_be_visible()
                                    region.focus()
                                    expect(region).to_be_focused()
                                    if width <= 390:
                                        self.assertTrue(region.evaluate("e=>e.scrollWidth>e.clientWidth"))
                                if key == "create":
                                    field = page.get_by_label("Request title")
                                    page.keyboard.press("Tab")
                                    field.focus()
                                    self.assertTrue(field.evaluate("e=>getComputedStyle(e).outlineStyle!=='none'"))
                                    panels = page.locator(".iw16-request-columns > section").all()
                                    boxes = [panel.bounding_box() for panel in panels]
                                    if width == 1440:
                                        self.assertAlmostEqual(boxes[0]["y"], boxes[1]["y"], delta=1)
                                        self.assertGreater(boxes[1]["x"], boxes[0]["x"])
                                    if width <= 768:
                                        self.assertGreater(boxes[1]["y"], boxes[0]["y"]+boxes[0]["height"]-1)
                                    for area in page.locator(".iw16-request-panel textarea").all():
                                        self.assertLessEqual(area.bounding_box()["height"], 110)
                                if key == "detail":
                                    expect(page.get_by_text("Independent review only.", exact=True)).to_be_visible()
                                    expect(page.get_by_role("button", name="Approve", exact=True)).to_be_visible()
                                    expect(page.get_by_role("button", name="Reject", exact=True)).to_be_visible()
                                if key == "audit":
                                    region = page.get_by_role("region", name="Audit events table scroll area")
                                    expect(region).to_be_visible()
                                    region.focus()
                                    expect(region).to_be_focused()
                                    expect(page.get_by_role("link", name="Created approval request", exact=True)).to_be_visible()
                                    expect(page.get_by_role("link", name="Clear filters", exact=True)).to_be_visible()
                                    expect(page.locator(".iw16-audit-export")).not_to_have_attribute("open", "")
                                    self.assertTrue(page.evaluate("""() => [...document.querySelectorAll(
                                        '.iw16-audit-filter input,.iw16-audit-filter select,.iw16-audit-filter button,.iw16-audit-hero a'
                                    )].every(e=>{
                                        const r=e.getBoundingClientRect();
                                        return r.height>=43&&r.left>=-1&&r.right<=innerWidth+1;
                                    })"""))
                                    if width <= 390:
                                        self.assertTrue(region.evaluate("e=>e.scrollWidth>e.clientWidth"))
                                    if width == 1440:
                                        boxes = [control.bounding_box() for control in page.locator(
                                            ".iw16-audit-filter input,.iw16-audit-filter select,.iw16-audit-filter button").all()]
                                        self.assertLessEqual(max(b["y"]+b["height"] for b in boxes)-min(b["y"]+b["height"] for b in boxes), 1)
                                if key == "audit-detail":
                                    expect(page.get_by_text("approval.request.create", exact=True)).to_be_visible()
                                    expect(page.get_by_role("heading", name="Permitted event evidence")).to_be_visible()
                                contrast = page.evaluate("""() => {
                                    const canvas=document.createElement('canvas').getContext('2d');
                                    const lum=value=>{
                                        canvas.fillStyle=value;
                                        const channels=canvas.fillStyle.slice(1).match(/../g).map(x=>parseInt(x,16)/255);
                                        const rgb=channels.map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);
                                        return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
                                    };
                                    return [...document.querySelectorAll('.iw16-approvals .gov-chip,.iw16-approvals .lp-internal-control,.iw16-audit .gov-chip,.iw16-audit-hero .lp-internal-control,.iw16-audit-filter button')].map(e=>{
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
                                if artifacts:
                                    page.screenshot(path=str(Path(artifacts)/f"iw16-approvals-{key}-{width}-{theme}.png"), full_page=True)
            page.set_viewport_size({"width":1440,"height":900})
            self.assertEqual(page.goto(audit_url).status, 200)
            page.locator(".iw16-audit-export summary").click()
            expect(page.get_by_label("Export reason")).to_be_visible()
            expect(page.get_by_role("button", name="Export CSV")).to_be_visible()
            expect(page.locator(".iw16-audit-export-form input[name=q]")).to_have_value(reference)
            page.get_by_label("Exact event or target ID").fill("no-match")
            page.get_by_role("button", name="Filter", exact=True).click()
            expect(page.get_by_role("heading", name="No matching events")).to_be_visible()
            page.get_by_role("link", name="Clear filters", exact=True).click()
            expect(page.get_by_role("heading", name="Audit events", exact=True)).to_be_visible()
            self.assertEqual(page.goto(queue_url).status, 200)
            page.get_by_label("Search requests").fill("no-match")
            page.get_by_role("button", name="Filter", exact=True).click()
            expect(page.get_by_role("heading", name="No matching requests")).to_be_visible()
            page.get_by_role("link", name="Clear filters", exact=True).click()
            expect(page.get_by_text(reference, exact=False).first).to_be_visible()
            self.assertEqual(page.goto(detail_url).status, 200)
            page.get_by_label("Decision note").fill("Independent review accepted.")
            page.get_by_role("button", name="Approve", exact=True).click()
            expect(page.locator(".iw16-approval-status").get_by_text("Approved", exact=True)).to_be_visible()
            self.assertEqual(errors, [])
            browser.close()

        # Verify the real persisted state only after Playwright's loop exits.
        approval = ApprovalRequest.objects.get(requester_user=requester)
        self.assertEqual(approval.reference, reference)
        self.assertEqual(approval.status, ApprovalRequest.Status.APPROVED)
        self.assertIsNone(approval.executed_at)
