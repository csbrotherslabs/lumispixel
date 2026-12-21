from datetime import datetime, time, timedelta, timezone as utc
from types import SimpleNamespace

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.clients.contracts import sign_contract_as_photographer, send_contract_for_review
from apps.clients.models import Client, ClientSession, Contract
from apps.galleries.models import Gallery
from .access import access_for, scope_assigned
from .models import PersonalAvailability, PersonalScheduleBlock, StudioMembership
from .personal_availability import capacity_inputs, external_busy
from .scheduling import parse_local_datetime
from .studio_urls import studio_url


class ArchitectureCorrectionTests(TestCase):
    def setUp(self):
        self.owner = self.account("architecture-owner@example.com")
        self.person = self.account("architecture-person@example.com")
        self.foreign = self.account("architecture-foreign@example.com")
        self.studio = PhotographerProfile.objects.create(user=self.owner, business_name="Studio A", onboarding_completed=True)
        self.other = PhotographerProfile.objects.create(user=self.foreign, business_name="Studio B", onboarding_completed=True)
        self.member = StudioMembership.objects.create(studio=self.studio, user=self.person,
            status=StudioMembership.Status.ACTIVE, role=StudioMembership.Role.PHOTOGRAPHER)
        self.client_record = Client.objects.create(photographer=self.studio, first_name="Private client")
        self.booking = ClientSession.objects.create(photographer=self.studio, client=self.client_record,
            session_type="Portrait", starts_at=timezone.now()+timedelta(days=2))
        self.booking.assigned_members.add(self.member)
        self.contract = Contract.objects.create(photographer=self.studio, client=self.client_record, booking=self.booking,
            title="Confidential agreement", content="Private payment terms")

    def account(self, email):
        return User.objects.create_user(email=email, account_status=User.AccountStatus.ACTIVE, email_verified=True)

    def test_contract_view_and_signature_authority(self):
        self.client.force_login(self.person)
        for route in ("contract_detail", "contract_preview", "signed_contract_pdf_download"):
            url = studio_url(self.studio, "photographer_workspace:" + route, kwargs={"pk": self.contract.pk})
            self.assertEqual(self.client.get(url).status_code, 403)
        with self.assertRaises(PermissionDenied):
            sign_contract_as_photographer(contract=self.contract, actor=self.person, signer_name="Person",
                signature_value="Person", consent_accepted=True)
        with self.assertRaises(PermissionDenied):
            send_contract_for_review(contract=self.contract, actor=self.person, build_absolute_uri=lambda path: path)

    def test_account_eligibility_is_enforced_at_resolver(self):
        self.person.email_verified = False
        self.person.save(update_fields=["email_verified"])
        with self.assertRaises(PermissionDenied):
            access_for(self.person, studio=self.studio)
        self.person.email_verified = True
        self.person.required_password_reset = True
        self.person.save(update_fields=["email_verified", "required_password_reset"])
        with self.assertRaises(PermissionDenied):
            access_for(self.person, studio=self.studio)

    def test_inconsistent_booking_and_gallery_relationships_fail_closed(self):
        foreign_client = Client.objects.create(photographer=self.other, first_name="Foreign client")
        corrupt = ClientSession.objects.create(photographer=self.studio, client=foreign_client,
            session_type="Portrait", starts_at=timezone.now()+timedelta(days=3))
        gallery = Gallery.objects.create(photographer=self.studio, client=foreign_client, name="Corrupt", slug="corrupt")
        access = access_for(self.owner, studio=self.studio)
        self.assertFalse(scope_assigned(ClientSession.objects.all(), access).filter(pk=corrupt.pk).exists())
        self.assertFalse(scope_assigned(Gallery.objects.all(), access).filter(pk=gallery.pk).exists())

    def test_studio_wall_times_reject_dst_gap_and_fold(self):
        studio = SimpleNamespace(timezone="America/Chicago")
        for date_value, time_value in (("2026-03-08", "02:30"), ("2026-11-01", "01:30")):
            with self.subTest(date=date_value), self.assertRaises(ValueError):
                parse_local_datetime(studio, date_value, time_value)
        self.assertEqual(parse_local_datetime(studio, "2030-06-03", "10:00"),
                         datetime(2030, 6, 3, 15, tzinfo=utc.utc))

    def test_capacity_and_booking_check_share_private_restrictions(self):
        start = datetime(2030, 6, 3, 14, tzinfo=utc.utc)
        end = start + timedelta(hours=8)
        PersonalAvailability.objects.create(user=self.person, timezone_name="UTC",
            working_days=["mon"], working_hours_start=time(15), working_hours_end=time(21))
        PersonalScheduleBlock.objects.create(user=self.person, kind="blocked", title="Confidential reason",
            starts_at=start+timedelta(hours=2), ends_at=start+timedelta(hours=3))
        windows, blocks = capacity_inputs(self.person.pk, start, end, studio_id=self.studio.pk, windows=[(start, end)])
        self.assertEqual(windows, [(start+timedelta(hours=1), end-timedelta(hours=1))])
        self.assertEqual(blocks, [(start+timedelta(hours=2), start+timedelta(hours=3))])
        self.assertTrue(external_busy({self.person.pk}, start+timedelta(hours=2), start+timedelta(hours=3), studio_id=self.studio.pk))
        self.assertFalse(external_busy({self.person.pk}, start+timedelta(hours=3), start+timedelta(hours=4), studio_id=self.studio.pk))

    def test_explicit_financial_role_is_opt_in_and_owner_privileges_stay_denied(self):
        from .models import StudioRole, StudioRolePermission
        from .route_permissions import require_route
        role = StudioRole.objects.create(studio=self.studio, name="Accountant", code="custom-accountant")
        for permission in ("financials", "financials.view", "assign_owner", "ownership_transfer"):
            StudioRolePermission.objects.create(role=role, permission=permission, scope="all")
        self.member.access_role = role
        self.member.save(update_fields=["access_role"])
        self.assertFalse(access_for(self.person, studio=self.studio).allows_view("financials"))
        role.explicit_authorization = True
        role.save(update_fields=["explicit_authorization"])
        access = access_for(self.person, studio=self.studio)
        self.assertTrue(access.allows_view("financials"))
        self.assertFalse(access.allows_action("financials.update"))
        self.assertFalse(access.allows("assign_owner"))
        self.assertFalse(access.allows("ownership_transfer"))
        require_route(access, "invoice_view", "GET")
        for name, method in (("invoice_edit", "POST"), ("contract_preview", "GET"), ("team_roles", "POST")):
            with self.assertRaises(PermissionDenied):
                require_route(access, name, method)

    def test_explicit_role_uses_module_scope_instead_of_legacy_role(self):
        from .models import StudioRole, StudioRolePermission
        unassigned = ClientSession.objects.create(photographer=self.studio, client=self.client_record,
            session_type="Other booking", starts_at=timezone.now()+timedelta(days=5))
        role = StudioRole.objects.create(studio=self.studio, code="custom-operations", name="Operations", explicit_authorization=True)
        for permission, scope in (("bookings", "all"), ("bookings.view", "all"), ("galleries", "assigned"), ("galleries.view", "assigned")):
            StudioRolePermission.objects.create(role=role, permission=permission, scope=scope)
        self.member.access_role = role
        self.member.save(update_fields=["access_role"])
        access = access_for(self.person, studio=self.studio)
        self.assertTrue(scope_assigned(ClientSession.objects.all(), access).filter(pk=unassigned.pk).exists())
        gallery = Gallery.objects.create(photographer=self.studio, name="Unassigned gallery", slug="unassigned-gallery")
        self.assertFalse(scope_assigned(Gallery.objects.all(), access).filter(pk=gallery.pk).exists())
        gallery.assigned_members.add(self.member)
        self.assertTrue(scope_assigned(Gallery.objects.all(), access).filter(pk=gallery.pk).exists())

    def test_relational_integrity_filters_corrupt_invoices_and_reports_ids(self):
        from apps.clients.models import ClientInvoice
        from .tenant_integrity import audit_integrity
        foreign_client = Client.objects.create(photographer=self.other, first_name="Foreign")
        invalid = ClientInvoice.objects.create(photographer=self.studio, client=foreign_client, total=20)
        valid = ClientInvoice.objects.create(photographer=self.studio, client=self.client_record, booking=self.booking, total=30)
        self.assertEqual(list(ClientInvoice.objects.for_photographer(self.studio).values_list("pk", flat=True)), [valid.pk])
        findings = {row["model"]: row for row in audit_integrity()}
        self.assertIn(invalid.pk, findings["clients.clientinvoice"]["sample_ids"])

    def test_booking_confirmation_rechecks_current_availability(self):
        from django.core.exceptions import ValidationError
        from django.db import transaction
        from .schedule_mutations import confirm_reserved_session
        PersonalScheduleBlock.objects.create(user=self.person, kind="blocked", title="Private",
            starts_at=self.booking.starts_at, ends_at=self.booking.starts_at+timedelta(hours=3))
        with self.assertRaises(ValidationError), transaction.atomic():
            confirm_reserved_session(self.booking)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, ClientSession.Status.TENTATIVE)
        PersonalScheduleBlock.objects.filter(user=self.person).delete()
        with transaction.atomic():
            confirm_reserved_session(self.booking)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, ClientSession.Status.CONFIRMED)

    def test_public_request_respects_existing_owner_reservation(self):
        from unittest.mock import patch
        from .scheduling import studio_timezone
        busy = ClientSession.objects.create(photographer=self.studio, client=self.client_record,
            session_type="Portrait", starts_at=timezone.now()+timedelta(days=8), duration_minutes=120)
        self.client.force_login(self.foreign)
        website = SimpleNamespace(photographer_profile=self.studio, theme_content={
            "_published_website": {"specialties": ["Portrait"], "brand": "Studio A"}})
        starts = busy.starts_at.astimezone(studio_timezone(self.studio)).strftime("%Y-%m-%dT%H:%M")
        payload = {"session_type": "Portrait", "duration_minutes": "60", "location": "Park",
            "description": "Portrait session", "first_name": "Customer", "last_name": "Test",
            "email": self.foreign.email, "contact_method": "email", "acknowledge": "on", "starts_at": starts}
        count = ClientSession.objects.filter(photographer=self.studio).count()
        with patch("apps.marketplace.verified_reviews.published_website", return_value=website):
            response = self.client.post(reverse("public-photographer-booking", kwargs={"slug": "studio-a"}), payload)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(ClientSession.objects.filter(photographer=self.studio).count(), count)


    def test_booking_edit_without_finance_permission_redacts_response(self):
        from .scheduling import studio_timezone
        self.client_record.assigned_members.add(self.member)
        ClientSession.objects.filter(pk=self.booking.pk).update(booking_value=98765, deposit_amount=123)
        self.client.force_login(self.person)
        start = self.booking.starts_at.astimezone(studio_timezone(self.studio)).replace(second=0, microsecond=0)
        end = start + timedelta(hours=1)
        response = self.client.post(studio_url(self.studio, "photographer_workspace:bookings"), {
            "action": "edit_booking", "booking_id": self.booking.pk, "client": self.client_record.pk,
            "session_type": "Portrait", "start_date": start.date().isoformat(), "start_time": start.strftime("%H:%M"),
            "end_date": end.date().isoformat(), "end_time": end.strftime("%H:%M"),
            "booking_status": "tentative", "location": "Studio", "team": [self.member.pk],
        })
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIsNone(response.json()["payment_terms"])
        self.assertNotIn(b"98765", response.content)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.booking_value, 98765)

    def test_gallery_read_only_does_not_initialize_configuration(self):
        from apps.galleries.models import GalleryPermission, GallerySettings, GalleryStore
        from .models import StudioRole, StudioRolePermission
        gallery = Gallery.objects.create(photographer=self.studio, name="Read only")
        gallery.assigned_members.add(self.member)
        role = StudioRole.objects.create(studio=self.studio, name="Read only", code="read-only", explicit_authorization=True)
        for permission in ("galleries", "galleries.view"):
            StudioRolePermission.objects.create(role=role, permission=permission, scope="assigned")
        self.member.access_role = role
        self.member.save(update_fields=["access_role"])
        models = (GalleryPermission, GallerySettings, GalleryStore)
        for model in models:
            model.objects.filter(gallery=gallery).delete()
        self.client.force_login(self.person)
        url = studio_url(self.studio, "photographer_workspace:gallery_workspace", kwargs={"pk": gallery.pk})
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url, {"tab": "store"}).status_code, 403)
        self.assertEqual(self.client.post(url, {"action": "toggle_store"}).status_code, 403)
        for model in models:
            self.assertFalse(model.objects.filter(gallery=gallery).exists())

    def test_calendar_reschedule_respects_issued_agreement(self):
        self.contract.status = Contract.Status.SENT
        self.contract.save(update_fields=["status"])
        self.client.force_login(self.owner)
        original = self.booking.starts_at
        url = studio_url(self.studio, "photographer_workspace:reschedule_session", kwargs={"pk": self.booking.pk})
        response = self.client.post(url, data={"starts_at": (original+timedelta(days=3)).isoformat(),
            "duration_minutes": 60, "preview": False}, content_type="application/json")
        self.assertEqual(response.status_code, 409)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.starts_at, original)

    def test_order_photo_link_is_guarded_and_corruption_is_hidden(self):
        from django.core.exceptions import ValidationError
        from django.db import transaction
        from apps.galleries.models import GalleryStore, GalleryOrder, GalleryOrderItem, GalleryPhoto
        from .tenant_integrity import audit_integrity
        gallery = Gallery.objects.create(photographer=self.studio, name="Orders")
        foreign_gallery = Gallery.objects.create(photographer=self.other, name="Foreign")
        photo = GalleryPhoto.objects.create(gallery=foreign_gallery, photographer=self.other,
            original_name="private-foreign-photo.jpg", file=f"galleries/{self.other.pk}/{foreign_gallery.pk}/originals/private.jpg")
        store = GalleryStore.objects.create(gallery=gallery, photographer=self.studio)
        order = GalleryOrder.objects.create(gallery=gallery, photographer=self.studio, store=store,
            order_number="SEC-1", customer_name="Client", customer_email="client@example.test")
        item = GalleryOrderItem.objects.create(order=order, product_name="Print", unit_price=1, line_total=1)
        with self.assertRaises(ValidationError), transaction.atomic():
            item.selected_photos.add(photo)
        field = GalleryOrderItem._meta.get_field("selected_photos")
        link = field.remote_field.through.objects.create(**{
            field.m2m_field_name()+"_id": item.pk, field.m2m_reverse_field_name()+"_id": photo.pk})
        findings = {row["model"]: row for row in audit_integrity()}
        self.assertIn(link.pk, findings[field.remote_field.through._meta.label_lower]["sample_ids"])
        self.client.force_login(self.owner)
        url = studio_url(self.studio, "photographer_workspace:gallery_order_detail", kwargs={"pk": order.pk})
        self.assertNotContains(self.client.get(url), photo.original_name)
