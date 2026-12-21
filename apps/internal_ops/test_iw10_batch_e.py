"""Exact reviewed monthly evidence, allocation and authorization acceptance."""
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import PhotographerProfile
from .models import InfrastructureCostRecord, InfrastructureRateCard, InfrastructureAllocationRun, InfrastructureCostAllocation
from .infrastructure_accounting import import_rate, import_cost, allocate_cost


class InfrastructureEconomicsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_superuser(email="iw10e-admin@example.invalid",password="test-password")
        cls.owner=User.objects.create_user(email="iw10e-owner@example.invalid",password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.workspace=PhotographerProfile.objects.create(user=cls.owner,slug="iw10e-studio")
        cls.period=(timezone.now().date().replace(day=1)-timedelta(days=1)).strftime("%Y-%m")
        cls.url=reverse("internal_ops:infrastructure_economics")

    def evidence(self,**changes):
        return {"provider":"backblaze","service":"storage","currency":"USD","period":self.period,
            "evidence_reference":"PRIVATE-REFERENCE-IW10E","attested":True,**changes}

    def actual(self,**changes):
        return import_cost(self.admin,self.evidence(**{"provenance":"provider_reported","amount":"10.123456","quantity":"5","unit":"gb_month",**changes}))

    def test_exact_estimate_and_reported_evidence_remain_separate(self):
        actual=self.actual()
        rate=import_rate(self.admin,self.evidence(unit="gb_month",unit_rate="0.12345678"))
        estimate=import_cost(self.admin,self.evidence(provenance="estimated",quantity="10",unit="gb_month"))
        self.assertEqual(estimate.amount,Decimal("1.234568"))
        self.assertEqual(estimate.rate_card_id,rate.pk)
        self.assertEqual(self.actual().pk,actual.pk)
        import_cost(self.admin,self.evidence(provenance="provider_reported",currency="EUR",amount="0"))
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"period":self.period})
        self.assertEqual(response.status_code,200)
        rows={r["currency"]:r for r in response.context["currency_totals"]}
        self.assertEqual(rows["USD"]["actual"],"USD 10.123456")
        self.assertEqual(rows["USD"]["estimated"],"USD 1.234568")
        self.assertEqual(rows["EUR"]["actual"],"EUR 0")
        self.assertEqual(rows["EUR"]["estimated"],"Unavailable")
        self.assertNotContains(response,"PRIVATE-REFERENCE-IW10E")
        response=self.client.get(self.url,{"section":"units","period":self.period,"provenance":"provider_reported","currency":"USD"})
        self.assertContains(response,"USD 2.024691")

    def test_bad_evidence_and_conflicting_replay_rejected(self):
        self.actual()
        for changes in ({"amount":"11"},{"attested":False},{"amount":-1},{"amount":1.23},
                        {"period":timezone.now().strftime("%Y-%m")},{"unit":"requests"},{"currency":"usd"},{"extra":"raw data"}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.actual(**changes)
        with self.assertRaises(ValidationError):
            import_cost(self.admin,self.evidence(provenance="estimated",quantity="10",unit="gb_month"))
        self.assertEqual(InfrastructureCostRecord.objects.count(),1)
        self.assertFalse(InfrastructureRateCard.objects.exists())

    def test_weighted_allocation_keeps_uncovered_cost_and_rounding(self):
        cost=self.actual()
        row=self.evidence(policy="weighted",unit="byte_days",total_weight="3",
            shares=[{"workspace_id":self.workspace.pk,"weight":"1"}])
        run=allocate_cost(self.admin,row)
        self.assertEqual(run.allocated_amount,Decimal("3.374485"))
        self.assertEqual(run.unallocated_amount,Decimal("6.748971"))
        self.assertEqual(run.allocated_amount+run.unallocated_amount,cost.amount)
        self.assertEqual(allocate_cost(self.admin,row).pk,run.pk)
        with self.assertRaises(ValidationError):
            allocate_cost(self.admin,{**row,"total_weight":"4"})
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"section":"allocations","workspace":self.workspace.pk})
        self.assertEqual(response.context["allocation_totals"][0]["difference"],"USD 0")
        self.assertEqual(response.context["allocation_totals"][0]["share_difference"],"USD 0")
        self.assertEqual(response.context["workspace_totals"][0]["display"],"USD 3.374485")
        self.assertEqual(InfrastructureCostAllocation.objects.count(),1)

    def test_direct_policy_and_missing_pool_or_excess_weights(self):
        self.actual()
        row=self.evidence(policy="direct",unit="workspace",total_weight="1",
            shares=[{"workspace_id":self.workspace.pk,"weight":"1"}])
        for changes in ({"total_weight":"0.5"},{"total_weight":"2"},{"currency":"EUR"},{"shares":[{"workspace_id":999999,"weight":"1"}]}):
            with self.assertRaises(ValidationError):
                allocate_cost(self.admin,{**row,**changes})
        run=allocate_cost(self.admin,row)
        self.assertEqual(run.unallocated_amount,0)
        self.assertEqual(run.allocated_amount,Decimal("10.123456"))

    def test_read_only_authorization_and_unavailable_state(self):
        with self.assertRaises(PermissionDenied):
            import_rate(self.owner,self.evidence(unit="gb_month",unit_rate="1"))
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.client.force_login(self.admin)
        for section in ("overview","costs","rates","allocations","units","evidence"):
            self.assertEqual(self.client.get(self.url,{"section":section}).status_code,200)
        self.assertContains(self.client.get(self.url),"Unavailable")
        self.assertEqual(self.client.post(self.url).status_code,405)
        self.assertEqual(self.client.get(self.url,{"section":"costs","provider":"bogus"}).status_code,404)
        self.assertFalse(InfrastructureCostRecord.objects.exists())
        self.assertFalse(InfrastructureAllocationRun.objects.exists())

    def test_manifest_dry_run_and_atomic_rejection(self):
        row=self.evidence(provenance="provider_reported",amount="1.25")
        with TemporaryDirectory() as directory:
            file=Path(directory)/"manifest.json"
            file.write_text(json.dumps({"costs":[row]}),encoding="utf-8")
            call_command("import_infrastructure_evidence",str(file),actor_id=self.admin.pk)
            self.assertFalse(InfrastructureCostRecord.objects.exists())
            file.write_text(json.dumps({"costs":[row,{**row,"amount":"2"}]}),encoding="utf-8")
            with self.assertRaises(CommandError):
                call_command("import_infrastructure_evidence",str(file),actor_id=self.admin.pk,apply=True)
            self.assertFalse(InfrastructureCostRecord.objects.exists())
            file.write_text(json.dumps({"costs":[row]}),encoding="utf-8")
            call_command("import_infrastructure_evidence",str(file),actor_id=self.admin.pk,apply=True)
            self.assertEqual(InfrastructureCostRecord.objects.get().amount,Decimal("1.25"))
            self.assertEqual(InfrastructureCostRecord.objects.get().reviewed_by_id,self.admin.pk)
            for bad_actor in ("not-a-uuid", 1, uuid4(), self.owner.pk):
                with self.subTest(actor=bad_actor), self.assertRaises(CommandError):
                    call_command("import_infrastructure_evidence",str(file),actor_id=bad_actor,apply=True)
            self.assertEqual(InfrastructureCostRecord.objects.count(),1)

    def test_reviewer_uuid_persisted_and_conflicting_reviewer_rejected(self):
        self.assertIsInstance(self.admin.pk,UUID)
        rate=import_rate(self.admin,self.evidence(unit="gb_month",unit_rate="0.12345678"))
        cost=self.actual()
        run=allocate_cost(self.admin,self.evidence(policy="direct",unit="workspace",total_weight="1",
            shares=[{"workspace_id":self.workspace.pk,"weight":"1"}]))
        for record in (rate,cost,run):
            record.refresh_from_db()
            self.assertIsInstance(record.reviewed_by_id,UUID)
            self.assertEqual(record.reviewed_by_id,self.admin.pk)
        other=get_user_model().objects.create_superuser(email="iw10e-second-admin@example.invalid",password="test-password")
        with self.assertRaises(ValidationError):
            import_rate(other,self.evidence(unit="gb_month",unit_rate="0.12345678"))
        with self.assertRaises(ValidationError):
            import_cost(other,self.evidence(provenance="provider_reported",amount="10.123456",quantity="5",unit="gb_month"))
        with self.assertRaises(ValidationError):
            allocate_cost(other,self.evidence(policy="direct",unit="workspace",total_weight="1",
                shares=[{"workspace_id":self.workspace.pk,"weight":"1"}]))
        get_user_model().objects.filter(pk=self.admin.pk).update(is_active=False)
        with self.assertRaises(PermissionDenied):
            import_rate(self.admin,self.evidence(unit="gb_month",unit_rate="0.12345678"))
