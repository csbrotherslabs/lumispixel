from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from .access import Capability
from .decorators import internal_capability_required
from .approval_permissions import visible_approvals
from .customer_lifecycle import request_lifecycle,execute_lifecycle

@internal_capability_required(Capability.CUSTOMER_LIFECYCLE_REQUEST)
@require_POST
def lifecycle_request_view(request,user_id):
    active=request.POST.get("expected_is_active")
    if active not in ("true","false"):
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest("Invalid account state.")
    try:
        approval=request_lifecycle(request.user,user_id,expected_status=request.POST.get("expected_status"),
            desired_status=request.POST.get("desired_status"),expected_is_active=active=="true",
            reason=request.POST.get("reason",""))
    except (ValueError,PermissionError) as exc:
        messages.error(request,str(exc))
        return redirect("internal_ops:customer_detail",user_id=user_id)
    messages.success(request,"Lifecycle request submitted for independent Executive review.")
    return redirect("internal_ops:approval_detail",reference=approval.reference)

@internal_capability_required(Capability.CUSTOMER_LIFECYCLE_EXECUTE)
@require_POST
def lifecycle_execute_view(request,reference):
    approval=get_object_or_404(visible_approvals(request.user).only("pk"),reference=reference)
    if request.POST.get("confirm")!="execute":
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest("Explicit execution confirmation is required.")
    try:
        execute_lifecycle(request.user,approval.pk,note=request.POST.get("note",""))
    except (ValueError,PermissionError) as exc:
        messages.error(request,str(exc))
    else:
        messages.success(request,"Approved account state change executed.")
    return redirect("internal_ops:approval_detail",reference=reference)
