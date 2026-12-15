"""Cross-period reservation, replay identity and read-only reconciliation acceptance."""
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.ai_engine.models import AIJob
from apps.billing.ai_usage import (AIUsageLimitExceeded, AIUsageReservationError, get_usage_balance,
    reserve_ai_usage, settle_ai_usage, release_ai_usage, reverse_ai_usage)
from apps.billing.models import AIOperation, AIUsageAccount, AIUsagePeriod, AIUsageTransaction
from apps.galleries.models import Gallery
from .data_projection import read_ai_balance


class CreditGovernanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="iw10c-admin@example.invalid", password="test-password")
        cls.owner = User.objects.create_user(email="iw10c-owner@example.invalid", password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.profile = PhotographerProfile.objects.create(user=cls.owner, slug="iw10c-studio")
        cls.other_user = User.objects.create_user(email="iw10c-other@example.invalid", password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.other = PhotographerProfile.objects.create(user=cls.other_user, slug="iw10c-other")
        cls.operation = AIOperation.objects.create(code="iw10c-test", name="Test processing")
        cls.account = AIUsageAccount.objects.create(photographer=cls.profile, purchased_balance=20)
        cls.url = reverse("internal_ops:ai_operations")

    def reserve(self, key, units, **kwargs):
        return reserve_ai_usage(self.profile, self.operation.code, units=units, idempotency_key=key, **kwargs)

    def test_cross_month_purchased_reservations(self):
        now = timezone.now()
        earlier = now-timedelta(days=40)
        first = self.reserve("old-reserve", 115, moment=earlier)
        self.assertEqual(first.purchased_units, 15)
        with self.assertRaises(AIUsageLimitExceeded):
            self.reserve("over-reserve", 106, moment=now)
        balance = get_usage_balance(self.profile, moment=now)
        self.assertEqual((balance.purchased_reserved, balance.purchased_available), (15, 5))
        projected = read_ai_balance(self.profile.pk)
        self.assertEqual((projected["purchased_reserved"], projected["purchased_available"]), (15, 5))
        second = self.reserve("current-reserve", 105, moment=now)
        settle_ai_usage(first, idempotency_key="old-settle", actual_units=110)
        balance = get_usage_balance(self.profile)
        self.assertEqual((balance.purchased_balance, balance.purchased_reserved, balance.purchased_available), (10, 5, 5))
        release_ai_usage(second, idempotency_key="current-release")
        self.assertEqual(get_usage_balance(self.profile).purchased_available, 10)

    def test_idempotency_mismatch_rejected(self):
        first = self.reserve("same", 5, source_reference="safe-source")
        self.assertEqual(self.reserve("same", 5, source_reference="safe-source").pk, first.pk)
        for profile, units, source in ((self.other,5,"safe-source"), (self.profile,6,"safe-source"), (self.profile,5,"changed")):
            with self.assertRaises(AIUsageReservationError):
                reserve_ai_usage(profile, self.operation.code, units=units, idempotency_key="same", source_reference=source)
        second = self.reserve("second", 5)
        settled = settle_ai_usage(first, idempotency_key="settle", actual_units=2)
        self.assertEqual(settle_ai_usage(first, idempotency_key="settle", actual_units=2).pk, settled.pk)
        for parent, amount in ((second,2),(first,3)):
            with self.assertRaises(AIUsageReservationError):
                settle_ai_usage(parent, idempotency_key="settle", actual_units=amount)
        with self.assertRaises(AIUsageReservationError):
            release_ai_usage(first, idempotency_key="settle")
        reverse_ai_usage(settled, idempotency_key="reverse")
        with self.assertRaises(AIUsageReservationError):
            reverse_ai_usage(settled, idempotency_key="reverse-again")

    def test_requeue_releases_previous_attempt(self):
        gallery = Gallery.objects.create(photographer=self.profile, name="Credit lifecycle", slug="iw10c-gallery", image_count=5)
        job = AIJob.objects.create(photographer=self.profile, gallery=gallery, task_type=AIJob.TaskType.BLUR_DETECTION)
        job.status = "running"
        job.save(update_fields=["status"])
        job.status = "queued"
        job.save(update_fields=["status"])
        self.assertIsNone(job.usage_reservation_id)
        self.assertEqual(get_usage_balance(self.profile).included_reserved, 0)
        job.status = "running"
        job.save(update_fields=["status"])
        self.assertEqual(get_usage_balance(self.profile).included_reserved, 5)

    def test_reconciliation_displays_mismatch_without_repair(self):
        AIUsageTransaction.objects.create(account=self.account, kind="purchase_grant", purchased_units=20,
            idempotency_key="opening-grant")
        first = self.reserve("first", 105)
        settle_ai_usage(first, idempotency_key="settle-first")
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url, {"section":"reconciliation","workspace":self.profile.pk}).status_code,403)
        self.client.force_login(self.admin)
        params = {"section":"reconciliation","workspace":self.profile.pk}
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.context["reconcile_account"]["difference"],0)
        self.assertEqual(response.context["reconcile_periods"][0]["status"],"Matches")
        AIUsagePeriod.objects.filter(pk=first.period_id).update(included_reserved=3)
        response = self.client.get(self.url, params)
        self.assertContains(response,"Review — mismatch")
        self.assertEqual(AIUsagePeriod.objects.get(pk=first.period_id).included_reserved,3)
        AIUsageTransaction.objects.create(account=self.account, kind="adjustment", purchased_units=1, idempotency_key="legacy")
        self.assertIsNone(self.client.get(self.url, params).context["reconcile_account"]["expected"])

    def test_filtered_ledger_and_unknown_account_are_read_only(self):
        self.reserve("private-key", 5, source_reference="PRIVATE-REFERENCE-IW10C")
        self.client.force_login(self.admin)
        response = self.client.get(self.url, {"section":"ledger","kind":"reserve","days":"7"})
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.context["recent_transactions"]),1)
        self.assertNotContains(response,"PRIVATE-REFERENCE-IW10C")
        self.assertNotContains(response,"private-key")
        before = AIUsageAccount.objects.count()
        response = self.client.get(self.url, {"section":"reconciliation","workspace":self.other.pk})
        self.assertContains(response,"Balance unavailable")
        self.assertEqual(AIUsageAccount.objects.count(),before)
        self.assertEqual(self.client.get(self.url, {"section":"ledger","days":"999"}).status_code,404)

    def test_invalid_links_and_over_resolution_are_not_certified(self):
        first = self.reserve("bad-reserve", 5)
        AIUsageTransaction.objects.create(account=self.account, period=first.period, operation=self.operation,
            kind="release", included_units=6, related_transaction=first, idempotency_key="bad-release")
        with self.assertRaises(AIUsageReservationError):
            settle_ai_usage(first, idempotency_key="bad-settle")
        self.client.force_login(self.admin)
        response = self.client.get(self.url, {"section":"reconciliation","workspace":self.profile.pk})
        self.assertEqual(response.context["overresolved"],1)
        self.assertIsNone(response.context["reconcile_account"]["expected"])
        other = AIUsageAccount.objects.create(photographer=self.other)
        AIUsageTransaction.objects.create(account=self.account, period=first.period, operation=self.operation,
            kind="release", included_units=1, related_transaction=first, idempotency_key="bad-link")
        AIUsageTransaction.objects.create(account=other, period=first.period, operation=self.operation,
            kind="release", included_units=1, related_transaction=first, idempotency_key="foreign-link")
        response = self.client.get(self.url, {"section":"reconciliation","workspace":self.other.pk})
        self.assertEqual(response.context["reconcile_account"]["invalid_links"],1)
        self.assertIsNone(response.context["reconcile_account"]["expected"])

    def test_cancelled_retry_does_not_release_twice(self):
        gallery = Gallery.objects.create(photographer=self.profile, name="Retry lifecycle", slug="iw10c-retry", image_count=5)
        job = AIJob.objects.create(photographer=self.profile, gallery=gallery, task_type=AIJob.TaskType.BLUR_DETECTION)
        for status in ("running","failed","queued","cancelled"):
            job.status = status
            job.save(update_fields=["status"])
        self.assertEqual(get_usage_balance(self.profile).included_reserved,0)
        self.assertEqual(AIUsageTransaction.objects.filter(account=self.account,kind="release").count(),1)

    def test_premium_credit_directory_keeps_cross_period_evidence(self):
        self.reserve("premium-older",115,moment=timezone.now()-timedelta(days=40))
        get_usage_balance(self.profile)
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"section":"balances","q":str(self.profile.pk)})
        self.assertEqual(response.status_code,200)
        self.assertContains(response,"Included remaining")
        self.assertContains(response,"Purchased available")
        self.assertContains(response,"15 held across periods")
        self.assertContains(response,"Allowance and ledger details")
        self.assertContains(response,"Included held")
        self.assertContains(response,"Purchased balance")
        self.assertEqual(read_ai_balance(self.profile.pk)["purchased_available"],5)

    def test_credit_directory_does_not_provision_missing_periods(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.client.force_login(self.admin)
        before=(AIUsageAccount.objects.count(), AIUsagePeriod.objects.count(), AIUsageTransaction.objects.count())
        with CaptureQueriesContext(connection) as captured:
            response=self.client.get(self.url,{"section":"balances","q":str(self.other.pk)})
        self.assertEqual(response.status_code,200)
        self.assertLessEqual(len(captured),25)
        self.assertContains(response,"Current period unavailable")
        self.assertContains(response,"View credit details")
        self.assertContains(response,"Balance unavailable")
        self.assertNotContains(response,'role="meter"')
        self.assertNotContains(response,self.other_user.email)
        self.assertEqual(before,(AIUsageAccount.objects.count(), AIUsagePeriod.objects.count(), AIUsageTransaction.objects.count()))
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url,{"section":"balances"}).status_code,403)

    def test_credit_directory_displays_numeric_utilization_and_preserves_held_units(self):
        reservation=self.reserve("premium-current",30)
        settle_ai_usage(reservation,idempotency_key="premium-settle",actual_units=20)
        self.reserve("premium-hold",10)
        self.reserve("premium-old-hold",115,moment=timezone.now()-timedelta(days=40))
        self.client.force_login(self.admin)
        before=read_ai_balance(self.profile.pk)
        response=self.client.get(self.url,{"section":"balances","q":str(self.profile.pk)})
        row=next(row for row in response.context["workspace_rows"] if row["workspace_id"]==self.profile.pk)
        self.assertEqual(row["credit_display"]["percent"],20)
        self.assertEqual(row["credit_display"]["bar_percent"],20)
        self.assertEqual(row["ai"]["included_remaining"],70)
        self.assertEqual(row["ai"]["purchased_available"],5)
        self.assertContains(response,"20 of 100 credits consumed")
        self.assertContains(response,"10 included held")
        self.assertContains(response,"15 held across periods")
        self.assertContains(response,f'id="cm-drawer-{self.profile.pk}"')
        self.assertContains(response,"Reconcile workspace")
        self.assertContains(response,"Filter credit ledger")
        self.assertEqual(read_ai_balance(self.profile.pk),before)

    def test_credit_presentation_never_invents_percentage_or_clamps_reported_overage(self):
        from .ai_credit_presentation import credit_presentation
        for kind,allowance,consumed,held,percent,bar,overhang in (
            ("numeric",100,135,0,135,100,True),
            ("numeric",100,90,20,90,90,True),
            ("numeric",100,0,0,0,0,False),
            ("numeric",0,0,0,None,None,False),
            ("numeric",0,1,0,None,None,True),
            ("unlimited",None,20,0,None,None,False),
            ("custom",None,20,0,None,None,False),
        ):
            with self.subTest(kind=kind,allowance=allowance,consumed=consumed,held=held):
                row={"ai":{"allowance_limit_type":kind,"included_allowance":allowance,
                           "included_consumed":consumed,"included_reserved":held}}
                self.assertEqual(credit_presentation(row)["credit_display"],
                    {"percent":percent,"bar_percent":bar,"included_overhang":overhang})
        self.assertIsNone(credit_presentation({"ai":None})["credit_display"]["percent"])
