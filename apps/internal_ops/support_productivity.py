"""Shared draft library and scoped productivity actions.

Drafts have no template evaluation or automatic delivery. Keep customer data out
of this shared library; never expose internal note drafts in the public picker.
"""
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.http import Http404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .decorators import internal_employee_required
from .employee_services import _lock_provisioning, EmployeeManagementError
from .intelligence_contracts import fresh_actor
from .models import InternalAuditEvent, SupportReplyTemplate
from .pagination import window
from .support_permissions import manages_support

STARTERS = (
    {"title":"Acknowledge request","body":"Thank you for reaching out to LumisPixel Support. We are reviewing your request and will follow up here."},
    {"title":"Request more details","body":"Could you share a little more information about what happened, including the steps you took and any error message? Please do not include passwords or payment details."},
    {"title":"Confirm resolution","body":"We would like to confirm whether the issue is now resolved on your side. Please let us know if you still need assistance."},
)
NOTE_STARTERS = (
    {"title":"Investigation checklist","body":"Issue observed:\nSteps to reproduce:\nFindings:\nNext action:"},
    {"title":"Department handoff","body":"Reason for handoff:\nWork completed:\nRemaining investigation:\nNext action:"},
)


def draft_context():
    # Each picker is independently bounded and ordered. Library content is
    # deliberately shared, not ticket/customer specific.
    def items(kind, starters):
        return list(starters)+list(SupportReplyTemplate.objects.filter(kind=kind,is_active=True)
                                  .values("title","body")[:30])
    return dict(public_drafts=items("public",STARTERS), internal_drafts=items("internal",NOTE_STARTERS))


class ReplyTemplateForm(forms.Form):
    title = forms.CharField(max_length=100)
    kind = forms.ChoiceField(choices=SupportReplyTemplate.Kind.choices)
    body = forms.CharField(max_length=4000,widget=forms.Textarea(attrs={"rows":6}))
    is_active = forms.BooleanField(required=False,initial=True,label="Available in the composer")


@transaction.atomic
def save_template(user, data, pk=None, revision=None):
    _lock_provisioning()
    actor=fresh_actor(user)
    if not manages_support(actor):
        raise PermissionDenied
    form=ReplyTemplateForm(data)
    if not form.is_valid():
        raise ValidationError("Enter a valid title, audience and plain-text draft.")
    if pk is None:
        item=SupportReplyTemplate(updated_by=actor)
        action="created"
    else:
        item=get_object_or_404(SupportReplyTemplate.objects.select_for_update(),pk=pk)
        if str(item.revision)!=str(revision):
            raise ValidationError("This template changed. Reload it before saving.")
        # Never change an internal draft into a customer reply in place.
        if item.kind!=form.cleaned_data["kind"]:
            raise ValidationError("The audience cannot change. Create a separate template.")
        item.revision+=1
        action="updated"
    if form.cleaned_data["is_active"] and SupportReplyTemplate.objects.filter(kind=form.cleaned_data["kind"],is_active=True).exclude(pk=item.pk).count()>=30:
        raise ValidationError("Archive an existing active draft before activating another (30 per audience).")
    for key,value in form.cleaned_data.items():
        setattr(item,key,value)
    item.updated_by=actor
    item.save()
    InternalAuditEvent.objects.create(actor=getattr(actor,"employee_profile",None),
        category="support",action="support.template."+action,target_type="support_reply_template",
        target_id=str(item.pk),summary="Support draft library changed",
        metadata={"revision":item.revision,"active":item.is_active})
    return item


@internal_employee_required
@never_cache
@require_http_methods(["GET","POST"])
def reply_library(request):
    actor=fresh_actor(request.user)
    if not manages_support(actor):
        raise PermissionDenied
    edit=request.GET.get("edit","")
    if request.method=="POST":
        edit=request.POST.get("template_id","")
    item=None
    if edit:
        if not edit.isascii() or not edit.isdigit() or len(edit)>18:
            raise Http404("Template not found.")
        item=get_object_or_404(SupportReplyTemplate,pk=int(edit))
    initial={k:getattr(item,k) for k in ("title","kind","body","is_active")} if item else {"is_active":True}
    form=ReplyTemplateForm(request.POST if request.method=="POST" else None,initial=initial)
    if request.method=="POST" and form.is_valid():
        try:
            save_template(actor,request.POST,pk=item.pk if item else None,revision=request.POST.get("revision"))
        except (ValidationError,EmployeeManagementError) as exc:
            form.add_error(None,str(exc))
        else:
            messages.success(request,"Shared draft saved.")
            return redirect("internal_ops:support_reply_library")
    rows,nav=window(request,SupportReplyTemplate.objects.all(),("title","pk"),size=30)
    return render(request,"internal_ops/tickets/reply_library.html",dict(employee=getattr(actor,"employee_profile",None),
        is_internal_superuser=actor.is_superuser,active_nav="tickets",support_tab="library",
        can_manage_library=True,form=form,item=item,templates=rows,nav=nav,
        form_revision=request.POST.get("revision") if request.method=="POST" else item.revision if item else None))
