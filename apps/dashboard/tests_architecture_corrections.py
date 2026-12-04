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
