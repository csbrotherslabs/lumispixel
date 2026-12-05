import json
from datetime import datetime, timedelta, timezone as utc
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.test import Client as Browser, TestCase
from django.urls import reverse

from apps.accounts.models import PhotographerProfile, User
from apps.clients.models import Client, ClientSession, MiniSession
from .models import PersonalAvailability, PersonalScheduleBlock, ScheduleConstraint, StudioMembership, StudioRole
from .professional_schedule import wall_time
from .scheduling import availability_for
from .studio_urls import studio_url


class ProfessionalScheduleTests(TestCase):
    def setUp(self):
        self.user = self.account("calendar@example.com")
        self.owner_a = self.account("calendar-a@example.com")
        self.owner_b = self.account("calendar-b@example.com")
        self.a = self.studio(self.owner_a, "Private Studio A")
        self.b = self.studio(self.owner_b, "Studio B")
        self.own = self.studio(self.user, "My own business")
        self.a_member = self.member(self.a, self.user)
        self.b_member = self.member(self.b, self.user)
        self.start = datetime(2030, 6, 3, 15, tzinfo=utc.utc)
        self.end = self.start + timedelta(hours=1)
        self.url = reverse("accounts:professional-schedule")
        self.client.force_login(self.user)

    def account(self, email):
        return User.objects.create_user(email=email, account_status=User.AccountStatus.ACTIVE, email_verified=True)

    def studio(self, owner, name):
        return PhotographerProfile.objects.create(user=owner, business_name=name, onboarding_completed=True)

    def member(self, studio, user):
        return StudioMembership.objects.create(studio=studio, user=user,
            role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)

    def booking(self, studio, title, member=None, *, start=None, status=ClientSession.Status.CONFIRMED):
        client = Client.objects.create(photographer=studio, first_name="Secret client")
        session = ClientSession.objects.create(photographer=studio, client=client,
            session_type="Wedding", event_title=title, starts_at=start or self.start, duration_minutes=60,
            status=status, notes="Confidential notes", booking_value=99999)
        if member is not None:
            session.assigned_members.add(member)
        return session

    def check(self, *, studio=None, member=None, start=None, **kwargs):
        return availability_for(studio=studio or self.b, member_ids=[member.pk] if member else [],
            starts_at=start or self.start, duration_minutes=60, **kwargs)

    def block(self, user=None, *, blocking=True, kind=PersonalScheduleBlock.Kind.BLOCKED):
        return PersonalScheduleBlock.objects.create(user=user or self.user, title="Private medical appointment",
            kind=kind, starts_at=self.start, ends_at=self.end, blocks_booking=blocking)

    def test_cross_studio_conflict_is_boolean_only(self):
        foreign = self.booking(self.a, "Secret wedding", self.a_member)
        result = self.check(member=self.b_member, lock=True)
        self.assertFalse(result["available"])
        self.assertTrue(result["private_unavailable"])
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(result["constraint_conflicts"], [])
        self.assertNotIn(foreign, result.values())

    def test_owner_implicit_resource_conflicts_with_assigned_work(self):
        self.booking(self.own, "Owner booking")
        self.assertFalse(self.check(studio=self.a, member=self.a_member)["available"])
        self.booking(self.a, "Assigned booking", self.a_member)
        self.assertFalse(self.check(studio=self.own)["available"])

    def test_adjacent_cancelled_and_suspended_assignments_do_not_block(self):
        row = self.booking(self.a, "Other booking", self.a_member)
        self.assertTrue(self.check(member=self.b_member, start=self.end)["available"])
        row.status = ClientSession.Status.CANCELLED
        row.save(update_fields=["status"])
        self.assertTrue(self.check(member=self.b_member)["available"])
        row.status = ClientSession.Status.CONFIRMED
        row.save(update_fields=["status"])
        self.a_member.status = StudioMembership.Status.SUSPENDED
        self.a_member.save(update_fields=["status"])
        self.assertTrue(self.check(member=self.b_member)["available"])

    def test_cross_tenant_corrupt_assignment_is_not_used(self):
        row = self.booking(self.a, "Mismatched relation")
        with self.assertRaises(ValidationError), transaction.atomic():
            row.assigned_members.add(self.b_member)
        self.assertFalse(row.assigned_members.exists())
        # Exercise the read-side defense independently of the write guard.
        field = ClientSession._meta.get_field("assigned_members")
        link = field.remote_field.through.objects.create(**{
            field.m2m_field_name() + "_id": row.pk,
            field.m2m_reverse_field_name() + "_id": self.b_member.pk,
        })
        self.assertIsNotNone(link.pk)
        self.assertTrue(row.assigned_members.filter(pk=self.b_member.pk).exists())
        self.assertTrue(self.check(member=self.b_member)["available"])

    def test_same_studio_exclusion_is_preserved(self):
        row = self.booking(self.b, "Existing booking", self.b_member)
        self.assertTrue(self.check(member=self.b_member, exclude_pk=row.pk)["available"])
        self.assertFalse(self.check(member=self.b_member)["available"])

    def test_personal_block_privacy_and_nonblocking_editing(self):
        row = self.block(blocking=False, kind=PersonalScheduleBlock.Kind.EDITING)
        for studio, member in ((self.a, self.a_member), (self.b, self.b_member)):
            with self.subTest(studio=studio.pk, blocking=False):
                result = self.check(studio=studio, member=member)
                self.assertTrue(result["available"])
                self.assertFalse(result["private_unavailable"])
        row.blocks_booking = True
        row.save(update_fields=["blocks_booking"])
        for studio, member in ((self.a, self.a_member), (self.b, self.b_member)):
            with self.subTest(studio=studio.pk, blocking=True):
                result = self.check(studio=studio, member=member)
                self.assertFalse(result["available"])
                self.assertTrue(result["private_unavailable"])
                self.assertEqual(result["constraint_conflicts"], [])
                self.assertTrue(self.check(studio=studio, member=member, start=self.end)["available"])
                self.assertTrue(self.check(studio=studio)["available"])  # unrelated owner

    def test_foreign_membership_cannot_be_selected_for_availability(self):
        result = self.check(studio=self.b, member=self.a_member)
        self.assertFalse(result["available"])
        self.assertFalse(result["working_hours_ok"])
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(result["constraint_conflicts"], [])
        self.assertEqual(result["error"], "Select active photographers from this workspace.")

    def test_global_hours_and_local_hours_both_apply(self):
        from datetime import time
        PersonalAvailability.objects.create(user=self.user, timezone_name="America/Chicago",
            working_days=["mon"], working_hours_start=time(9), working_hours_end=time(17))
        self.assertTrue(self.check(member=self.b_member)["available"])
        self.assertFalse(self.check(member=self.b_member, start=self.start + timedelta(days=1))["available"])
        self.assertFalse(self.check(member=self.b_member, start=self.start + timedelta(hours=8))["available"])
        self.b_member.availability = StudioMembership.Availability.AWAY
        self.b_member.save(update_fields=["availability"])
        self.assertFalse(self.check(member=self.b_member)["available"])

    def test_mini_session_and_assigned_studio_block(self):
        mini = MiniSession.objects.create(photographer=self.a, name="Private mini",
            starts_at=self.start, slot_duration_minutes=30, slot_count=2, location="Private location")
        mini.assigned_members.add(self.a_member)
        self.assertFalse(self.check(member=self.b_member)["available"])
        mini.status = MiniSession.Status.CANCELLED
        mini.save(update_fields=["status"])
        constraint = ScheduleConstraint.objects.create(studio=self.a, kind=ScheduleConstraint.Kind.VACATION,
            title="Private time", starts_at=self.start, ends_at=self.end, blocks_booking=True)
        constraint.assigned_members.add(self.a_member)
        self.assertFalse(self.check(member=self.b_member)["available"])
        constraint.entire_team = True
        constraint.save(update_fields=["entire_team"])
        self.assertTrue(self.check(member=self.b_member)["available"])

    def test_calendar_only_personal_work_and_authorized_studio_filters(self):
        self.booking(self.a, "My shoot", self.a_member)
        self.booking(self.b, "My other shoot", self.b_member)
        self.booking(self.a, "Not my assignment")
        self.booking(self.own, "Owner shoot")
        self.block()
        response = self.client.get(self.url, {"date": "2030-06-03"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["event_count"], 4)
        for title in ("My shoot", "My other shoot", "Owner shoot", "Private medical appointment"):
            self.assertContains(response, title)
        for secret in ("Not my assignment", "Secret client", "Confidential notes", "99999"):
            self.assertNotContains(response, secret)
        self.assertIn("no-store", response["Cache-Control"])
        response = self.client.get(self.url, {"date": "2030-06-03", "studio": str(self.a.pk)})
        self.assertContains(response, "My shoot")
        self.assertNotContains(response, "My other shoot")
        self.assertNotContains(response, "Private medical appointment")
        self.assertEqual(self.client.get(self.url, {"studio": "999999999999"}).status_code, 404)

    def test_revocation_and_view_permissions(self):
        self.booking(self.a, "Revoked booking", self.a_member)
        self.booking(self.b, "Restricted booking", self.b_member)
        self.a_member.status = StudioMembership.Status.SUSPENDED
        self.a_member.save(update_fields=["status"])
        role = StudioRole.objects.create(studio=self.b, name="No access", code="no-access")
        self.b_member.access_role = role
        self.b_member.save(update_fields=["access_role"])
        response = self.client.get(self.url, {"date": "2030-06-03"})
        self.assertNotContains(response, "Revoked booking")
        self.assertNotContains(response, "Restricted booking")
        self.assertNotContains(response, "Private Studio A")

    def test_create_edit_delete_private_block(self):
        PersonalAvailability.objects.create(user=self.user, timezone_name="UTC")
        data = {"action": "create_block", "kind": "vacation", "title": "Private vacation",
                "starts_at": "2030-06-03T15:00", "ends_at": "2030-06-03T16:00"}
        self.assertRedirects(self.client.post(self.url, data), self.url, fetch_redirect_response=False)
        block = PersonalScheduleBlock.objects.get(user=self.user)
        self.assertTrue(block.blocks_booking)
        self.assertEqual(block.starts_at, self.start)
        self.assertEqual(self.client.get(self.url, {"edit": block.pk}).status_code, 200)
        data.update(action="edit_block", block_id=block.pk, title="Updated vacation")
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        block.refresh_from_db()
        self.assertEqual(block.title, "Updated vacation")
        self.assertEqual(self.client.post(self.url, {"action": "delete_block", "block_id": block.pk}).status_code, 302)
        self.assertFalse(PersonalScheduleBlock.objects.filter(pk=block.pk).exists())

    def test_reject_personal_block_overlapping_existing_booking(self):
        PersonalAvailability.objects.create(user=self.user, timezone_name="UTC")
        self.booking(self.a, "My booking", self.a_member)
        response = self.client.post(self.url, {"action": "create_block", "kind": "blocked", "title": "Unavailable",
            "starts_at": "2030-06-03T15:00", "ends_at": "2030-06-03T16:00"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(PersonalScheduleBlock.objects.filter(user=self.user).exists())

    def test_account_isolation_and_csrf(self):
        block = self.block(user=self.owner_a)
        self.assertEqual(self.client.get(self.url, {"edit": block.pk}).status_code, 404)
        self.assertEqual(self.client.post(self.url, {"action": "delete_block", "block_id": block.pk}).status_code, 404)
        self.assertEqual(self.client.post(self.url, {"action": "edit_block", "block_id": block.pk}).status_code, 404)
        self.assertTrue(PersonalScheduleBlock.objects.filter(pk=block.pk).exists())
        browser = Browser(enforce_csrf_checks=True)
        browser.force_login(self.user)
        self.assertEqual(browser.post(self.url, {"action": "delete_block", "block_id": block.pk}).status_code, 403)
        outsider = self.account("calendar-outsider@example.com")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_hours_validation_and_dst(self):
        data = {"action": "save_hours", "timezone_name": "America/Chicago",
                "working_days": ["mon", "tue"], "working_hours_start": "09:00", "working_hours_end": "17:00"}
        self.assertEqual(self.client.post(self.url, data).status_code, 302)
        settings = PersonalAvailability.objects.get(user=self.user)
        self.assertEqual(settings.working_days, ["mon", "tue"])
        self.assertEqual(self.client.post(self.url, data | {"working_hours_end": "08:00"}).status_code, 400)
        self.assertEqual(self.client.post(self.url, data | {"timezone_name": "Invalid/Zone"}).status_code, 400)
        zone = ZoneInfo("America/Chicago")
        for value in ("2026-03-08T02:30", "2026-11-01T01:30"):
            with self.assertRaises(ValueError):
                wall_time(value, zone)
        self.assertEqual(wall_time("2030-06-03T10:00", zone), self.start)

    def test_studio_preview_does_not_disclose_other_studio_details(self):
        self.booking(self.a, "Secret wedding", self.a_member)
        other = self.booking(self.b, "My studio booking", self.b_member, start=self.end)
        self.client.force_login(self.owner_b)
        url = studio_url(self.b, "photographer_workspace:reschedule_session", kwargs={"pk": other.pk})
        response = self.client.post(url, json.dumps({"starts_at": self.start.isoformat(),
            "duration_minutes": 60, "preview": True}), content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["blocking"])
        self.assertNotContains(response, "Secret wedding")
        self.assertNotContains(response, "Private Studio A")
        self.assertNotContains(response, "Secret client")
        self.assertIn("Unavailable during this time", response.content.decode())

    def test_schedule_uses_shared_shell_and_preserves_controls(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "photographer_workspace/professional_base.html")
        self.assertContains(response, 'href="' + self.url + '" aria-current="page"')
        self.assertContains(response, 'name="action" value="save_hours"')
        self.assertContains(response, 'name="action" value="create_block"')
        self.assertContains(response, 'aria-label="Weekly schedule"')

    def test_calendar_month_and_list_keep_personal_scope(self):
        self.booking(self.a, "Month assigned", self.a_member)
        self.booking(self.a, "Month private unrelated")
        response = self.client.get(self.url, {"view": "month", "date": "2030-06-03"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["days"]) % 7, 0)
        self.assertContains(response, "Month assigned")
        self.assertNotContains(response, "Month private unrelated")
        self.assertEqual(response.context["view"], "month")
        response = self.client.get(self.url, {"view": "list", "date": "2030-06-03"})
        self.assertContains(response, "Month assigned")
        self.assertContains(response, 'aria-label="Schedule list"')
        self.assertEqual(self.client.get(self.url, {"view": "invalid"}).status_code, 404)

    def test_calendar_date_prefills_new_personal_block(self):
        response = self.client.get(self.url, {"view": "month", "date": "2030-06-03", "new": "2030-06-05"})
        self.assertEqual(response.context["drawer"], "block-form")
        self.assertEqual(response.context["edit"]["start"], "2030-06-05T09:00")
        self.assertContains(response, 'name="action" value="create_block"')

    def test_invalid_personal_time_keeps_drawer_and_submitted_values(self):
        response = self.client.post(self.url + "?view=month&date=2030-06-03", {
            "action": "create_block", "kind": "blocked", "title": "Keep my title",
            "starts_at": "2030-06-03T10:00", "ends_at": "2030-06-03T09:00",
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.context["drawer"], "block-form")
        self.assertEqual(response.context["view"], "month")
        self.assertContains(response, "Keep my title", status_code=400)
