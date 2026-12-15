from django.contrib import admin

from .models import (
    AIOperation,
    AIUsageAccount,
    AIUsagePeriod,
    AIUsageTransaction,
    Plan,
    PlanAllowance,
    PlanEntitlement,
    PlanPrice,
    Subscription,
    SubscriptionCommercialTerms,
)


class ReadOnlyFinanceAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyFinanceInline(admin.TabularInline):
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class PlanPriceInline(ReadOnlyFinanceInline):
    model = PlanPrice
    exclude = ("provider_product_id", "provider_price_id")
    extra = 0


class PlanAllowanceInline(ReadOnlyFinanceInline):
    model = PlanAllowance
    extra = 0


class PlanEntitlementInline(ReadOnlyFinanceInline):
    model = PlanEntitlement
    extra = 0


@admin.register(Plan)
class PlanAdmin(ReadOnlyFinanceAdmin):
    list_display = ("name", "code", "is_active", "is_public", "customer_selectable", "sort_order")
    list_filter = ("is_active", "is_public", "customer_selectable")
    search_fields = ("name", "code")
    ordering = ("sort_order", "pk")
    inlines = (PlanPriceInline, PlanAllowanceInline, PlanEntitlementInline)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("photographer", "plan", "status", "billing_interval", "provider", "updated_at")
    list_filter = ("plan", "status", "billing_interval", "provider")
    search_fields = (
        "photographer__display_name",
        "photographer__business_name",
        "photographer__user__email",
    )
    autocomplete_fields = ("photographer", "plan")
    exclude = ("provider_customer_id", "provider_subscription_id")
    # Subscription writes must go through the billing service and approval path.
    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PlanPrice)
class PlanPriceAdmin(ReadOnlyFinanceAdmin):
    list_display = ("plan", "billing_interval", "currency", "amount_cents", "is_active", "checkout_enabled")
    list_filter = ("billing_interval", "currency", "is_active", "checkout_enabled")
    search_fields = ("plan__name",)
    exclude = ("provider_product_id", "provider_price_id")


@admin.register(PlanAllowance)
class PlanAllowanceAdmin(ReadOnlyFinanceAdmin):
    list_display = ("plan", "key", "label", "limit_type", "value", "unit")
    list_filter = ("plan", "limit_type")
    search_fields = ("key", "label", "plan__name")


@admin.register(PlanEntitlement)
class PlanEntitlementAdmin(ReadOnlyFinanceAdmin):
    list_display = ("plan", "code", "label", "enabled")
    list_filter = ("plan", "enabled")
    search_fields = ("code", "label", "plan__name")


@admin.register(AIOperation)
class AIOperationAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "default_units", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "code")


@admin.register(AIUsageAccount)
class AIUsageAccountAdmin(ReadOnlyFinanceAdmin):
    list_display = ("photographer", "purchased_balance", "updated_at")
    search_fields = ("photographer__display_name", "photographer__business_name", "photographer__user__email")
    readonly_fields = ("created_at", "updated_at")


@admin.register(AIUsagePeriod)
class AIUsagePeriodAdmin(ReadOnlyFinanceAdmin):
    list_display = (
        "account",
        "plan_code_snapshot",
        "starts_at",
        "ends_at",
        "included_allowance",
        "included_consumed",
        "included_reserved",
        "purchased_reserved",
    )
    list_filter = ("plan_code_snapshot", "allowance_limit_type", "starts_at")
    search_fields = ("account__photographer__display_name", "account__photographer__user__email")
    readonly_fields = ("created_at", "updated_at")


@admin.register(AIUsageTransaction)
class AIUsageTransactionAdmin(ReadOnlyFinanceAdmin):
    list_display = ("account", "kind", "operation", "included_units", "purchased_units", "created_at")
    list_filter = ("kind", "operation", "created_at")
    search_fields = (
        "account__photographer__display_name",
        "account__photographer__user__email",
        "idempotency_key",
        "source_reference",
    )
    readonly_fields = (
        "account",
        "period",
        "operation",
        "kind",
        "included_units",
        "purchased_units",
        "related_transaction",
        "idempotency_key",
        "source_reference",
        "metadata",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SubscriptionCommercialTerms)
class CommercialTermsAdmin(ReadOnlyFinanceAdmin):
    list_display = ("subscription", "plan", "mode", "currency", "agreed_amount_cents", "billing_interval", "status", "starts_on", "ends_on")
    list_filter = ("status", "mode", "currency", "billing_interval")
    search_fields = ("approval_reference", "subscription__photographer__business_name")
