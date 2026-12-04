from datetime import timedelta

from django.db import transaction
from django.test import Client as Browser, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, PhotographerProfile
from apps.clients.models import Client, ClientSession
from apps.galleries.models import Gallery
from apps.notifications.lifecycle import eligible
from apps.notifications.models import EmailDelivery, Notification
from .models import ProfessionalAssignmentEvent, ProfessionalNotificationPreference, ScheduleConstraint, StudioMembership, StudioRole
from .studio_urls import studio_url


@override_settings(PUBLIC_BASE_URL="https://example.test")
class ProfessionalAssignmentTests(TestCase):
    def setUp(self):
        self.user = self.account("assignee@example.com")
        self.owner = self.account("assignment-owner@example.com")
        self.other_owner = self.account("assignment-other-owner@example.com")
        self.studio = PhotographerProfile.objects.create(user=self.owner, business_name="Studio A", onboarding_completed=True)
        self.other = PhotographerProfile.objects.create(user=self.other_owner, business_name="Studio B", onboarding_completed=True)
        self.member = self.membership(self.studio, self.user)
        self.other_member = self.membership(self.other, self.user)
        self.outsider = self.account("assignment-outsider@example.com")
        self.record = Client.objects.create(photographer=self.studio, first_name="Confidential client")
        self.booking = ClientSession.objects.create(photographer=self.studio, client=self.record,
            session_type="Portrait", event_title="Private wedding", starts_at=timezone.now()+timedelta(days=3),
            notes="Private notes", booking_value=98765)
        self.url = reverse("accounts:professional-assignments")
        self.client.force_login(self.user)

    def account(self, email):
        return User.objects.create_user(email=email, email_verified=True, account_status=User.AccountStatus.ACTIVE)

    def membership(self, studio, user):
        return StudioMembership.objects.create(studio=studio, user=user,
            role=StudioMembership.Role.PHOTOGRAPHER, status=StudioMembership.Status.ACTIVE)

    def notices(self):
        return Notification.objects.filter(recipient=self.user, action_url=self.url)

    def deliveries(self):
        return EmailDelivery.objects.filter(lifecycle_kind="professional.assignment")

    def test_assignment_is_recipient_scoped_and_idempotent(self):
        self.booking.assigned_members.add(self.member)
        self.booking.assigned_members.add(self.member)
        self.assertEqual(self.notices().count(), 1)
        self.assertEqual(ProfessionalAssignmentEvent.objects.count(), 1)
        self.assertFalse(Notification.objects.filter(recipient=self.outsider, action_url=self.url).exists())
        self.assertEqual(self.deliveries().count(), 0)
        notice = self.notices().get()
        self.assertNotIn(self.booking.event_title, notice.message)
        self.assertNotIn(self.record.first_name, notice.message)

    def test_removal_reassignment_and_noop_removal(self):
        self.booking.assigned_members.add(self.member)
        self.booking.assigned_members.remove(self.member)
        self.booking.assigned_members.remove(self.member)
        self.booking.assigned_members.add(self.member)
        self.assertEqual(list(ProfessionalAssignmentEvent.objects.order_by("pk").values_list("change", flat=True)),
                         ["assigned", "removed", "assigned"])
        self.booking.assigned_members.clear()
        self.assertEqual(self.notices().filter(title="Assignment removed").count(), 2)

    def test_reverse_assignment_and_rollback(self):
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.member.assigned_bookings.add(self.booking)
            raise RuntimeError("rollback")
        self.assertFalse(self.notices().exists())
        self.assertFalse(ProfessionalAssignmentEvent.objects.exists())
        self.member.assigned_bookings.add(self.booking)
        self.member.assigned_bookings.clear()
        self.assertEqual(list(ProfessionalAssignmentEvent.objects.order_by("pk").values_list("change", flat=True)),
                         ["assigned", "removed"])

    def test_booking_lifecycle_and_noop_save(self):
        self.booking.assigned_members.add(self.member)
        self.booking.starts_at += timedelta(hours=1)
        self.booking.save(update_fields=["starts_at", "updated_at"])
        self.booking.save(update_fields=["starts_at", "updated_at"])
        self.booking.status = ClientSession.Status.COMPLETED
        self.booking.save(update_fields=["status", "updated_at"])
        self.booking.status = ClientSession.Status.CANCELLED
        self.booking.save(update_fields=["status", "updated_at"])
        self.assertEqual(list(ProfessionalAssignmentEvent.objects.order_by("pk").values_list("change", flat=True)),
                         ["assigned", "rescheduled", "completed", "cancelled"])

    def test_foreign_and_revoked_membership_do_not_notify(self):
        self.booking.assigned_members.add(self.other_member)
        self.assertFalse(self.notices().exists())
        self.member.status = StudioMembership.Status.SUSPENDED
        self.member.save(update_fields=["status"])
        self.booking.assigned_members.add(self.member)
        self.assertFalse(self.notices().exists())

    def test_denied_module_does_not_notify(self):
        role = StudioRole.objects.create(studio=self.studio, name="Restricted", code="restricted")
        self.member.access_role = role
        self.member.save(update_fields=["access_role"])
        self.booking.assigned_members.add(self.member)
        self.assertFalse(self.notices().exists())

    def test_email_opt_in_and_lifecycle_checks(self):
        ProfessionalNotificationPreference.objects.create(user=self.user, in_app=False, email=True)
        self.booking.assigned_members.add(self.member)
        first = self.deliveries().get()
        self.assertFalse(self.notices().exists())
        self.assertTrue(eligible(first))
        self.assertNotIn("Private wedding", first.plain_body)
        self.assertNotIn("Studio A", first.plain_body)
        self.booking.starts_at += timedelta(hours=1)
        self.booking.save(update_fields=["starts_at", "updated_at"])
        latest = self.deliveries().latest("pk")
        first.refresh_from_db()
        self.assertEqual(first.status, EmailDelivery.Status.CANCELLED)
        self.assertFalse(eligible(first))
        self.assertTrue(eligible(latest))
        self.member.status = StudioMembership.Status.SUSPENDED
        self.member.save(update_fields=["status"])
        self.assertFalse(eligible(latest))

    def test_email_opt_out_and_recipient_change(self):
        pref = ProfessionalNotificationPreference.objects.create(user=self.user, email=True)
        self.booking.assigned_members.add(self.member)
        delivery = self.deliveries().get()
        self.assertTrue(eligible(delivery))
        pref.email = False
        pref.save(update_fields=["email"])
        self.assertFalse(eligible(delivery))
        pref.email = True
        pref.save(update_fields=["email"])
        self.user.email = "new-assignee@example.com"
        self.user.save(update_fields=["email"])
        self.assertFalse(eligible(delivery))

    def test_gallery_and_editing_assignment_events(self):
        gallery = Gallery.objects.create(photographer=self.studio, name="Private gallery", slug="private-gallery")
        gallery.assigned_members.add(self.member)
        editing = ScheduleConstraint.objects.create(studio=self.studio, kind=ScheduleConstraint.Kind.EDITING,
            title="Private editing", starts_at=timezone.now(), ends_at=timezone.now()+timedelta(hours=1))
        editing.assigned_members.add(self.member)
        self.assertEqual(set(ProfessionalAssignmentEvent.objects.values_list("record_kind", flat=True)),
                         {"gallery", "editing"})
        response = self.client.get(self.url)
        self.assertContains(response, "Private gallery")
        self.assertContains(response, "Private editing")
        self.assertNotContains(response, "Private wedding")

    def test_personal_view_filters_and_revocation(self):
        self.booking.assigned_members.add(self.member)
        response = self.client.get(self.url, {"studio": str(self.studio.pk)})
        self.assertContains(response, "Private wedding")
        self.assertNotContains(response, "Private notes")
        self.assertNotContains(response, "Confidential client")
        self.assertNotContains(response, "98765")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotContains(self.client.get(self.url, {"studio": str(self.other.pk)}), "Private wedding")
        self.assertEqual(self.client.get(self.url, {"studio": "999999999"}).status_code, 404)
        self.member.status = StudioMembership.Status.SUSPENDED
        self.member.save(update_fields=["status"])
        self.assertNotContains(self.client.get(self.url), "Private wedding")

    def test_preferences_are_account_owned_and_csrf_protected(self):
        response = self.client.post(self.url, {"action": "save_preferences", "email": "on", "user_id": str(self.outsider.pk)})
        self.assertEqual(response.status_code, 302)
        pref = ProfessionalNotificationPreference.objects.get(user=self.user)
        self.assertTrue(pref.email)
        self.assertFalse(pref.in_app)
        self.assertFalse(ProfessionalNotificationPreference.objects.filter(user=self.outsider).exists())
        browser = Browser(enforce_csrf_checks=True)
        browser.force_login(self.user)
        self.assertEqual(browser.post(self.url, {"action": "save_preferences"}).status_code, 403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_gallery_assignment_control_rejects_foreign_members_and_self_escalation(self):
        gallery = Gallery.objects.create(photographer=self.studio, name="Gallery work", slug="gallery-work")
        url = studio_url(self.studio, "photographer_workspace:gallery_workspace", kwargs={"pk": gallery.pk})
        self.client.force_login(self.owner)
        data = {"action": "save_team_assignments", "assigned_members": [str(self.other_member.pk)]}
        self.assertEqual(self.client.post(url, data).status_code, 400)
        self.assertFalse(gallery.assigned_members.exists())
        data["assigned_members"] = [str(self.member.pk)]
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertTrue(gallery.assigned_members.filter(pk=self.member.pk).exists())
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(url, {"action": "save_team_assignments"}).status_code, 403)
        self.assertTrue(gallery.assigned_members.filter(pk=self.member.pk).exists())

    def test_duplicate_domain_event_uses_stable_transition_key(self):
        from .assignment_events import publish_assignment
        self.booking.assigned_members.add(self.member)
        publish_assignment(self.booking, self.member, "assigned")
        self.assertEqual(ProfessionalAssignmentEvent.objects.count(), 1)
        self.assertEqual(self.notices().count(), 1)
        event = ProfessionalAssignmentEvent.objects.get()
        self.assertTrue(event.transition_key)

    def test_bulk_gallery_status_change_notifies_assignee(self):
        gallery = Gallery.objects.create(photographer=self.studio, name="Gallery", slug="bulk-gallery")
        gallery.assigned_members.add(self.member)
        self.client.force_login(self.owner)
        url = studio_url(self.studio, "photographer_workspace:gallery_actions")
        response = self.client.post(url, {"gallery_ids": [gallery.pk], "action": "status", "status": Gallery.Status.DELIVERED})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(ProfessionalAssignmentEvent.objects.filter(record_kind="gallery", record_id=gallery.pk, change="completed").exists())

    def test_deleted_editing_assignment_has_durable_notice(self):
        editing = ScheduleConstraint.objects.create(studio=self.studio, kind=ScheduleConstraint.Kind.EDITING,
            title="Private editing", starts_at=timezone.now(), ends_at=timezone.now()+timedelta(hours=1))
        editing.assigned_members.add(self.member)
        pk = editing.pk
        editing.delete()
        self.assertTrue(ProfessionalAssignmentEvent.objects.filter(record_kind="editing", record_id=pk, change="deleted").exists())
        self.assertTrue(self.notices().filter(title="Assignment removed").exists())
