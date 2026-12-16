"""Superuser-only exception endpoints; premium workspace integration follows."""
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from apps.automation.exceptions import visible, transition
from apps.automation.models import OperationalException
from .access import Capability
from .decorators import internal_capability_required
from .pagination import window


@internal_capability_required(Capability.AUTOMATION_READ)
@require_GET
def exception_directory(request):
    qs = visible(request.user)
    status = request.GET.get("status", "active")
    if status == "active":
        qs = qs.exclude(status="resolved")
    elif status in OperationalException.Status.values:
        qs = qs.filter(status=status)
    else:
        return JsonResponse({"error": "Invalid status"}, status=400)
    rows, nav = window(request, qs, ("-first_seen_at", "-pk"))
    return JsonResponse({"results": [{"id": row.pk, "source": row.source, "source_id": row.source_id,
        "code": row.code, "evidence": row.evidence, "status": row.status,
        "assigned": row.assigned_to_id is not None, "first_seen_at": row.first_seen_at,
        "last_checked_at": row.last_checked_at} for row in rows], "navigation": nav})


@internal_capability_required(Capability.AUTOMATION_RETRY)
@require_POST
def exception_action(request, exception_id):
    try:
        assignee = request.POST.get("assignee_id")
        assignee_id = int(assignee) if assignee else None
        row = transition(exception_id=exception_id, user=request.user, action=request.POST.get("action"),
                         reason=request.POST.get("reason"), assignee_id=assignee_id)
    except OperationalException.DoesNotExist:
        raise Http404
    except (ValidationError, ValueError, OverflowError):
        return JsonResponse({"error": "Exception action is not eligible or input is invalid."}, status=400)
    return JsonResponse({"id": row.pk, "status": row.status, "evidence": row.evidence})
