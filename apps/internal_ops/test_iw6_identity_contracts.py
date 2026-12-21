"""IW6.3.1: pin authoritative existing identity and IW5 population contracts."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.clients.models import Client, Lead
from apps.dashboard.models import StudioMembership
from .customer_views import _customer_queryset
from .intelligence_customers import _customer_readings


class CustomerIdentitySourceContracts(TestCase):
    @classmethod
    def setUpTestData(cls):
        def account(label, **kwargs):
            return User.objects.create_user(email=f"iw631-{label}@example.invalid",
                                            password="test-only", **kwargs)
        cls.client_user = account("client", primary_role=User.PrimaryRole.PHOTOGRAPHER,
                                  account_status=User.AccountStatus.ACTIVE)
        cls.owner = account("owner", primary_role=User.PrimaryRole.CLIENT,
                            account_status=User.AccountStatus.ACTIVE)
        cls.dual = account("dual", account_status=User.AccountStatus.SUSPENDED, is_active=False)
        cls.member = account("member", account_status=User.AccountStatus.ACTIVE)
        cls.bare = account("bare", account_status=User.AccountStatus.ACTIVE)
        cls.crm_only = account("crm", account_status=User.AccountStatus.ACTIVE)
        ClientProfile.objects.create(user=cls.client_user)
        ClientProfile.objects.create(user=cls.dual)
        cls.studio = PhotographerProfile.objects.create(user=cls.owner, slug="iw631-owner")
        cls.other_studio = PhotographerProfile.objects.create(user=cls.dual, slug="iw631-dual")
        for studio in (cls.studio, cls.other_studio):
            StudioMembership.objects.create(studio=studio, user=cls.member,
                                            status=StudioMembership.Status.ACTIVE)
            Client.objects.create(photographer=studio, user=cls.crm_only,
                                  first_name="Synthetic", email=cls.crm_only.email)
        StudioMembership.objects.create(studio=cls.other_studio, user=cls.owner,
                                        status=StudioMembership.Status.ACTIVE)
        StudioMembership.objects.create(studio=cls.studio, invitation_email=cls.bare.email,
                                        status=StudioMembership.Status.INVITED)
        Lead.objects.create(photographer=cls.studio, first_name="Synthetic", email=cls.bare.email)

    def test_user_uuid_is_stable_when_email_changes(self):
        original = self.owner.pk
        self.assertIsInstance(original, UUID)
        self.owner.email = "iw631-owner-updated@example.invalid"
        self.owner.save(update_fields=["email"])
        self.studio.refresh_from_db()
        self.assertEqual(self.owner.pk, original)
        self.assertEqual(self.studio.user_id, original)
        self.assertTrue(_customer_queryset().filter(pk=original).exists())

    def test_legacy_population_is_distinct_and_profile_based(self):
        expected = {self.client_user.pk, self.owner.pk, self.dual.pk}
        actual = list(_customer_queryset().values_list("pk", flat=True))
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))
        self.assertEqual(_customer_queryset().filter(client_profile__isnull=False).count(), 2)
        self.assertEqual(_customer_queryset().filter(photographer_profile__isnull=False).count(), 2)

    def test_membership_and_crm_are_separate_relationship_grains(self):
        self.assertEqual(StudioMembership.objects.filter(user=self.member).count(), 2)
        self.assertEqual(Client.objects.filter(user=self.crm_only).count(), 2)
        self.assertFalse(_customer_queryset().filter(pk__in=[self.member.pk, self.crm_only.pk, self.bare.pk]).exists())
        self.assertTrue(StudioMembership.objects.filter(user__isnull=True, invitation_email=self.bare.email).exists())
        self.assertTrue(_customer_queryset().filter(pk=self.owner.pk).exists())

    def test_role_and_account_state_do_not_define_legacy_identity(self):
        self.assertEqual(self.client_user.primary_role, User.PrimaryRole.PHOTOGRAPHER)
        self.assertFalse(self.client_user.has_photographer_profile)
        self.assertEqual(self.owner.primary_role, User.PrimaryRole.CLIENT)
        self.assertTrue(self.owner.has_photographer_profile)
        self.assertFalse(self.dual.can_login)
        self.assertTrue(_customer_queryset().filter(pk=self.dual.pk).exists())

    def test_iw5_population_metric_semantics_are_preserved(self):
        now = timezone.now()
        period = SimpleNamespace(start=now-timedelta(days=1), end=now+timedelta(days=1))
        readings = {reading.key: reading.value for reading in _customer_readings(period)}
        self.assertEqual(readings["customer.registered"], 3)
        self.assertEqual(readings["customer.enabled"], 2)
        self.assertEqual(readings["customer.clients"], 2)
        self.assertEqual(readings["customer.photographers"], 2)
        self.assertEqual(readings["customer.overlap"], 1)
        self.assertEqual(readings["customer.registrations"], 3)
        self.assertEqual(readings["customer.new_clients"], 2)
        self.assertEqual(readings["customer.new_photographers"], 2)
