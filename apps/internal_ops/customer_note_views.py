from uuid import uuid4,UUID
from django.contrib import messages
from django.http import Http404,HttpResponseBadRequest
from django.shortcuts import redirect,render
from django.views.decorators.http import require_safe,require_POST
from .access import Capability
from .decorators import internal_capability_required
from .customer_notes import notes_context,append_note

@internal_capability_required(Capability.CUSTOMER_NOTES_READ)
@require_safe
def customer_notes(request,user_id):
    try:
        before=request.GET.get("before")
        if before is not None and (len(before)>19 or not before.isascii() or not before.isdecimal()):
            raise ValueError
        context=notes_context(request.user,user_id,int(before) if before else None,audit=request.method=="GET")
    except (ValueError,OverflowError):
        return HttpResponseBadRequest("Invalid note page.")
    if context is None:
        raise Http404
    return render(request,"internal_ops/customers/notes.html",{**context,"submission_id":uuid4(),"customer_tab":"customers"})

@internal_capability_required(Capability.CUSTOMER_NOTES_WRITE)
@require_POST
def customer_note_create(request,user_id):
    try:
        raw=request.POST.get("submission_id","")
        if len(raw)!=36:
            raise ValueError
        append_note(request.user,user_id,UUID(raw),request.POST.get("body",""))
    except (ValueError,TypeError):
        return HttpResponseBadRequest("Invalid note submission.")
    messages.success(request,"Internal note recorded.")
    return redirect("internal_ops:customer_notes",user_id=user_id)
