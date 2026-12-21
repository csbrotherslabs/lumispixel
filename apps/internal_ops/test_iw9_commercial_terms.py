"""IW9.14.2 focused commercial governance acceptance; no provider integration."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.billing.commercial_terms import build_request, calculate, commercial_summary, today
from apps.billing.models import Plan, PlanPrice, Subscription, SubscriptionCommercialTerms as Terms
from apps.billing.services import PlanUnavailableError, select_plan
from .governance import decide_approval
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole
from .resource_operations import execute_plan_override


class CommercialTermsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.requester = User.objects.create_superuser(email="commercial-requester@example.invalid", password="test-password")
        cls.reviewer = User.objects.create_user(email="commercial-reviewer@example.invalid", password="test-password", account_status="active", email_verified=True)
        finance, _ = Department.objects.get_or_create(code="finance", defaults={"name": "Finance"})
        role = InternalRole.objects.create(code="commercial-finance", name="Commercial Finance", department=finance)
        cls.employee = EmployeeProfile.objects.create(user=cls.reviewer, employee_id="COMM-FIN", department=finance, role=role, status="active")
        cls.owner = User.objects.create_user(email="commercial-owner@example.invalid", password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        cls.profile = PhotographerProfile.objects.create(user=cls.owner, display_name="Commercial Studio", slug="commercial-studio", onboarding_completed=True)
        cls.studio = Plan.objects.get(code="studio")
        cls.pro = Plan.objects.get(code="pro")
        cls.price = PlanPrice.objects.get(plan=cls.studio, billing_interval="monthly", currency="USD")
        cls.price.amount_cents = 3800
        cls.price.save(update_fields=["amount_cents"])

    def subscription(self):
        return Subscription.objects.select_related("plan").get(photographer=self.profile)

    def data(self, mode="standard", plan="studio", **kwargs):
        return {"photographer": self.profile.pk, "plan": plan, "reason": "Commercial arrangement test",
                "pricing_mode": mode, "currency": "USD", "billing_interval": "monthly",
                "duration_months": "3", **kwargs}

    def request(self, mode="standard", plan="studio", **kwargs):
        self.client.force_login(self.requester)
        response = self.client.post(reverse("internal_ops:request_plan_override"), self.data(mode, plan, **kwargs))
        approval = ApprovalRequest.objects.filter(kind=ApprovalRequest.Kind.PLAN_OVERRIDE).order_by("-created_at").first()
        self.assertIsNotNone(approval)
        self.assertRedirects(response, reverse("internal_ops:approval_detail", args=[approval.reference]), fetch_redirect_response=False)
        return approval

    def approve(self, approval):
        return decide_approval(approval=approval, reviewer_user=self.reviewer, reviewer_employee=self.employee,
                               decision=ApprovalRequest.Status.APPROVED, note="Reviewed commercial terms")

    def execute(self, approval):
        return execute_plan_override(approval=approval, photographer=self.profile, executor_user=self.reviewer,
                                     executor_employee=self.employee, note="Execute verified commercial arrangement")

    def test_exact_pricing_modes_and_currency_frequency_validation(self):
        for mode, params, amount in (
            ("standard", {}, 3800), ("percent", {"discount_bps": 2500}, 2850),
            ("fixed", {"fixed_cents": 1000}, 2800), ("custom", {"custom_cents": 1500}, 1500),
            ("complimentary", {}, 0),
        ):
            with self.subTest(mode=mode):
                self.assertEqual(calculate(self.price, mode, "monthly", **params), amount)
        for mode, params in (("percent", {"discount_bps": 10001}), ("fixed", {"fixed_cents": 3800}), ("custom", {"custom_cents": -1})):
            with self.assertRaises(ValueError):
                calculate(self.price, mode, "monthly", **params)
        with self.assertRaises(ValueError):
            calculate(self.price, "standard", "annual")
        with self.assertRaises(ValueError):
            build_request(self.subscription(), self.studio, self.data(currency="EUR"))
        with self.assertRaises(ValueError):
            build_request(self.subscription(), self.studio, self.data(billing_interval="annual", duration_months="3"))
        with self.assertRaises(ValueError):
            build_request(self.subscription(), self.studio, self.data("custom", custom_price="10.001"))

    def test_positive_price_approval_records_offer_but_never_activates_or_collects(self):
        approval = self.request("percent", discount_percent="25", agreed_amount_cents="1")
        self.assertEqual(approval.proposed_changes["commercial_terms"]["agreed_amount_cents"], 2850)
        self.assertFalse(Terms.objects.exists())
        self.assertEqual(self.subscription().plan.code, "free")
        self.execute(self.approve(approval))
        row = Terms.objects.get(approval_reference=approval.reference)
        self.assertEqual(row.status, Terms.Status.PENDING_PAYMENT)
        self.assertEqual(row.agreed_amount_cents, 2850)
        self.assertEqual(self.subscription().plan.code, "free")
        self.assertIsNone(row.ends_on)
        self.assertEqual(self.subscription().provider, "none")
        with self.assertRaises(ValueError):
            self.execute(approval)
        with self.assertRaises(PlanUnavailableError):
            select_plan(self.profile, "studio", enforce_customer_selectable=False)
        # Model distinct employee and photographer browsers. force_login on
        # the employee client retains its signed flash-message cookie.
        photographer_client = Client()
        photographer_client.force_login(self.owner)
        response = photographer_client.get(reverse("photographer_workspace:billing"))
        self.assertContains(response, "USD 28.50")
        self.assertContains(response, "Approved offer — not active")
        self.assertNotContains(response, approval.reference)
        self.assertNotContains(response, approval.reason)

    def test_complimentary_activation_and_same_plan_pricing_adjustment(self):
        first = self.request("complimentary")
        self.execute(self.approve(first))
        row = Terms.objects.get(approval_reference=first.reference)
        self.assertEqual(row.status, Terms.Status.ACTIVE)
        self.assertEqual(row.agreed_amount_cents, 0)
        self.assertGreater(row.ends_on, row.starts_on)
        self.assertEqual(self.subscription().plan.code, "studio")
        next_request = self.request("custom", custom_price="15")
        self.execute(self.approve(next_request))
        row.refresh_from_db()
        self.assertEqual(row.status, Terms.Status.ACTIVE)
        pending = Terms.objects.get(approval_reference=next_request.reference)
        self.assertEqual(pending.status, Terms.Status.PENDING_PAYMENT)
        self.assertEqual(pending.agreed_amount_cents, 1500)
        self.assertEqual(self.subscription().plan.code, "studio")
        final = self.request("complimentary", duration_months="6")
        self.execute(self.approve(final))
        row.refresh_from_db()
        pending.refresh_from_db()
        self.assertEqual(row.status, Terms.Status.SUPERSEDED)
        self.assertEqual(pending.status, Terms.Status.SUPERSEDED)
        self.assertEqual(Terms.objects.filter(status=Terms.Status.ACTIVE).count(), 1)
        self.assertEqual(Terms.objects.count(), 3)

    def test_stale_price_and_concurrent_terms_rejected(self):
        first = self.approve(self.request("standard"))
        second = self.approve(self.request("complimentary"))
        self.execute(first)
        with self.assertRaises(ValueError):
            self.execute(second)
        second.refresh_from_db()
        self.assertEqual(second.status, ApprovalRequest.Status.APPROVED)
        third = self.approve(self.request("fixed", fixed_discount="10"))
        PlanPrice.objects.filter(pk=self.price.pk).update(amount_cents=3900)
        with self.assertRaises(ValueError):
            self.execute(third)
        self.assertEqual(Terms.objects.count(), 1)
        self.assertEqual(self.subscription().plan.code, "free")

    def test_scheduled_complimentary_and_expiration_monitoring(self):
        effective = today() + timedelta(days=2)
        approval = self.approve(self.request("complimentary", effective_on=effective.isoformat(), duration_months="1"))
        with self.assertRaises(ValueError):
            self.execute(approval)
        self.assertFalse(Terms.objects.exists())
        with patch("apps.billing.commercial_terms.today", return_value=effective):
            self.execute(approval)
        term = Terms.objects.get()
        self.assertEqual(term.starts_on, effective)
        with patch("apps.billing.commercial_terms.today", return_value=term.ends_on):
            self.assertEqual(commercial_summary()["expired_count"], 1)
        self.assertEqual(self.subscription().plan.code, "studio")
        self.assertEqual(term.agreed_amount_cents, 0)

    def test_audit_failure_rolls_back_terms_plan_and_approval(self):
        approval = self.approve(self.request("complimentary"))
        with patch("apps.internal_ops.resource_operations.record_audit", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(RuntimeError):
                self.execute(approval)
        approval.refresh_from_db()
        self.assertEqual(approval.status, ApprovalRequest.Status.APPROVED)
        self.assertFalse(Terms.objects.exists())
        self.assertEqual(self.subscription().plan.code, "free")

    def test_no_unpriced_new_request_and_provider_owned_blocked(self):
        self.client.force_login(self.requester)
        url = reverse("internal_ops:request_plan_override")
        response = self.client.post(url, {"photographer": self.profile.pk, "plan": "studio", "reason": "missing terms"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ApprovalRequest.objects.filter(kind=ApprovalRequest.Kind.PLAN_OVERRIDE).exists())
        Subscription.objects.filter(photographer=self.profile).update(provider="stripe", provider_subscription_id="managed")
        response = self.client.post(url, self.data("complimentary"))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(ApprovalRequest.objects.filter(kind=ApprovalRequest.Kind.PLAN_OVERRIDE).exists())
        self.assertFalse(Terms.objects.exists())
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(url, self.data()).status_code, 403)
