"""IW9 Batch B read-only operations, separate from platform billing."""
from django.shortcuts import render
from django.views.decorators.http import require_GET
from .access import Capability
from .decorators import internal_capability_required
from .financial_operations import financial_report
from .financial_presentation import history_presentation
from .governance import actor_for_request


@internal_capability_required(Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ)
@require_GET
def photographer_financial_operations(request):
    report = financial_report(request.user, request.GET.get("days", "30"))
    return render(request, "internal_ops/resources/photographer_financial_operations.html", {
        "employee": actor_for_request(request), "is_internal_superuser": request.user.is_superuser,
        "active_nav": "billing_operations", "report": report})



@internal_capability_required(Capability.FINANCE_PLATFORM_READ)
@require_GET
def subscription_intelligence_view(request):
    from .financial_history import history_report
    report = history_report(request.user, "platform", request.GET.get("days", "30"))
    return render(request, "internal_ops/resources/financial_intelligence.html", {
        "employee": actor_for_request(request), "active_nav": "billing_operations", "report": report,
        "presentation": history_presentation(report)})


@internal_capability_required(Capability.FINANCE_PHOTOGRAPHER_AGGREGATE_READ)
@require_GET
def photographer_intelligence_view(request):
    from .financial_history import history_report
    report = history_report(request.user, "photographer", request.GET.get("days", "30"), request.GET.get("currency", "USD"))
    return render(request, "internal_ops/resources/financial_intelligence.html", {
        "employee": actor_for_request(request), "active_nav": "billing_operations", "report": report,
        "presentation": history_presentation(report)})
