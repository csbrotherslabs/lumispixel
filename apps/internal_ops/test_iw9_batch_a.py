"""Batch A: subscription safety, authorization and separate finance read contracts."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Plan, PlanPrice, Subscription, SubscriptionLifecycleEvent
from apps.billing.services import PlanUnavailableError, select_plan
from .financial_contracts import platform_money, photographer_invoice_snapshot
from .intelligence_snapshots import sync_registry, _current_day
from .models import ApprovalRequest, Department, EmployeeProfile, InternalRole, MetricAggregationRun, MetricSnapshot


class FinancialFoundationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.free, _ = Plan.objects.update_or_create(code="free", defaults={"name": "Free", "is_active": True, "customer_selectable": True})
        self.pro, _ = Plan.objects.update_or_create(code="pro", defaults={"name": "Pro", "is_active": True, "customer_selectable": False})
        PlanPrice.objects.update_or_create(plan=self.pro, billing_interval="monthly", currency="USD", defaults={"amount_cents": 2000, "checkout_enabled": False})
        self.owner = User.objects.create_user(email="iw9-owner@example.invalid", password="test-password", primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status="active", email_verified=True)
        self.profile = PhotographerProfile.objects.create(user=self.owner, display_name="IW9 Studio", business_name="IW9 Studio", slug="iw9-studio")
        self.sub = Subscription.objects.get(photographer=self.profile)
        self.finance = self.employee("finance")
        self.support = self.employee("customer-support")
        self.url = reverse("internal_ops:billing_operations")
        self.detail = reverse("internal_ops:subscription_detail", args=[self.sub.pk])

    def employee(self, code):
        department, _ = Department.objects.get_or_create(code=code, defaults={"name": code})
        role = InternalRole.objects.create(code="iw9-" + code, name="IW9 " + code, department=department)
        user = get_user_model().objects.create_user(email=f"iw9-{code}@example.invalid", password="test-password", account_status="active", email_verified=True)
        EmployeeProfile.objects.create(user=user, employee_id="IW9-" + code, department=department, role=role, status="active")
        return user

    def test_provision_and_local_transition_evidence_is_idempotent(self):
        self.assertEqual(self.sub.lifecycle_events.count(), 1)
        select_plan(self.profile, "free")
        self.assertEqual(self.sub.lifecycle_events.count(), 1)
        select_plan(self.profile, "pro", enforce_customer_selectable=False)
        select_plan(self.profile, "pro", enforce_customer_selectable=False)
        self.assertEqual(self.sub.lifecycle_events.count(), 2)
        event = self.sub.lifecycle_events.first()
        self.assertEqual(event.previous_state["plan"], "free")
        self.assertEqual(event.current_state["plan"], "pro")
        self.assertEqual(event.current_state["interval"], "custom")
        self.assertEqual(event.source, "managed")

    def test_provider_owned_and_inconsistent_identity_cannot_be_reset(self):
        for provider, external in (("stripe", "sub-private"), ("none", "sub-orphan"), ("stripe", "")):
            with self.subTest(provider=provider, external=external):
                Subscription.objects.filter(pk=self.sub.pk).update(provider=provider, provider_subscription_id=external, current_period_end=timezone.now())
                for enforce in (True, False):
                    with self.assertRaises(PlanUnavailableError):
                        select_plan(self.profile, "free", enforce_customer_selectable=enforce)
                self.sub.refresh_from_db()
                self.assertEqual(self.sub.provider, provider)
                self.assertEqual(self.sub.provider_subscription_id, external)
                self.assertIsNotNone(self.sub.current_period_end)
        self.assertEqual(self.sub.lifecycle_events.count(), 1)

    def test_paid_catalog_flag_never_activates_checkout_or_entitlements(self):
        self.pro.customer_selectable = True
        self.pro.save(update_fields=["customer_selectable"])
        with self.assertRaises(PlanUnavailableError):
            select_plan(self.profile, "pro")
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan.code, "free")
        self.assertFalse(PlanPrice.objects.filter(plan=self.pro, checkout_enabled=True).exists())

    def test_finance_routes_are_authorized_and_read_only(self):
        for user in (self.owner, self.support):
            self.client.force_login(user)
            for url in (self.url, self.detail, *(self.url + "?section=" + section for section in ("subscriptions", "plans", "intelligence", "approvals"))):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.finance)
        before = SubscriptionLifecycleEvent.objects.count()
        response = self.client.get(self.url)
        self.assertContains(response, "Platform billing readiness")
        self.assertContains(response, "Photographer-managed invoices and payments are not LumisPixel revenue.")
        self.assertNotContains(response, "USD 20.00")
        self.assertContains(self.client.get(self.url, {"section": "plans"}), "USD 20.00")
        self.assertTrue(all(row["value"] is None for row in platform_money(self.finance)))
        self.assertIsNone(photographer_invoice_snapshot(self.finance)["value"])
        self.assertContains(self.client.get(self.detail), "Subscription lifecycle")
        self.assertEqual(self.client.post(self.detail).status_code, 405)
        self.assertEqual(SubscriptionLifecycleEvent.objects.count(), before)

    def test_filters_apply_only_to_directory_and_provider_ids_not_exposed(self):
        Subscription.objects.filter(pk=self.sub.pk).update(provider="stripe", provider_subscription_id="secret-provider-id")
        self.client.force_login(self.finance)
        response = self.client.get(self.url, {"provider": "none"})
        self.assertEqual(response.context["subscriptions"], [])
        self.assertEqual(response.context["active_count"], 1)
        response = self.client.get(self.url, {"provider": "stripe", "plan": "free", "status": "active", "interval": "free"})
        self.assertEqual([s.pk for s in response.context["subscriptions"]], [self.sub.pk])
        self.assertNotContains(response, "secret-provider-id")
        self.assertNotContains(self.client.get(self.detail), "secret-provider-id")

    def test_billing_sections_are_isolated_and_override_is_contextual(self):
        self.client.force_login(self.finance)
        overview = self.client.get(self.url)
        self.assertContains(overview, "Recent workspace subscriptions")
        self.assertNotContains(overview, "Subscription filters")
        self.assertNotContains(overview, "Create approval request")
        self.assertNotIn("plans", overview.context)
        self.assertNotIn("subscriptions", overview.context)
        self.assertNotIn("plan_approvals", overview.context)
        with patch("apps.internal_ops.resource_views.photographer_invoice_snapshot", side_effect=AssertionError("unexpected finance query")), patch("apps.internal_ops.resource_views.platform_summary", side_effect=AssertionError("unexpected subscription summary")):
            catalog = self.client.get(self.url, {"section": "plans"})
            self.assertContains(catalog, "USD 20.00")
            self.assertNotContains(catalog, "Workspace subscriptions table scroll area")
            approvals = self.client.get(self.url, {"section": "approvals"})
            self.assertContains(approvals, "Plan override approvals")
            self.assertNotIn("plans", approvals.context)
        directory = self.client.get(self.url, {"section": "subscriptions"})
        self.assertContains(directory, "Subscription filters")
        self.assertNotContains(directory, "Create approval request")
        self.assertNotIn("plans", directory.context)
        intelligence = self.client.get(self.url, {"section": "intelligence"})
        self.assertContains(intelligence, "Open historical photographer intelligence and reconciliation monitoring")
        self.assertNotIn("subscriptions", intelligence.context)
        detail = self.client.get(self.detail)
        self.assertContains(detail, 'id="iw9-override-drawer"')
        self.assertContains(detail, f'name="photographer" value="{self.profile.pk}"')
        # The contextual form uses the unchanged approval service, not a
        # subscription mutation. The new history section reflects that request.
        response = self.client.post(reverse("internal_ops:request_plan_override"), {
            "photographer": self.profile.pk, "plan": self.pro.code, "reason": "Managed workspace plan review",
            "pricing_mode": "standard", "billing_interval": "monthly", "currency": "USD", "duration_months": "0",
        })
        approval = ApprovalRequest.objects.get(kind=ApprovalRequest.Kind.PLAN_OVERRIDE, target_id=str(self.profile.pk))
        self.assertRedirects(response, reverse("internal_ops:approval_detail", args=[approval.reference]), fetch_redirect_response=False)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan_id, self.free.pk)
        self.assertEqual(approval.status, ApprovalRequest.Status.PENDING)
        self.assertContains(self.client.get(self.url, {"section": "approvals", "approval_status": "pending"}), approval.reference)
        self.assertNotContains(self.client.get(self.url, {"section": "approvals", "approval_status": "executed"}), approval.reference)
        Subscription.objects.filter(pk=self.sub.pk).update(provider="stripe", provider_subscription_id="secret-provider-id")
        detail = self.client.get(self.detail)
        self.assertNotContains(detail, 'id="iw9-override-drawer"')
        self.assertNotContains(detail, "secret-provider-id")

    def test_transition_evidence_failure_rolls_back_plan_assignment(self):
        with patch("apps.billing.services.SubscriptionLifecycleEvent.objects.create", side_effect=RuntimeError("evidence unavailable")):
            with self.assertRaises(RuntimeError):
                select_plan(self.profile, "pro", enforce_customer_selectable=False)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.plan_id, self.free.pk)
        self.assertEqual(self.sub.lifecycle_events.count(), 1)

    def test_photographer_snapshot_is_narrow_fresh_and_separate(self):
        definition = sync_registry()["finance.issued_invoices"]
        now = timezone.now()
        period = _current_day(now)
        run = MetricAggregationRun.objects.create(requested_start=period.start, requested_end=period.end, status="succeeded", finished_at=now)
        row = MetricSnapshot.objects.create(definition=definition, run=run, dimension="", period_start=period.start,
            period_end=period.end, calculated_at=now, status="measured", value=17)
        self.assertEqual(photographer_invoice_snapshot(self.finance)["value"], 17)
        self.assertTrue(all(item["value"] is None for item in platform_money(self.finance)))
        with self.assertRaises(PermissionDenied):
            photographer_invoice_snapshot(self.support)
        row.refresh_failed_at = now
        row.save(update_fields=["refresh_failed_at"])
        self.assertIsNone(photographer_invoice_snapshot(self.finance)["value"])
        row.refresh_failed_at = None
        row.calculated_at = now - timedelta(hours=2)
        row.save(update_fields=["refresh_failed_at", "calculated_at"])
        self.assertIsNone(photographer_invoice_snapshot(self.finance)["value"])
        EmployeeProfile.objects.filter(user=self.finance).update(status="leave")
        with self.assertRaises(PermissionDenied):
            platform_money(self.finance)
