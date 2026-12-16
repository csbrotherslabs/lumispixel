"""Extend the existing IW10 local Chromium harness to new processing sections."""
from urllib.parse import parse_qs, urlsplit
from django.urls import reverse
from django.test import override_settings
from playwright.sync_api import expect, sync_playwright
from .iw10_batch_a_browser_acceptance import ResourceWorkspaceBrowserAcceptance



def wait_for_workspace_ready(page):
    """Measure only a fully loaded, styled internal workspace document."""
    page.wait_for_load_state("load")
    page.wait_for_function("document.readyState === 'complete' && document.body.classList.contains('is-internal-nav-ready')")
    missing = page.evaluate("""() => [...document.querySelectorAll('link[rel="stylesheet"]')]
        .filter(link => !link.disabled && !link.sheet).map(link => link.href)""")
    if missing:
        raise AssertionError(f"Workspace stylesheets failed to load at {page.url}: {missing}")


def navigate_workspace(page, control):
    """Arm the navigation listener before a native link or GET form submission."""
    with page.expect_navigation(wait_until="load") as navigation:
        control.click()
    response = navigation.value
    if response is None or response.status != 200:
        raise AssertionError(f"Expected successful document navigation: {page.url}, {response}")
    wait_for_workspace_ready(page)


class ProcessingBrowserAcceptance(ResourceWorkspaceBrowserAcceptance):
    def setUp(self):
        super().setUp()
        from .iw10_browser_fixtures import seed_free_browser_plan
        seed_free_browser_plan()
        # Django ORM work must finish before Playwright starts its event loop.
        from apps.accounts.models import User, PhotographerProfile
        owner = User.objects.create_user(email="iw10-profile-browser@example.invalid",
            password="test-password", primary_role=User.PrimaryRole.PHOTOGRAPHER)
        self.workspace_id = PhotographerProfile.objects.create(user=owner, slug="iw10-profile-browser").pk
        from django.conf import settings
        from django.utils import timezone
        from datetime import timedelta
        from apps.galleries.models import Gallery, GalleryPhoto, GalleryMultipartUpload, GalleryStorageDeletion
        gallery=Gallery.objects.create(photographer_id=self.workspace_id, name="PRIVATE-IW10-BROWSER-GALLERY",
            slug="iw10-browser-gallery", storage_used=2048, image_count=1)
        self.gallery_id=gallery.pk
        from apps.ai_engine.models import AIJob
        job=AIJob.objects.create(photographer_id=self.workspace_id,gallery=gallery,task_type=AIJob.TaskType.BLUR_DETECTION)
        # Seed a retained failure without dispatching work or reserving credits.
        AIJob.objects.filter(pk=job.pk).update(status="failed")
        self.ai_job_id=job.pk
        GalleryPhoto.objects.create(photographer_id=self.workspace_id,gallery=gallery,
            file=f"galleries/{self.workspace_id}/{gallery.pk}/originals/"+("a"*32)+".jpg",
            original_name="PRIVATE-IW10-BROWSER-PHOTO",file_size=1024,status="completed")
        upload=GalleryMultipartUpload.objects.create(photographer_id=self.workspace_id,gallery=gallery,
            object_key=f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/galleries/{self.workspace_id}/{gallery.pk}/originals/"+("b"*32)+".jpg",
            upload_id="PRIVATE-IW10-BROWSER-UPLOAD",original_name="private.jpg",content_type="image/jpeg",file_size=512)
        GalleryMultipartUpload.objects.filter(pk=upload.pk).update(last_activity_at=timezone.now()-timedelta(seconds=settings.B2_MULTIPART_STALE_AFTER_SECONDS+10))
        GalleryMultipartUpload.objects.create(photographer_id=self.workspace_id,gallery=gallery,
            object_key=f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/galleries/{self.workspace_id}/{gallery.pk}/originals/"+("c"*32)+".jpg",
            upload_id="PRIVATE-IW10-BROWSER-COMPLETED",original_name="private.jpg",content_type="image/jpeg",file_size=128,completed_at=timezone.now())
        GalleryStorageDeletion.objects.create(storage_backend="b2",object_key="PRIVATE-IW10-BROWSER-DELETE",
            photographer_id=self.workspace_id,gallery_id=gallery.pk,attempts=settings.GALLERY_STORAGE_DELETION_MAX_ATTEMPTS,
            last_error="PRIVATE-IW10-BROWSER-ERROR")

    def test_bookmarks_drawer_and_responsive_layout(self):
        origin = urlsplit(self.live_server_url)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
                context.add_cookies([self.cookie])
                def local_only(route):
                    target = urlsplit(route.request.url)
                    if (target.scheme, target.netloc) == (origin.scheme, origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*", local_only)
                page = context.new_page()
                url = self.live_server_url + reverse("internal_ops:ai_operations")
                def assert_layout(width, section):
                    # Match Batch A: inspect the completed sidebar initialization.
                    wait_for_workspace_ready(page)
                    expect(page.locator("#internalMainContent h1")).to_be_visible()
                    result = page.evaluate("""() => {
                        const root = document.documentElement;
                        return {width: root.clientWidth, scroll: root.scrollWidth,
                            offenders: Array.from(document.querySelectorAll('#internalMainContent *'))
                                .filter(el => {
                                    const r = el.getBoundingClientRect();
                                    return r.width && r.right > root.clientWidth + 2 &&
                                        !el.closest('.lp-internal-table-region, .iw10-nav');
                                }).slice(0, 10).map(el => ({
                                    tag: el.tagName, className: String(el.className).slice(0, 120),
                                    right: Math.round(el.getBoundingClientRect().right)
                                }))};
                    }""")
                    self.assertLessEqual(result["scroll"], result["width"] + 2,
                                         f"viewport={width} section={section} url={page.url}: {result}")

                def assert_storage_contrast(width, section):
                    # Read actual computed text/background colors, not just visibility.
                    wait_for_workspace_ready(page)
                    failures=page.evaluate("""() => {
                        const rgba = value => {
                            const match = value.match(/^rgba?\\(([^)]+)\\)$/);
                            if (!match) throw Error('Unexpected computed color: '+value);
                            const p=match[1].split(',').map(Number);
                            return [p[0],p[1],p[2],p.length===4?p[3]:1];
                        };
                        const blend=(front,back)=>front.slice(0,3).map((v,i)=>v*front[3]+back[i]*(1-front[3]));
                        const luminance=rgb=>rgb.map(x=>x/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
                            .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
                        const selector='.storage-premium .opx-hero h1,.storage-premium .st-primary-metric>strong,.storage-premium .rw-summary-card>strong,.storage-premium .st-nav a[aria-current=page],'
                            +'.storage-premium .st-kpi>strong,.storage-premium .st-panel h2,'
                            +'.ae-workspace .ae-group-title,.ae-workspace .ae-card h4,.ae-workspace .ae-open,.ae-drawer[open] header h2,.ae-drawer[open] footer button,.storage-premium .st-drawer[open] header h2,'
                            +'.storage-premium .st-drawer[open] footer button,.ai-premium .opx-hero h1,.ai-premium .iw10-nav a[aria-current=page],'
                            +'.ai-premium .ops-panel h2,.ai-premium .ai-workload-counts strong,.ai-premium .ai-action,'
                            +'.ai-premium .ai-drawer[open] header h2,.ai-premium .ai-drawer[open] footer button,.ai-command-center .ac-kpi>strong,.ai-command-center .ac-health-main strong,.aw-dashboard .aw-kpi>strong,.aw-dashboard .aw-heading h2,.aw-dashboard .aw-evidence-state strong,.credit-management .cm-balances strong,.credit-management .cm-button,.credit-management .cm-drawer[open] h2';
                        return Array.from(document.querySelectorAll(selector)).filter(el=>el.getClientRects().length && getComputedStyle(el).visibility==='visible')
                            .map(el=>{
                                const backgrounds=[];
                                for(let node=el;node;node=node.parentElement){
                                    const bg=rgba(getComputedStyle(node).backgroundColor);
                                    backgrounds.push(bg);
                                    if(bg[3]===1) break;
                                }
                                let bg=[255,255,255];
                                for(const layer of backgrounds.reverse()) bg=blend(layer,bg);
                                const fg=blend(rgba(getComputedStyle(el).color),bg);
                                const a=luminance(fg),b=luminance(bg);
                                return {text:el.textContent.trim().slice(0,60),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};
                            }).filter(row=>row.ratio<4.5);
                    }""")
                    self.assertEqual(failures,[],f"Storage contrast viewport={width} section={section}: {failures}")

                def assert_storage_controls(width, section):
                    wait_for_workspace_ready(page)
                    result=page.evaluate("""() => {
                        const forms=Array.from(document.querySelectorAll('.iw10-page .st-control-form,.iw10-page .iw10-processing-filter'));
                        return forms.flatMap(form=>{
                            const controls=Array.from(form.querySelectorAll('.st-control-field input,.st-control-field select,.st-control-actions button,.st-control-actions a,.iw10-filter-field input,.iw10-filter-field select,.iw10-filter-actions button,.iw10-filter-actions a'))
                                .filter(el=>el.getClientRects().length).map(el=>{
                                    const r=el.getBoundingClientRect();
                                    return {text:el.textContent.trim()||el.name,height:r.height,bottom:r.bottom,top:r.top};
                                });
                            const failures=controls.filter(c=>Math.abs(c.height-42)>1);
                            for(let i=0;i<controls.length;i++) for(let j=i+1;j<controls.length;j++){
                                const a=controls[i],b=controls[j];
                                if(Math.abs(a.top-b.top)<10 && Math.abs(a.bottom-b.bottom)>1) failures.push({a,b});
                            }
                            return failures;
                        });
                    }""")
                    self.assertEqual(result,[],f"Storage control alignment viewport={width} section={section}: {result}")

                for width in (1440, 768, 390, 320):
                    page.set_viewport_size({"width": width, "height": 900})
                    self.assertEqual(page.goto(url, wait_until="load").status, 200)
                    nav = page.get_by_role("navigation", name="Resource operations sections")
                    with self.subTest(width=width, section="Overview"):
                        assert_layout(width, "Overview")
                        expect(page.get_by_role("heading",name="Processing pipelines")).to_be_visible()
                        expect(page.locator(".ac-kpis .ac-kpi")).to_have_count(3)
                        expect(page.locator(".ac-pipeline-table tbody tr")).to_have_count(3)
                        expect(page.locator(".iw10-link-grid")).to_have_count(0)
                        assert_storage_contrast(width,"AI overview")
                    for section in ("Processing jobs", "Attempts", "Workers & queues", "Exceptions"):
                        with self.subTest(width=width, section=section):
                            navigate_workspace(page, nav.get_by_role("link", name=section, exact=True))
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, section)
                            assert_storage_contrast(width,section)
                            assert_storage_controls(width,section)
                            if section=="Exceptions":
                                expect(page.get_by_text("Processing failed",exact=True)).to_be_visible()
                            if section=="Workers & queues":
                                expect(page.get_by_text("Worker response evidence unavailable",exact=True)).to_be_visible()
                    page.get_by_label("Pipeline", exact=True).select_option("semantic")
                    navigate_workspace(page, page.get_by_role("button", name="Apply filters"))
                    expect(page.get_by_label("Pipeline", exact=True)).to_have_value("semantic")
                    self.assertIn("pipeline=semantic", page.url)
                    with self.subTest(width=width, section="Filtered exceptions"):
                        assert_layout(width, "Filtered exceptions")
                        assert_storage_controls(width,"AI processing filters")
                    for section in ("AI credits & usage", "Ledger", "Reconciliation", "Credit adjustments"):
                        with self.subTest(width=width, section=section):
                            navigate_workspace(page, nav.get_by_role("link", name=section, exact=True))
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, section)
                            assert_storage_controls(width,section)
                            assert_storage_contrast(width,section)
                    expect(page.get_by_role("heading", name="New credit grant request")).to_be_visible()
                    expect(page.get_by_label("Purchased AI units")).to_be_visible()
                    assert_layout(width, "Grant form")
                    navigate_workspace(page, nav.get_by_role("link",name="Data evidence",exact=True))
                    expect(page.locator(".ae-workspace")).to_be_visible()
                    expect(page.locator(".ae-group")).to_have_count(3)
                    expect(page.locator(".ae-card")).to_have_count(7)
                    ai_evidence=page.get_by_role("button",name="Open evidence").first
                    ai_evidence.click()
                    expect(page.get_by_role("dialog")).to_be_visible()
                    expect(page.get_by_role("dialog").locator("header")).to_be_in_viewport()
                    expect(page.get_by_role("dialog").locator("footer")).to_be_in_viewport()
                    assert_storage_contrast(width,"AI evidence drawer")
                    page.keyboard.press("Escape")
                    expect(ai_evidence).to_be_focused()
                    navigate_workspace(page, nav.get_by_role("link",name="History",exact=True))
                    expect(page.get_by_text("No historical processing data",exact=True)).to_have_count(1)
                    expect(page.get_by_text("No historical credit data",exact=True)).to_have_count(1)
                    expect(page.locator(".ah-svg")).to_have_count(0)
                    assert_layout(width,"AI history")
                    assert_storage_controls(width,"AI history")
                    storage_url = self.live_server_url + reverse("internal_ops:storage_operations")
                    self.assertEqual(page.goto(storage_url, wait_until="load").status, 200)
                    for section in ("Overview", "Photographer storage", "Gallery storage", "Reconciliation", "Physical inventory", "Uploads", "Deletions"):
                        with self.subTest(width=width, storage_section=section):
                            navigate_workspace(page, nav.get_by_role("link", name=section, exact=True))
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, "Storage " + section)
                            assert_storage_contrast(width,section)
                            assert_storage_controls(width,section)
                            expect(page.locator(".storage-premium .opx-hero h1")).to_have_text("Storage Operations")
                    page.get_by_label("State", exact=True).select_option("exhausted")
                    navigate_workspace(page, page.get_by_role("button", name="Apply filters"))
                    expect(page.get_by_label("State", exact=True)).to_have_value("exhausted")
                    assert_layout(width, "Filtered deletions")
                    expect(page.get_by_role("cell",name="Exhausted",exact=True)).to_be_visible()
                    navigate_workspace(page, nav.get_by_role("link", name="Photographer storage", exact=True))
                    expect(page.get_by_role("meter",name="Committed quota")).to_be_visible()
                    page.get_by_role("link",name="View details").first.click()
                    drawer=page.get_by_role("dialog")
                    expect(drawer).to_be_visible()
                    expect(drawer.get_by_text("Review mismatch",exact=False)).to_be_visible()
                    expect(drawer.get_by_role("link",name="Full reconciliation")).to_be_visible()
                    expect(drawer.locator("header")).to_be_in_viewport()
                    expect(drawer.locator("footer")).to_be_in_viewport()
                    assert_storage_contrast(width,"Workspace drawer")
                    page.keyboard.press("Escape")
                    expect(drawer).not_to_be_visible()
                    expect(page.get_by_role("button",name="Open workspace details")).to_be_focused()
                    assert_layout(width,"Populated capacity drawer")
                    navigate_workspace(page, nav.get_by_role("link",name="Overview",exact=True))
                    expect(page.get_by_text("Operational health",exact=True)).to_be_visible()
                    expect(page.get_by_role("link",name="Stale upload candidates 1")).to_be_visible()
                    expect(page.get_by_text("PRIVATE-IW10-BROWSER-GALLERY",exact=True)).to_have_count(0)
                    assert_layout(width,"Populated storage overview")
                    expect(page.locator(".rw-summary-grid .rw-summary-card")).to_have_count(3)
                    expect(page.locator(".st-capacity-composition")).to_have_count(0)
                    assert_storage_contrast(width,"Overview")
                    navigate_workspace(page, nav.get_by_role("link",name="Uploads",exact=True))
                    expect(page.get_by_label("State",exact=True)).to_have_value("attention")
                    expect(page.get_by_role("cell",name="Stale candidate",exact=True)).to_be_visible()
                    expect(page.get_by_role("cell",name="Completed",exact=True)).to_have_count(0)
                    navigate_workspace(page, page.get_by_role("link",name="Photo uploads",exact=True))
                    expect(page.get_by_text("No matching photo records.",exact=True)).to_be_visible()
                    expect(page.get_by_role("heading",name="Multipart upload monitoring")).to_have_count(0)
                    page.get_by_label("Photo state",exact=True).select_option("completed")
                    navigate_workspace(page, page.get_by_role("button",name="Filter photos"))
                    expect(page.get_by_role("cell",name="Completed",exact=True)).to_be_visible()
                    assert_layout(width,"Photo upload tab")
                    assert_storage_controls(width,"Photo upload tab")
                    navigate_workspace(page, nav.get_by_role("link",name="History",exact=True))
                    expect(page.get_by_text("No measured days in this window",exact=True)).to_have_count(1)
                    assert_layout(width,"Storage history empty state")
                    assert_storage_controls(width,"Storage history")
                    navigate_workspace(page, nav.get_by_role("link",name="Data evidence",exact=True))
                    expect(nav.get_by_role("link",name="Data evidence",exact=True)).to_have_attribute("aria-current","page")
                    expect(page.locator(".ae-workspace")).to_be_visible()
                    expect(page.locator(".ae-card")).to_have_count(4)
                    assert_layout(width,"Storage evidence")
                    assert_storage_contrast(width,"Evidence directory")
                    evidence_button=page.get_by_role("button",name="Open evidence").first
                    evidence_button.click()
                    expect(page.get_by_role("dialog")).to_be_visible()
                    assert_storage_contrast(width,"Evidence drawer")
                    page.keyboard.press("Escape")
                    expect(evidence_button).to_be_focused()
                    cost_url = self.live_server_url + reverse("internal_ops:infrastructure_economics")
                    self.assertEqual(page.goto(cost_url, wait_until="load").status, 200)
                    for section in ("Overview", "Provider costs", "Rate cards", "Allocations", "Unit economics"):
                        with self.subTest(width=width, cost_section=section):
                            navigate_workspace(page, nav.get_by_role("link", name=section, exact=True))
                            expect(nav.get_by_role("link", name=section, exact=True)).to_have_attribute("aria-current", "page")
                            assert_layout(width, "Infrastructure " + section)
                            assert_storage_controls(width,"Infrastructure "+section)
                            if section=="Overview":
                                expect(page.get_by_role("heading",name="Infrastructure expenses")).to_be_visible()
                                expect(page.locator(".iw10-link-grid")).to_have_count(0)
                    page.get_by_label("Evidence basis", exact=True).select_option("estimated")
                    navigate_workspace(page, page.get_by_role("button", name="Apply filters"))
                    expect(page.get_by_label("Evidence basis", exact=True)).to_have_value("estimated")
                    assert_layout(width, "Filtered unit economics")
                    for route in ("ai_operations","storage_operations","infrastructure_economics"):
                        history_url = self.live_server_url + reverse("internal_ops:"+route) + "?section=history"
                        self.assertEqual(page.goto(history_url, wait_until="load").status, 200)
                        assert_layout(width, route+" history")
                    profile_url = self.live_server_url + reverse("internal_ops:photographer_detail", args=[self.workspace_id]) + "?section=resources"
                    self.assertEqual(page.goto(profile_url, wait_until="load").status, 200)
                    expect(page.get_by_role("heading",name="Storage and capacity")).to_be_visible()
                    assert_layout(width, "Photographer resource profile")
                context.close()
            finally:
                browser.close()

    def test_ai_command_center_only(self):
        """Fast page-specific acceptance; leave other sections to existing consolidated gate."""
        origin=urlsplit(self.live_server_url)
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(headless=True)
            try:
                context=browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
                context.add_cookies([self.cookie])
                def local_only(route):
                    target=urlsplit(route.request.url)
                    if (target.scheme,target.netloc)==(origin.scheme,origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*",local_only)
                page=context.new_page()
                url=self.live_server_url+reverse("internal_ops:ai_operations")
                for width in (1440,768,390,320):
                    with self.subTest(width=width):
                        page.set_viewport_size({"width":width,"height":900})
                        self.assertEqual(page.goto(url,wait_until="load").status,200)
                        wait_for_workspace_ready(page)
                        expect(page.locator(".opx-hero h1")).to_have_text("AI Operations")
                        expect(page.locator(".ac-kpi")).to_have_count(3)
                        expect(page.locator("[data-ai-total=failed]")).to_have_text("1")
                        expect(page.locator(".ac-pipeline-table tbody tr")).to_have_count(3)
                        expect(page.get_by_role("heading",name="Processing health")).to_be_visible()
                        expect(page.get_by_role("heading",name="Worker monitoring")).to_be_visible()
                        expect(page.get_by_role("heading",name="Recent gallery processing")).to_be_visible()
                        expect(page.locator(".ac-activity-row")).to_have_count(1)
                        expect(page.get_by_text("PRIVATE-IW10-BROWSER-GALLERY",exact=True)).to_have_count(0)
                        expect(page.locator(".iw10-preview")).to_have_count(0)
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                        # At wide desktop sizes the health panels share one aligned row.
                        if width==1440:
                            panels=page.locator(".ac-health")
                            first,second=panels.nth(0).bounding_box(),panels.nth(1).bounding_box()
                            self.assertLessEqual(abs(first["y"]-second["y"]),2)
                            self.assertLessEqual(abs(first["height"]-second["height"]),2)
                        navigate_workspace(page, page.get_by_role("link",name="Review 1 failed Gallery AI jobs"))
                        expect(page.get_by_role("navigation",name="Resource operations sections").get_by_role("link",name="Exceptions",exact=True)).to_have_attribute("aria-current","page")
                        expect(page.get_by_label("Status",exact=True)).to_have_value("failed")
                context.close()
            finally:
                browser.close()

    @override_settings(IW10_WORKER_OBSERVATION_ENABLED=False)
    def test_ai_worker_dashboard_only(self):
        """Focused local browser acceptance for missing and populated worker samples."""
        from apps.ai_engine.models import WorkerObservation
        from django.utils import timezone
        origin=urlsplit(self.live_server_url)
        url=self.live_server_url+reverse("internal_ops:ai_operations")+"?section=workers"
        for observed in (False,True):
            # All ORM setup occurs before starting the synchronous Playwright loop.
            WorkerObservation.objects.all().delete()
            if observed:
                WorkerObservation.objects.create(pk=1,observed_at=timezone.now(),status="observed",
                    responding_workers=2,default_queue_workers=0,visual_queue_workers=2,dedicated_queues=True)
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch(headless=True)
                try:
                    context=browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
                    context.add_cookies([self.cookie])
                    def local_only(route):
                        target=urlsplit(route.request.url)
                        if (target.scheme,target.netloc)==(origin.scheme,origin.netloc):
                            route.continue_()
                        else:
                            route.abort()
                    context.route("**/*",local_only)
                    page=context.new_page()
                    for width in (1440,768,390,320):
                        with self.subTest(width=width,observed=observed):
                            page.set_viewport_size({"width":width,"height":900})
                            self.assertEqual(page.goto(url,wait_until="load").status,200)
                            wait_for_workspace_ready(page)
                            expect(page.locator(".opx-hero h1")).to_have_text("AI Operations")
                            expect(page.locator(".aw-kpi")).to_have_count(3)
                            expect(page.locator(".aw-pipeline")).to_have_count(3)
                            expect(page.locator("[data-worker-metric=responders]")).to_have_text("2" if observed else "—")
                            expect(page.locator(".aw-collection")).to_have_text("Monitoring disabled")
                            if observed:
                                expect(page.locator("[data-worker-coverage=default]")).to_have_text("0")
                                expect(page.locator("[data-worker-coverage=visual]")).to_have_text("2")
                                expect(page.get_by_text("Last sample · monitoring disabled",exact=True)).to_be_visible()
                            else:
                                expect(page.get_by_text("Worker response evidence unavailable",exact=True)).to_be_visible()
                                expect(page.locator(".aw-coverage")).to_have_count(0)
                            expect(page.get_by_text("Completed and cancelled job history",exact=True)).to_have_count(0)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                            if width==1440:
                                panels=page.locator(".aw-main .aw-panel")
                                first,second=panels.nth(0).bounding_box(),panels.nth(1).bounding_box()
                                self.assertLessEqual(abs(first["y"]-second["y"]),2)
                                self.assertLessEqual(abs(first["height"]-second["height"]),2)
                            page.get_by_text("Monitoring evidence",exact=True).click()
                            expect(page.get_by_role("link",name="View data evidence")).to_be_visible()
                            navigate_workspace(page, page.get_by_role("link",name="View Face indexing jobs",exact=True))
                            self.assertIn("section=jobs",page.url)
                            expect(page.get_by_label("Pipeline",exact=True)).to_have_value("face")
                    context.close()
                finally:
                    browser.close()

    def test_ai_credit_directory_only(self):
        """Populated and unprovisioned credit cards, drawer and compact controls."""
        from apps.accounts.models import PhotographerProfile, User
        from apps.billing.ai_usage import get_usage_balance
        from apps.billing.models import AIUsagePeriod
        profile=PhotographerProfile.objects.get(pk=self.workspace_id)
        get_usage_balance(profile)
        AIUsagePeriod.objects.filter(account__photographer_id=profile.pk).update(included_consumed=20,included_reserved=10)
        owner=User.objects.create_user(email="iw10-credit-missing@example.invalid",
            password="test-password",primary_role=User.PrimaryRole.PHOTOGRAPHER)
        missing=PhotographerProfile.objects.create(user=owner,slug="iw10-credit-missing")
        origin=urlsplit(self.live_server_url)
        url=self.live_server_url+reverse("internal_ops:ai_operations")+"?section=balances"
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(headless=True)
            try:
                context=browser.new_context(viewport={"width":1440,"height":900},reduced_motion="reduce")
                context.add_cookies([self.cookie])
                def local_only(route):
                    target=urlsplit(route.request.url)
                    if (target.scheme,target.netloc)==(origin.scheme,origin.netloc):
                        route.continue_()
                    else:
                        route.abort()
                context.route("**/*",local_only)
                page=context.new_page()
                for width in (1440,768,390,320):
                    with self.subTest(width=width):
                        page.set_viewport_size({"width":width,"height":900})
                        self.assertEqual(page.goto(url,wait_until="load").status,200)
                        wait_for_workspace_ready(page)
                        expect(page.locator(".opx-hero h1")).to_have_text("AI Operations")
                        expect(page.locator(".cm-card")).to_have_count(2)
                        expect(page.locator(".cm-card").first.locator("[data-credit-value=included]")).to_have_text("70")
                        expect(page.get_by_role("meter",name="Included credits consumed")).to_have_attribute("aria-valuenow","20")
                        expect(page.get_by_text("Current period unavailable",exact=True)).to_be_visible()
                        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2"))
                        search=page.get_by_label("Search workspace",exact=True)
                        search.fill(str(profile.pk))
                        navigate_workspace(page, page.get_by_role("button",name="Search",exact=True))
                        self.assertEqual(parse_qs(urlsplit(page.url).query).get("q"), [str(profile.pk)])
                        expect(page.locator(".cm-card")).to_have_count(1)
                        form=page.get_by_role("form",name="Filter credit workspaces")
                        search=form.get_by_label("Search workspace",exact=True)
                        button=form.get_by_role("button",name="Search",exact=True)
                        clear=form.get_by_role("link",name="Clear",exact=True)
                        for control in (search,button,clear):
                            expect(control).to_be_visible()
                        expect(search).to_have_value(str(profile.pk))
                        boxes=form.evaluate("""el => [...el.querySelectorAll(
                            '.cm-input-wrap > input, .cm-search-actions > button, .cm-search-actions > a'
                        )].map(control => {
                            const r=control.getBoundingClientRect(), s=getComputedStyle(control);
                            return {x:r.x,y:r.y,width:r.width,height:r.height,
                                name:control.name || control.textContent.trim(),
                                style:{display:s.display,height:s.height,minHeight:s.minHeight,
                                    maxHeight:s.maxHeight,boxSizing:s.boxSizing,padding:s.padding,
                                    lineHeight:s.lineHeight,zoom:s.zoom}};
                        })""")
                        self.assertEqual(len(boxes),3,boxes)
                        for box in boxes:
                            self.assertLessEqual(abs(box["height"]-42),1,
                                f"viewport={width} url={page.url} control={box}")
                        if width==1440:
                            self.assertLessEqual(abs(boxes[0]["y"]-boxes[1]["y"]),1)
                            self.assertLessEqual(abs(boxes[1]["y"]-boxes[2]["y"]),1)
                            self.assertLess(boxes[1]["width"],140)
                        opener=page.get_by_role("button",name="View credit details").first
                        opener.click()
                        drawer=page.get_by_role("dialog")
                        expect(drawer).to_be_visible()
                        expect(drawer.get_by_text("Allowance and ledger details",exact=True)).to_be_visible()
                        expect(drawer.get_by_role("link",name="Reconcile workspace")).to_be_visible()
                        expect(drawer.locator("header")).to_be_in_viewport()
                        expect(drawer.locator("footer")).to_be_in_viewport()
                        page.keyboard.press("Escape")
                        expect(drawer).not_to_be_visible()
                        expect(opener).to_be_focused()
                        navigate_workspace(page, page.get_by_role("link",name="Clear",exact=True))
                        expect(page.locator(".cm-card")).to_have_count(2)
                        expect(page.get_by_text(owner.email,exact=True)).to_have_count(0)
                context.close()
            finally:
                browser.close()
