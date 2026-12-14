from urllib.parse import urlencode
from django.http import HttpResponseBadRequest
from django.shortcuts import render,redirect
from django.urls import reverse
from django.views.decorators.http import require_safe
from .access import Capability
from .decorators import internal_capability_required
from .customer_segments import segment_report, segment_scope
from .customer_directory import directory_context

@internal_capability_required(Capability.CUSTOMER_SEGMENTS_READ)
@require_safe
def customer_segments(request):
    report=segment_report(request.user)
    for card in report["segments"]:
        card["url"]=reverse("internal_ops:customer_segment_detail",args=[card["key"]])+"?"+urlencode({"as_of":report["day"]})
    return render(request,"internal_ops/customers/segments.html",{**report,"customer_tab":"segments"})

@internal_capability_required(Capability.CUSTOMER_SEGMENTS_READ)
@require_safe
def customer_segment_detail(request,key):
    try:
        scope=segment_scope(request.user,key,request.GET.get("as_of"))
        if "as_of" not in request.GET:
            params=request.GET.copy()
            params["as_of"]=scope[3].isoformat()
            return redirect(request.path+"?"+params.urlencode())
        context=directory_context(request,segment=scope)
    except (ValueError,OverflowError):
        return HttpResponseBadRequest("Invalid customer segment or filters.")
    context["customer_tab"]="segments"
    return render(request,"internal_ops/customers/cohort.html",context)
