from django.test import TestCase
from django.urls import reverse

from apps.billing.models import Plan, PlanAllowance, PlanEntitlement, PlanPrice


class PricingMarketingSynchronizationTests(TestCase):
    def test_single_statement_catalog_matches_prefetch_reference(self):
        from apps.core.context_processors import (
            _format_pricing_catalog, _prefetched_pricing_plans, pricing_catalog,
        )

        def assert_catalog_parity():
            expected = _format_pricing_catalog(
                _prefetched_pricing_plans(include_comparison=True), include_comparison=True,
            )
            with self.assertNumQueries(1):
                actual = pricing_catalog(include_comparison=True)
            self.assertEqual(actual, expected)

        assert_catalog_parity()
        pro = Plan.objects.get(code="pro")
        PlanPrice.objects.filter(plan=pro, billing_interval="monthly", currency="USD").update(
            amount_cents=2151,
        )
        PlanPrice.objects.create(plan=pro, billing_interval="monthly", currency="EUR", amount_cents=9999)
        PlanAllowance.objects.filter(plan=pro, key="storage_bytes").update(value=2 * 1024 ** 4)
        PlanEntitlement.objects.filter(plan=pro, code="contracts").update(enabled=False)
        Plan.objects.filter(code="studio").update(is_public=False)
        Plan.objects.filter(code="free").update(sort_order=99)
        Plan.objects.filter(code="enterprise").update(customer_selectable=True)
        assert_catalog_parity()
        PlanPrice.objects.filter(plan=pro, currency="USD").update(is_active=False)
        PlanAllowance.objects.filter(plan=pro, key="crm_contacts").delete()
        PlanEntitlement.objects.filter(plan=pro, code="contracts").delete()
        assert_catalog_parity()
        Plan.objects.update(is_active=False)
        assert_catalog_parity()

    def test_pricing_page_uses_billing_plan_catalog(self):
        response = self.client.get(reverse("core:pricing"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Free")
        self.assertContains(response, "Pro")
        self.assertContains(response, "Studio")
        self.assertContains(response, "Enterprise")
        self.assertContains(response, "5 GB storage")
        self.assertContains(response, "100 AI image actions / month")
        self.assertContains(response, "$20 / month")
        self.assertContains(response, "$16 / month · billed annually at $192")

    def test_marketing_price_changes_when_plan_price_changes(self):
        pro = Plan.objects.get(code="pro")
        monthly = PlanPrice.objects.get(plan=pro, billing_interval=PlanPrice.BillingInterval.MONTHLY)
        monthly.amount_cents = 3100
        monthly.save(update_fields=["amount_cents", "updated_at"])

        response = self.client.get(reverse("core:pricing"))

        self.assertContains(response, "$31 / month")
        self.assertNotContains(response, 'data-monthly-copy="$20 / month"')

    def test_marketing_allowance_changes_when_plan_allowance_changes(self):
        free = Plan.objects.get(code="free")
        allowance = PlanAllowance.objects.get(plan=free, key="ai_monthly_actions")
        allowance.value = 125
        allowance.save(update_fields=["value", "updated_at"])

        response = self.client.get(reverse("core:pricing"))

        self.assertContains(response, "125 AI image actions / month")

    def test_paid_plans_remain_marketing_visible_but_not_selectable(self):
        response = self.client.get(reverse("core:pricing"))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Paid upgrades are coming after AI launch readiness", count=3)
        self.assertContains(response, 'data-pricing-plan="pro"')
        self.assertContains(response, 'data-pricing-plan="studio"')
        self.assertContains(response, 'data-pricing-plan="enterprise"')
        self.assertContains(response, "Contact Sales")
        self.assertContains(response, "Start Free")
        self.assertNotContains(response, "Start Pro Free")
        self.assertNotContains(response, "Start Studio Free")
        self.assertNotIn('data-pricing-plan="pro"', content.split("Start Free", 1)[0])

    def test_homepage_catalog_is_server_rendered_without_duplicate_json(self):
        response = self.client.get(reverse("core:index"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="marketing-pricing-data"')
        self.assertContains(response, 'data-pricing-plan="free"')
        self.assertContains(response, 'data-pricing-plan="pro"')
        self.assertContains(response, 'data-monthly-copy="$20 / month"')
        self.assertContains(response, "Paid upgrades are coming after AI launch readiness")

    def test_gallery_demo_pricing_context_uses_no_billing_queries(self):
        from types import SimpleNamespace
        from apps.core.context_processors import marketing_pricing

        request = SimpleNamespace(resolver_match=SimpleNamespace(view_name="core:gallery_demo"))
        with self.assertNumQueries(0):
            self.assertEqual(marketing_pricing(request), {
                "marketing_pricing_plans": [], "marketing_pricing_comparison": [],
            })

    def test_shared_pricing_is_server_rendered_and_updates_both_pages(self):
        pro = Plan.objects.get(code="pro")
        price = PlanPrice.objects.get(plan=pro, billing_interval=PlanPrice.BillingInterval.MONTHLY, currency="USD")
        price.amount_cents = 2150
        price.save(update_fields=["amount_cents", "updated_at"])
        for route in ("core:index", "core:pricing"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertTemplateUsed(response, "components/premium_pricing_experience.html")
                self.assertContains(response, 'data-lpp-pricing', count=1)
                self.assertContains(response, 'data-monthly-copy="$21.50 / month"')
                self.assertContains(response, "Save $66 per year")
                self.assertContains(response, 'data-annual-copy="$0"')
                self.assertContains(response, 'id="pricing-comparison"', count=1)
                self.assertNotContains(response, 'data-lumis-pricing')
                self.assertNotContains(response, 'aria-labelledby="lpm-pricing-title"')

    def test_catalog_uses_public_active_usd_plans_and_exact_annual_charge(self):
        pro = Plan.objects.get(code="pro")
        PlanPrice.objects.create(plan=pro, billing_interval="monthly", currency="EUR", amount_cents=9900)
        annual = PlanPrice.objects.get(plan=pro, billing_interval="annual", currency="USD")
        annual.amount_cents = 19201
        annual.save(update_fields=["amount_cents", "updated_at"])
        Plan.objects.filter(code="studio").update(is_public=False)
        for route in ("core:index", "core:pricing"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertContains(response, "Approx. $16 / month · billed annually at $192.01")
                self.assertContains(response, 'data-monthly-copy="$20 / month"')
                self.assertNotContains(response, 'data-pricing-plan="studio"')
                self.assertNotContains(response, "$99 / month")

    def test_missing_catalog_does_not_publish_hardcoded_prices(self):
        Plan.objects.update(is_public=False)
        for route in ("core:index", "core:pricing"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertContains(response, "Pricing is temporarily unavailable")
                self.assertNotContains(response, 'data-pricing-plan="pro"')
                self.assertNotContains(response, "$20 / month")

    def test_pricing_heading_hierarchy_preserves_shared_homepage_component(self):
        pricing = self.client.get(reverse("core:pricing"))
        self.assertEqual(pricing.status_code, 200)
        heading = '<h2 class="lpp-a11y-sr" id="lpp-pricing-plans-title">Pricing plans</h2>'
        self.assertContains(pricing, heading, count=1, html=True)
        self.assertContains(pricing, 'aria-labelledby="lpp-pricing-plans-title"', count=1)
        content = pricing.content.decode()
        self.assertLess(content.index('<h1 class="lpp-display" id="lpp-pricing-title">'), content.index(heading))
        self.assertLess(content.index(heading), content.index('<h3>Free</h3>'))

        homepage = self.client.get(reverse("core:index"))
        self.assertEqual(homepage.status_code, 200)
        self.assertContains(homepage, '<h2 class="lpp-heading" id="lpp-pricing-title">', count=1)
        self.assertNotContains(homepage, 'lpp-pricing-plans-title')
        self.assertContains(homepage, 'aria-label="Pricing plans"')
        for response in (pricing, homepage):
            for name in ("Free", "Pro", "Studio", "Enterprise"):
                self.assertContains(response, f"<h3>{name}</h3>", html=True)

    def test_empty_pricing_catalog_has_no_orphan_plan_group_heading(self):
        Plan.objects.update(is_public=False)
        response = self.client.get(reverse("core:pricing"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pricing is temporarily unavailable")
        self.assertNotContains(response, 'lpp-pricing-plans-title')
