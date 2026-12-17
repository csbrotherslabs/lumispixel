"""One consolidated Chromium pass over Automation and Email pages; synthetic test database only."""
from datetime import timedelta
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright
from .iw3_fixtures import assert_test_database



class AutomationWorkspaceBrowserAcceptance(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        assert_test_database()
        super().setUpClass()

    def test_responsive_workspace_and_keyboard(self):
        user=get_user_model().objects.create_superuser(email="iw12-browser@example.invalid",password="test")
        client=Client()
        client.force_login(user)
        from apps.notifications.models import EmailDelivery
        from apps.automation.models import AutomationJob, OperationalException
        from apps.automation.test_iw12_execution import owner
        studio = owner("iw12-browser-studio@example.invalid")
        job = AutomationJob.objects.create(photographer=studio, kind="test", event_key="browser",
            target_id=1, status="failed")
        OperationalException.objects.create(source="platform", source_id=str(job.pk), code="execution_failed")
        row = EmailDelivery.objects.create(idempotency_key="x"*64, event_key="browser", status="uncertain",
            subject="PRIVATE-TEST", plain_body="PRIVATE-TEST", recipients=["private@example.invalid"])
        from .automation_overview import HISTORY_KEYS
        from .intelligence_snapshots import _current_day, sync_registry
        from .models import MetricAggregationRun, MetricSnapshot
        now = timezone.now()
        end = _current_day(now).start
        start = end-timedelta(days=1)
        definitions = sync_registry()
        run = MetricAggregationRun.objects.create(requested_start=start, requested_end=end,
            status="partial", finished_at=now)
        MetricSnapshot.objects.bulk_create([MetricSnapshot(definition=definitions[key], run=run,
            period_start=start, period_end=end, status="measured", calculated_at=now, value=value)
            for key, value in zip(HISTORY_KEYS, (10, 8, 1, 8, 6, 1))])
        root = reverse("internal_ops:automation_center")
        email = reverse("internal_ops:email_operations")
        routes = [root] + [root+"?section="+s for s in ("jobs","workflows","findings","support","finance","trends")]
        routes += [email, email+"?section=trends", email+"?section=evidence",
                   reverse("internal_ops:email_delivery_detail", args=[row.pk]), reverse("internal_ops:email_exceptions")]
        origin=urlsplit(self.live_server_url)
        def local_only(route):
            target=urlsplit(route.request.url)
            if (target.scheme,target.netloc)==(origin.scheme,origin.netloc):
                route.continue_()
            else:
                route.abort()
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            try:
                context=browser.new_context(reduced_motion="reduce")
                context.add_cookies([{"name":settings.SESSION_COOKIE_NAME,
                    "value":client.cookies[settings.SESSION_COOKIE_NAME].value,"url":self.live_server_url}])
                context.route("**/*",local_only)
                page=context.new_page()
                def assert_control_alignment():
                    # Inspect the actual border boxes of all rendered controls.
                    errors = page.locator(".ao-form").evaluate_all("""forms => forms.flatMap(form => {
                        const boxes = Array.from(form.querySelectorAll('input:not([type=hidden]), select, button, .ao-form-clear'))
                            .map(e => ({name: e.name || e.textContent.trim(), rect:e.getBoundingClientRect()}))
                            .filter(b => b.rect.width > 0 && b.rect.height > 0)
                        const errors = []
                        for (const a of boxes) {
                            if (Math.abs(a.rect.height - 44) > 1) errors.push([a.name, 'height', a.rect.height])
                            for (const b of boxes) {
                                const sameRow = Math.min(a.rect.bottom,b.rect.bottom) - Math.max(a.rect.top,b.rect.top) > 24
                                if (sameRow && Math.abs(a.rect.bottom - b.rect.bottom) > 1) errors.push([a.name,b.name,'bottom'])
                            }
                        }
                        return errors
                    })""")
                    self.assertEqual(errors, [])

                for width in (1440,1024,768,390,320):
                    page.set_viewport_size({"width":width,"height":900})
                    for path in routes:
                        with self.subTest(width=width,path=path):
                            self.assertEqual(page.goto(self.live_server_url+path).status, 200)
                            expect(page.locator("#internalMainContent h1")).to_have_count(1)
                            expect(page.locator(".ao nav.sh-nav [aria-current=page]")).to_have_count(1)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                            self.assertNotIn("PRIVATE-TEST", page.locator(".ao").inner_text())
                            assert_control_alignment()
                            if path.endswith("?section=jobs") or path.endswith("?section=findings"):
                                recovery = page.locator(".ao-record summary").first
                                recovery.click()
                                expect(page.locator(".ao-record .ao-action-form").first).to_be_visible()
                                assert_control_alignment()
                    page.goto(self.live_server_url+root)
                    expect(page.locator(".ao nav [aria-current=page]")).to_have_text("Overview")
                    expect(page.locator("#ao-health")).to_be_visible()
                    self.assertTrue(page.locator(".ao-domain-row").evaluate_all("""rows => {
                        const h = document.querySelector('.ao-domain-heading')
                        if (!h || getComputedStyle(h).display === 'none') return true
                        const x = e => e.getBoundingClientRect().left
                        return rows.every(row => [...row.children].every((cell,i) => Math.abs(x(cell)-x(h.children[i])) < 2 || i === 1))
                    }"""))
                    overview_summary = page.locator(".ao-trend-detail summary")
                    overview_summary.focus()
                    page.keyboard.press("Enter")
                    expect(page.get_by_role("region", name="Daily execution counts")).to_be_visible()
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
                    page.goto(self.live_server_url+reverse("internal_ops:email_exceptions"))
                    summary = page.locator(".ao summary").first
                    summary.focus()
                    page.keyboard.press("Enter")
                    expect(page.get_by_label("Provider evidence reference")).to_be_visible()
                    assert_control_alignment()
                    expect(page.locator('[aria-label="Delivery exception pages"]')).to_have_count(0)
                    self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+2"))
            finally:
                browser.close()
