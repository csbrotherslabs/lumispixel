"""Capability-gated, fixed-domain, read-only operational history."""
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .access import Capability
from .decorators import internal_capability_required
from .automation_intelligence import history


def _response(request, domain):
    try:
        days = int(request.GET.get("days", "7"))
        result = history(request.user, domain, days)
    except (ValueError, TypeError, ValidationError):
        return JsonResponse({"error": "Use a 7, 30 or 90 day reporting period."}, status=400)
    return JsonResponse(result)


@internal_capability_required(Capability.AUTOMATION_READ)
@require_GET
def automation_history(request):
    return _response(request, "automation")


@internal_capability_required(Capability.EMAIL_READ)
@require_GET
def email_history(request):
    return _response(request, "email")
