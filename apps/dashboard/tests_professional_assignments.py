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
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError), transaction.atomic():
            self.booking.assigned_members.add(self.other_member)
        with self.assertRaises(ValidationError), transaction.atomic():
            self.other_member.assigned_bookings.add(self.booking)
        # Deliberately simulate legacy corruption below the ORM guard.
        field = ClientSession._meta.get_field("assigned_members")
        field.remote_field.through.objects.create(**{
            field.m2m_field_name()+"_id": self.booking.pk,
            field.m2m_reverse_field_name()+"_id": self.other_member.pk})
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



    def reconcile(self, *, apply=False, **kwargs):
        from .assignment_reconciliation import reconcile_batch
        return reconcile_batch(since=timezone.now()-timedelta(hours=1),
            studio_id=self.studio.pk, apply=apply, **kwargs)

    def raw_assignment(self):
        field = ClientSession._meta.get_field("assigned_members")
        return field.remote_field.through.objects.create(**{
            field.m2m_field_name()+"_id": self.booking.pk,
            field.m2m_reverse_field_name()+"_id": self.member.pk})

    def test_reconcile_missing_assignment_and_removal(self):
        link = self.raw_assignment()
        self.assertEqual(self.reconcile()["state_changes"], 1)
        self.assertFalse(ProfessionalAssignmentEvent.objects.exists())
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 1)
        self.assertEqual(self.notices().count(), 1)
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 0)
        link.delete()
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 1)
        self.assertEqual(ProfessionalAssignmentEvent.objects.latest("pk").change, "removed")
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 0)

    def test_reconcile_bulk_status_change_without_updated_at(self):
        self.booking.assigned_members.add(self.member)
        ClientSession.objects.filter(pk=self.booking.pk).update(status=ClientSession.Status.COMPLETED)
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 1)
        self.assertEqual(ProfessionalAssignmentEvent.objects.latest("pk").change, "completed")
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 0)

    def test_reconcile_missing_channels_and_preserve_dismissal(self):
        from unittest.mock import patch
        ProfessionalNotificationPreference.objects.create(user=self.user, in_app=True, email=True)
        with patch("apps.dashboard.assignment_events.dispatch_event"):
            self.booking.assigned_members.add(self.member)
        self.assertFalse(self.notices().exists())
        self.assertFalse(self.deliveries().exists())
        result = self.reconcile()
        self.assertEqual((result["in_app"], result["email"]), (1, 1))
        self.assertFalse(self.notices().exists())
        result = self.reconcile(apply=True)
        self.assertEqual((result["in_app"], result["email"]), (1, 1))
        self.notices().delete()
        result = self.reconcile(apply=True)
        self.assertEqual((result["in_app"], result["email"]), (0, 0))
        self.assertFalse(self.notices().exists())
        self.assertEqual(self.deliveries().count(), 1)

    def test_reconcile_refuses_changed_recipient(self):
        from unittest.mock import patch
        ProfessionalNotificationPreference.objects.create(user=self.user, in_app=False, email=True)
        with patch("apps.dashboard.assignment_events.dispatch_event"):
            self.booking.assigned_members.add(self.member)
        self.user.email = "changed-recovery@example.com"
        self.user.save(update_fields=["email"])
        self.assertEqual(self.reconcile(apply=True)["email"], 0)
        self.assertFalse(self.deliveries().exists())

    def test_reconcile_never_repairs_revoked_member(self):
        self.raw_assignment()
        self.member.status = StudioMembership.Status.SUSPENDED
        self.member.save(update_fields=["status"])
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 0)
        self.assertFalse(ProfessionalAssignmentEvent.objects.exists())

    def test_reconcile_deleted_record_from_prior_evidence(self):
        from unittest.mock import patch
        editing = ScheduleConstraint.objects.create(studio=self.studio, kind=ScheduleConstraint.Kind.EDITING,
            title="Editing", starts_at=timezone.now(), ends_at=timezone.now()+timedelta(hours=1))
        editing.assigned_members.add(self.member)
        # Simulate a missed deletion event, not a truthy non-persisted mock event.
        editing_pk = editing.pk
        with patch("apps.dashboard.assignment_signals.publish_assignment", return_value=None) as publish:
            editing.delete()
        publish.assert_called_once()
        self.assertFalse(ScheduleConstraint.objects.filter(pk=editing_pk).exists())
        self.assertFalse(ProfessionalAssignmentEvent.objects.filter(
            record_kind="editing", record_id=editing_pk, change="deleted").exists())
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 1)
        self.assertEqual(ProfessionalAssignmentEvent.objects.latest("pk").change, "deleted")
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 0)


    def test_dirty_link_recovers_raw_assignment_to_old_record(self):
        from .models import AssignmentDirtyLink
        ClientSession.objects.filter(pk=self.booking.pk).update(updated_at=timezone.now()-timedelta(days=30))
        self.raw_assignment()
        self.assertTrue(AssignmentDirtyLink.objects.filter(record_id=self.booking.pk, membership_id=self.member.pk).exists())
        self.assertEqual(self.reconcile()["state_changes"], 1)
        self.assertFalse(self.notices().exists())
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 1)
        self.assertEqual(self.notices().count(), 1)
        self.assertEqual(self.reconcile(apply=True)["state_changes"], 0)

    def test_dirty_link_rollback_is_atomic(self):
        from .models import AssignmentDirtyLink
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.raw_assignment()
            raise RuntimeError("rollback")
        self.assertFalse(AssignmentDirtyLink.objects.exists())
        self.assertFalse(self.booking.assigned_members.exists())

    def test_scheduled_checkpoint_persists_and_respects_active_lease(self):
        from .assignment_reconciliation import run_scheduled_reconciliation
        from .models import AssignmentRecoveryCheckpoint
        since = timezone.now()-timedelta(hours=1)
        self.raw_assignment()
        first = run_scheduled_reconciliation(since=since, limit=1)
        checkpoint = AssignmentRecoveryCheckpoint.objects.get(key="professional-assignment")
        self.assertEqual(checkpoint.cursors, first["cursors"])
        self.assertIsNone(checkpoint.lease_until)
        checkpoint.lease_token = "other-worker"
        checkpoint.lease_until = timezone.now()+timedelta(minutes=5)
        checkpoint.save()
        self.assertTrue(run_scheduled_reconciliation(since=since, limit=1)["busy"])
        self.assertEqual(self.notices().count(), 1)


    def test_lease_exceeds_configured_hard_task_limit_and_fences_stale_worker(self):
        from django.test import override_settings
        from .assignment_reconciliation import lease_duration, fence_lease, ReconciliationLeaseLost
        from .models import AssignmentRecoveryCheckpoint
        now = timezone.now()
        with override_settings(CELERY_TASK_TIME_LIMIT=3600):
            self.assertGreater(lease_duration().total_seconds(), 3600)
        row = AssignmentRecoveryCheckpoint.objects.create(key="professional-assignment", cutover=now-timedelta(hours=1),
            lease_token="new-worker", lease_until=now+timedelta(minutes=5))
        with self.assertRaises(ReconciliationLeaseLost), transaction.atomic():
            fence_lease("old-worker")
        row.refresh_from_db()
        self.assertEqual(row.lease_token, "new-worker")

    def test_manual_repair_respects_scheduled_lease(self):
        from .assignment_reconciliation import run_coordinated_reconciliation
        from .models import AssignmentRecoveryCheckpoint
        now = timezone.now()
        self.raw_assignment()
        AssignmentRecoveryCheckpoint.objects.create(key="professional-assignment", cutover=now-timedelta(hours=1),
            lease_token="scheduled-worker", lease_until=now+timedelta(minutes=5))
        result = run_coordinated_reconciliation(since=now-timedelta(hours=1), studio_id=self.studio.pk)
        self.assertTrue(result["busy"])
        self.assertFalse(self.notices().exists())

    def test_recovery_health_records_failure_then_success(self):
        from unittest.mock import patch
        from .assignment_reconciliation import run_scheduled_reconciliation, recovery_health
        since = timezone.now()-timedelta(hours=1)
        self.raw_assignment()
        with patch("apps.dashboard.assignment_reconciliation.reconcile_batch", side_effect=RuntimeError("secret")):
            with self.assertRaises(RuntimeError):
                run_scheduled_reconciliation(since=since)
        report = recovery_health(since=since)
        self.assertEqual(report["last_error_type"], "RuntimeError")
        self.assertFalse(report["lease_active"])
        self.assertEqual(report["pending_links"], 1)
        run_scheduled_reconciliation(since=since)
        report = recovery_health(since=since)
        self.assertEqual(report["pending_links"], 0)
        self.assertIsNotNone(report["last_success_at"])
        self.assertEqual(report["last_error_type"], "")

    def test_assignments_uses_shared_shell_and_preserves_preferences(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "photographer_workspace/professional_base.html")
        self.assertContains(response, 'href="' + self.url + '" aria-current="page"')
        self.assertContains(response, 'name="action" value="save_preferences"')
        self.assertContains(response, 'name="in_app"')
        self.assertContains(response, 'name="email"')

    def test_assignment_table_search_status_and_pagination_are_scoped(self):
        self.booking.assigned_members.add(self.member)
        response = self.client.get(self.url, {"q": "private wedding", "kind": "bookings"})
        self.assertContains(response, "Private wedding")
        self.assertEqual(response.context["result_count"], 1)
        self.assertContains(response, "Quick view")
        self.assertContains(response, 'data-pro-preview')
        response = self.client.get(self.url, {"q": "not a match"})
        self.assertEqual(response.context["result_count"], 0)
        response = self.client.get(self.url, {"status": "not a status"})
        self.assertEqual(response.context["result_count"], 0)
        self.assertEqual(self.client.get(self.url, {"page": "bad"}).status_code, 200)

    def test_assignment_pagination_preserves_filters(self):
        self.booking.assigned_members.add(self.member)
        for index in range(16):
            booking = ClientSession.objects.create(
                photographer=self.studio, client=self.record, session_type="Portrait",
                event_title=f"Portfolio assignment {index}",
                starts_at=timezone.now() + timedelta(days=index + 5),
            )
            booking.assigned_members.add(self.member)
        response = self.client.get(self.url, {"q": "Portfolio assignment", "studio": str(self.studio.pk)})
        self.assertEqual(response.context["result_count"], 16)
        self.assertEqual(len(response.context["rows"]), 15)
        self.assertTrue(response.context["page"].has_next())
        response = self.client.get(self.url, {"q": "Portfolio assignment", "studio": str(self.studio.pk), "page": 2})
        self.assertEqual(response.context["result_count"], 16)
        self.assertEqual(len(response.context["rows"]), 1)
        self.assertContains(response, "Page 2 of 2")
