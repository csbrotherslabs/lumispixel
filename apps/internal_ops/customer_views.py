from django.contrib.auth import get_user_model
from django.db.models import Q
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import render
from django.views.decorators.http import require_safe
from .access import Capability, has_capability
from .decorators import internal_capability_required
from .customer_directory import directory_context
from .customer_360 import customer_context, audit_customer_view, owned_workspace

def _customer_queryset():
    """Legacy IW5 registered-customer population; excludes membership-only accounts.

    Kept for existing intelligence and diagnostic consumers. Operational
    detail and directory routes use their own IW6 population contracts.
    """
    return get_user_model().objects.filter(
        Q(client_profile__isnull=False) | Q(photographer_profile__isnull=False)
    ).order_by("-date_joined", "-pk")


@internal_capability_required(Capability.CUSTOMER_READ)
@require_safe
def customer_list(request):
    try:
        context=directory_context(request,legacy=True)
    except (ValueError,OverflowError):
        return HttpResponseBadRequest("Invalid customer directory filters.")
    return render(request,"internal_ops/customers/list.html",context)

@internal_capability_required(Capability.CUSTOMER_READ)
@require_safe
def customer_detail(request,user_id):
    context=customer_context(request.user,user_id)
    if context is None:
        raise Http404("Customer not found.")
    actor=context.pop("actor")
    context["can_read_notes"]=has_capability(actor,Capability.CUSTOMER_NOTES_READ)
    from .customer_lifecycle import available_transitions, enabled
    context["lifecycle_enabled"]=enabled()
    context["lifecycle_transitions"]=available_transitions(context["customer"]["account_status"],context["customer"]["is_active"]) if context["can_request_lifecycle"] else []
    context["recent_customer_activity"]=audit_customer_view(actor,user_id) if request.method=="GET" else []
    return render(request,"internal_ops/customers/detail.html",context)

@internal_capability_required(Capability.PHOTOGRAPHER_READ)
@require_safe
def photographer_list(request):
    try:
        context=directory_context(request,photographers=True)
    except (ValueError,OverflowError):
        return HttpResponseBadRequest("Invalid photographer directory filters.")
    return render(request,"internal_ops/customers/photographers.html",context)

@internal_capability_required(Capability.PHOTOGRAPHER_READ)
@require_safe
def photographer_detail(request,workspace_id):
    workspace=owned_workspace(request.user,workspace_id)
    if workspace is None:
        raise Http404("Workspace not found.")
    if request.method=="GET":
        from .governance import record_audit
        record_audit(actor=request.employee_profile,category="customer",action="internal.photographer.view",
            target_type="photographer_profile",target_id=workspace_id,summary="Viewed photographer workspace")
    context={"workspace":workspace,"resources":workspace["resources"]}
    if request.GET.get("section")=="resources":
        from .photographer_resources import profile_context
        context["resource_profile"]=profile_context(request.user,workspace_id)
    return render(request,"internal_ops/customers/photographer_detail.html",context)
