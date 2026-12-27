"""Opt-in Chromium acceptance journeys with real requests and persisted roles."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connections
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import sync_playwright, expect

from apps.accounts.models import PhotographerProfile, User
from apps.billing.models import Plan, PlanAllowance
from apps.clients.models import Client, ClientSession
from apps.galleries.models import Gallery, GalleryInvitation
from .models import ScheduleConstraint, StudioMembership, StudioRole, StudioRolePermission
from .studio_urls import studio_url


@unittest.skipUnless(os.environ.get("LUMISPIXEL_RUN_STUDIO_BROWSER_E2E") == "1",
    "Dedicated studio Chromium acceptance job only")
class StudioReleaseBrowserTests(StaticLiveServerTestCase):
    def setUp(self):
        plan, _ = Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        for key in ("storage_bytes", "active_galleries", "crm_contacts", "team_members", "ai_monthly_actions"):
            PlanAllowance.objects.update_or_create(plan=plan, key=key, defaults={
                "label": key, "limit_type": "numeric", "value": 5*1024**3 if key == "storage_bytes" else 100})
        self.owner = self.account("owner")
        self.studio = PhotographerProfile.objects.create(user=self.owner, business_name="Studio A", onboarding_completed=True)
        self.other = PhotographerProfile.objects.create(user=self.account("other"), business_name="Studio B", onboarding_completed=True)
        self.member = self.membership(self.studio, self.account("photographer"))
        self.manager = self.membership(self.studio, self.account("manager"), role=StudioMembership.Role.MANAGER)
        self.gallery = Gallery.objects.create(photographer=self.studio, name="Assigned portfolio", slug="assigned-portfolio")
        self.hidden = Gallery.objects.create(photographer=self.studio, name="Unassigned private portfolio", slug="unassigned-private-portfolio")
        self.foreign = Gallery.objects.create(photographer=self.other, name="Foreign private portfolio", slug="foreign-private-portfolio")
        self.gallery.assigned_members.add(self.member)
        client = Client.objects.create(photographer=self.studio, first_name="Synthetic client")
        self.booking = ClientSession.objects.create(photographer=self.studio, client=client,
            session_type="Portrait", event_title="Assigned booking", starts_at=timezone.now()+timedelta(days=3))
        self.booking.assigned_members.add(self.member)
        self.addCleanup(self._close_browser)
        self.playwright = self.browser = self.context = None
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(viewport={"width": 1280, "height": 900})
        self.page = self.context.new_page()
        self.page.set_default_timeout(10000)

    def _close_browser(self):
        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()

    def account(self, label):
        return User.objects.create_user(email=f"studio-release-{label}@example.test",
            password="BrowserFixtureOnly123!", email_verified=True, account_status=User.AccountStatus.ACTIVE)

    def membership(self, studio, user, role=StudioMembership.Role.PHOTOGRAPHER):
        return StudioMembership.objects.create(studio=studio, user=user, role=role, status=StudioMembership.Status.ACTIVE)

    def _db(self, operation):
        # Playwright uses an event loop; keep Django's synchronous ORM off it.
        def execute():
            try:
                return operation()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(execute).result(timeout=30)

    def login(self, user):
        def session():
            self.client.force_login(user)
            return self.client.cookies["sessionid"].value
        self.context.clear_cookies()
        self.context.add_cookies([{"name": "sessionid", "value": self._db(session), "url": self.live_server_url}])

    def url(self, name, pk=None, studio=None):
        return self.live_server_url + studio_url(studio or self.studio, "photographer_workspace:"+name,
            kwargs={"pk": pk} if pk is not None else None)

    def open(self, name, pk=None, studio=None, status=200):
        response = self.page.goto(self.url(name, pk, studio))
        self.assertEqual(response.status, status)
        return response

    def test_gallery_card_client_and_metadata_dividers_align(self):
        def add_invites():
            for index in range(5):
                GalleryInvitation.objects.create(
                    gallery=self.gallery, client_name=f"Client {index}",
                    email=f"gallery-client-{index}@example.test",
                    status=GalleryInvitation.Status.ACTIVE,
                )
        self._db(add_invites)
        self.login(self.owner)
        for width in (1280, 768, 390):
            with self.subTest(width=width):
                self.page.set_viewport_size({"width": width, "height": 900})
                self.open("all_galleries")
                card = self.page.locator(f'article[data-gallery-confirm-record="{self.gallery.pk}"]')
                expect(card).to_be_visible()
                expect(card.locator(".lp-gallery-client-avatar")).to_have_count(3)
                expect(card.locator(".lp-gallery-client-overflow")).to_have_text("+2")
                upper = card.locator(".lp-gallery-card-photographer-group").bounding_box()
                lower = card.locator(".lp-gallery-card-stats > div:nth-child(2)").bounding_box()
                self.assertAlmostEqual(upper["x"], lower["x"], delta=1)
                summary = card.locator(".lp-gallery-client-preview > summary")
                summary.click()
                expect(card.locator(".lp-gallery-client-names")).to_be_visible()
                expect(card.locator(".lp-gallery-client-names")).to_contain_text("Client 0")
                summary.press("Escape")
                expect(card.locator(".lp-gallery-client-names")).not_to_be_visible()

    def test_gallery_confirmation_preview_bulk_cancel_and_exact_delete(self):
        self._db(lambda: Gallery.objects.filter(pk=self.gallery.pk).update(image_count=148))
        self._db(lambda: Gallery.objects.filter(pk=self.hidden.pk).update(image_count=6))
        self.login(self.owner)
        self.open("all_galleries")
        self.page.locator('[data-gallery-view="grid"]').click()
        gallery = self.page.locator(f'[data-gallery-confirm-record="{self.gallery.pk}"]')
        other = self.page.locator(f'[data-gallery-confirm-record="{self.hidden.pk}"]')
        other.locator("[data-gallery-check]").check()
        dialog = self.page.locator("[data-gallery-modal]")
        gallery.locator(".lpw-gallery-menu summary").click()
        gallery.locator('[data-card-confirm="delete"]').click()
        expect(dialog).to_be_visible()
        expect(dialog.locator("[data-modal-title]")).to_have_text("Delete gallery?")
        expect(dialog.locator("[data-modal-selection-title]")).to_have_text(self.gallery.name)
        expect(dialog.locator("[data-modal-selection-meta]")).to_have_text("148 photos · Draft")
        expect(dialog.locator("[data-modal-image-placeholder]")).to_be_visible()
        expect(dialog.get_by_role("button", name="Cancel", exact=True)).to_be_focused()
        self.page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        expect(gallery.locator(".lpw-gallery-menu summary")).to_be_focused()
        expect(other.locator("[data-gallery-check]")).to_be_checked()
        expect(gallery.locator("[data-gallery-check]")).not_to_be_checked()

        gallery.locator("[data-gallery-check]").check()
        self.page.locator('[data-gallery-view="list"]').click()
        self.page.locator('[data-gallery-confirm="delete"]').click()
        expect(dialog.locator("[data-modal-selection-title]")).to_have_text("2 galleries selected")
        expect(dialog.locator("[data-modal-selection-meta]")).to_have_text("154 photos in total")
        expect(dialog.locator("[data-modal-image]")).to_be_hidden()
        dialog.get_by_role("button", name="Close confirmation").click()
        expect(dialog).to_be_hidden()

        self.page.set_viewport_size({"width": 390, "height": 740})
        self.page.locator('[data-gallery-view="grid"]').click()
        gallery.locator(".lpw-gallery-menu summary").click()
        gallery.locator('[data-card-confirm="archive"]').click()
        expect(dialog.locator("[data-modal-warning]")).to_be_hidden()
        expect(dialog.locator("[data-modal-submit]")).to_have_attribute("value", "archive")
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        gallery.locator(".lpw-gallery-menu summary").click()
        gallery.locator('[data-card-confirm="delete"]').click()
        expect(dialog.locator("[data-modal-warning]")).to_be_visible()
        box = dialog.bounding_box()
        self.assertGreaterEqual(box["x"], 0)
        self.assertLessEqual(box["x"] + box["width"], 390)
        self.assertGreaterEqual(box["y"], 0)
        self.assertLessEqual(box["y"] + box["height"], 740)
        widths = dialog.locator("footer button").evaluate_all(
            "(buttons) => buttons.map(button => button.getBoundingClientRect().width)"
        )
        self.assertAlmostEqual(widths[0], widths[1], delta=1)
        with self.page.expect_navigation() as navigation:
            dialog.get_by_role("button", name="Delete gallery", exact=True).click()
        self.assertEqual(navigation.value.status, 200)
        self.assertFalse(self._db(lambda: Gallery.objects.filter(pk=self.gallery.pk).exists()))
        self.assertTrue(self._db(lambda: Gallery.objects.filter(pk=self.hidden.pk).exists()))
        self.assertTrue(self._db(lambda: Gallery.objects.filter(pk=self.foreign.pk).exists()))

    def test_owner_creates_and_assigns_read_only_role_and_denies_mutation(self):
        self.login(self.owner)
        self.open("team_roles")
        self.page.get_by_role("link", name="Create role").click()
        form = self.page.locator("[data-role-editor]")
        form.locator('[name="name"]').fill("Browser read only")
        form.locator('[name="activate_explicit"]').check()
        form.locator('[name="grant_galleries"]').select_option("assigned")
        form.locator('[name="grant_galleries.view"]').select_option("assigned")
        expect(form.locator("[data-permission-count]")).to_have_text(__import__("re").compile(r"^2 of .* enabled$"))
        form.get_by_role("button", name="Create role").click()
        role_id = self._db(lambda: StudioRole.objects.get(studio=self.studio, name="Browser read only").pk)
        assignment = self.page.locator("form.lpr-member").filter(
            has=self.page.locator(f'input[name="member_id"][value="{self.member.pk}"]'))
        assignment.locator('[name="role_id"]').select_option(str(role_id))
        assignment.get_by_role("button", name="Update role").click()
        self.assertEqual(self._db(lambda: StudioMembership.objects.get(pk=self.member.pk).access_role_id), role_id)
        self.login(self.member.user)
        self.open("gallery_workspace", self.gallery.pk)
        expect(self.page.locator("#workspace-page-title")).to_have_text(self.gallery.name)
        expect(self.page.locator('a[href="?tab=store"]')).to_have_count(0)
        self.open("gallery_workspace", self.hidden.pk, status=404)
        self.open("team_roles", status=403)
        self.open("gallery_workspace", self.gallery.pk)
        self.page.locator(".lp-gw-actions-menu summary").click()
        with self.page.expect_navigation() as denied:
            self.page.locator('button[value="archive_gallery"]').click()
        self.assertEqual(denied.value.status, 403)
        self.assertIsNone(self._db(lambda: Gallery.objects.get(pk=self.gallery.pk).archived_at))

    def test_manager_invites_photographer_and_assigns_gallery(self):
        self.login(self.manager.user)
        self.open("team_members")
        self.page.locator('[data-member-dialog-open="invite"]').first.click()
        form = self.page.locator("[data-invitation-form]")
        expect(form).to_be_visible()
        for field, value in (("first_name", "Browser"), ("last_name", "Invite"),
                ("email", "browser-invite@example.test"), ("primary_location", "Studio A")):
            form.locator(f'[name="{field}"]').fill(value)
        form.locator('[name="role"]').select_option("photographer")
        form.get_by_role("button", name="Send invitation").click()
        self.assertTrue(self._db(lambda: StudioMembership.objects.filter(studio=self.studio,
            invitation_email="browser-invite@example.test", status=StudioMembership.Status.INVITED).exists()))
        self.open("gallery_workspace", self.hidden.pk)
        self.page.locator("[data-team-open]").click()
        drawer = self.page.get_by_role("dialog", name="Assigned team", exact=True)
        expect(drawer).to_be_visible()
        member = drawer.locator(f'input[name="assigned_members"][value="{self.member.pk}"]')
        expect(member).not_to_be_checked()
        member.check()
        expect(member).to_be_checked()
        drawer.get_by_role("button", name="Save assignments").click()
        self.assertTrue(self._db(lambda: Gallery.objects.get(pk=self.hidden.pk).assigned_members.filter(pk=self.member.pk).exists()))
        self.open("team_roles", status=403)

    def test_workspace_switch_and_revocation_are_isolated(self):
        other_membership = self._db(lambda: self.membership(self.other, self.member.user).pk)
        self.login(self.member.user)
        self.open("gallery_workspace", self.gallery.pk)
        self.page.set_viewport_size({"width": 390, "height": 844})
        switcher = self.page.locator(".lp-switcher--topbar")
        switcher.locator("summary").click()
        original_url = self.page.url
        choice = switcher.locator(f'button[value="studio:{self.other.pk}"]')
        expect(choice.locator("xpath=ancestor::form")).to_have_attribute("target", "_blank")
        with self.context.expect_page() as opened:
            choice.click()
        other_page = opened.value
        try:
            other_page.wait_for_url(self.url("dashboard", studio=self.other), wait_until="load")
            expect(other_page.locator("#workspace-page-title")).to_be_visible()
            expect(self.page).to_have_url(original_url)
            expect(self.page.locator("#workspace-page-title")).to_have_text(self.gallery.name)
            self.assertEqual(self._db(lambda: User.objects.get(pk=self.member.user_id).preferred_studio_id), self.other.pk)
            self.open("gallery_workspace", self.gallery.pk)
            self._db(lambda: StudioMembership.objects.filter(pk=self.member.pk).update(status=StudioMembership.Status.SUSPENDED))
            self.open("gallery_workspace", self.gallery.pk, status=403)
            self.assertEqual(other_page.reload().status, 200)
            self.open("dashboard", studio=self.other)
            self.assertTrue(self._db(lambda: StudioMembership.objects.filter(pk=other_membership,
                status=StudioMembership.Status.ACTIVE).exists()))
        finally:
            other_page.close()

    def test_contract_photographer_editor_and_accountant_matrix(self):
        def prepare():
            def role_for(code, scopes):
                role = StudioRole.objects.create(studio=self.studio, code=code, name=code, explicit_authorization=True)
                for module, scope in scopes.items():
                    StudioRolePermission.objects.bulk_create([
                        StudioRolePermission(role=role, permission=module, scope=scope),
                        StudioRolePermission(role=role, permission=module+".view", scope=scope)])
                return role
            photographer = role_for("contract-browser", {"bookings":"assigned", "galleries":"assigned"})
            StudioMembership.objects.filter(pk=self.member.pk).update(access_role=photographer)
            editor = self.membership(self.studio, self.account("editor"))
            editor.access_role = role_for("editor-browser", {"galleries":"assigned", "schedule":"assigned"})
            editor.save(update_fields=["access_role"])
            self.gallery.assigned_members.add(editor)
            editing = ScheduleConstraint.objects.create(studio=self.studio, title="Assigned editing",
                kind=ScheduleConstraint.Kind.EDITING, starts_at=timezone.now()+timedelta(days=1),
                ends_at=timezone.now()+timedelta(days=1, hours=1))
            editing.assigned_members.add(editor)
            accountant = self.membership(self.studio, self.account("accountant"))
            accountant.access_role = role_for("accountant-browser", {"financials":"all"})
            accountant.save(update_fields=["access_role"])
            return editor.user, accountant.user
        editor, accountant = self._db(prepare)
        self.login(self.member.user)
        self.open("booking_detail", self.booking.pk)
        self.open("gallery_workspace", self.gallery.pk)
        self.open("gallery_workspace", self.hidden.pk, status=404)
        self.open("financial_overview", status=403)
        self.login(editor)
        self.open("gallery_workspace", self.gallery.pk)
        response = self.page.goto(self.live_server_url+reverse("accounts:professional-assignments"))
        self.assertEqual(response.status, 200)
        expect(self.page.get_by_text("Assigned editing", exact=True)).to_be_visible()
        self.open("financial_overview", status=403)
        self.login(accountant)
        self.open("financial_overview")
        self.open("gallery_workspace", self.gallery.pk, status=403)
