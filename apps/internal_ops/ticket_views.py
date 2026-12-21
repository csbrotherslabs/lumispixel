from django import forms
from django.conf import settings
from hashlib import sha256
from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_GET, require_POST

from apps.core.support_context import new_reply_token, reply_key, safe_related_url
from .decorators import internal_employee_required
from .customer_links import account_link
from .models import Department, EmployeeProfile, InternalAuditEvent, SupportTicket, SupportTicketComment, SupportTicketAttachment
from .support_attachments import create_support_attachment, validate_support_attachment
from .support_permissions import visible_tickets, manages_support, eligible_assignees, eligible_profile, can_access_ticket
from .support_notification_events import record_event, attempt_event
from .intelligence_contracts import fresh_actor
from .support_operations import command_context, directory_context
from .support_360 import ticket_context
from .employee_services import _lock_provisioning, EmployeeManagementError
from .support_lifecycle import apply_status, duplicate_target
from .support_sla import staff_replied
from .support_productivity import draft_context
from .iw13_safety import refer_ticket, referral_controls

FINAL = [SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED]


def _actor(request):
    return getattr(request, "employee_profile", None)


def _audit(request, ticket, action, metadata=None):
    metadata=dict(metadata or {})
    if isinstance(metadata.get("before"),dict) and isinstance(metadata.get("after"),dict):
        before,after=metadata["before"].copy(),metadata["after"].copy()
        metadata["resolution_reason_changed"]=before.pop("resolution_reason_hash",None)!=after.pop("resolution_reason_hash",None)
        metadata.update(before=before,after=after)
    InternalAuditEvent.objects.create(actor=_actor(request), category=InternalAuditEvent.Category.SUPPORT,
        action=f"internal.ticket.{action}", target_type="support_ticket", target_id=ticket.reference,
        summary=f"Support ticket {action}", metadata={"superuser": request.user.is_superuser,
        "user_id": str(request.user.pk), **(metadata or {})})


def _version(ticket):
    return {"id": ticket.pk, "status": ticket.status, "priority": ticket.priority,
            "queue": ticket.queue_id, "assignee": ticket.assignee_id,
            "due": ticket.due_at.isoformat() if ticket.due_at else None,
            "resolution_reason_hash": sha256(ticket.resolution_reason.encode()).hexdigest(), "duplicate_of": ticket.duplicate_of_id,
            "escalated": ticket.escalated_at.isoformat() if ticket.escalated_at else None,
            "updated": ticket.updated_at.isoformat()}


def safe_diagnostics(ticket,request):
    raw=(InternalAuditEvent.objects.filter(category="support",action="support.intake.created",
        target_type="support_ticket",target_id=ticket.reference).values_list("metadata",flat=True).first() or {})
    data=raw.get("diagnostics",{}) if isinstance(raw,dict) else {}
    if not isinstance(data,dict):
        return {}
    allowed={"browser":{"Edge","Opera","Firefox","Chrome","Safari","Unknown"},
        "os":{"Android","iOS","Windows","macOS","Linux","Unknown"},
        "device":{"Tablet","Mobile","Desktop","Unknown"}}
    result={key:value for key,values in allowed.items() if isinstance((value:=data.get(key)),str) and value in values}
    # Studio IDs can be sensitive tenant context; only preserve a bounded scalar.
    studio=data.get("studio_id")
    if type(studio) is int and 0<studio<2**63:
        result["studio_id"]=studio
    return result


def assignment_choices(ticket):
    # At most 50 eligible choices in the current queue, plus a preserved current
    # selection. A scoped endpoint searches other queues without loading all staff.
    rows=list(eligible_assignees().filter(department_id=ticket.queue_id).order_by("user__last_name","user__first_name","pk")[:50])
    if ticket.assignee_id and not any(p.pk==ticket.assignee_id for p in rows):
        existing=eligible_assignees().filter(pk=ticket.assignee_id,department_id=ticket.queue_id).first()
        if existing:
            rows.insert(0,existing)
    return rows


@internal_employee_required
@never_cache
@require_GET
def assignee_options(request,reference):
    actor=fresh_actor(request.user)
    if not manages_support(actor):
        raise PermissionDenied
    get_object_or_404(visible_tickets(actor).only("pk"),reference=reference)
    queue=request.GET.get("queue","")
    if not queue.isascii() or not queue.isdigit() or len(queue)>18:
        return JsonResponse({"results":[],"more":False})
    q=request.GET.get("q","").strip()[:100]
    rows=eligible_assignees().filter(department_id=int(queue))
    if q:
        rows=rows.filter(Q(employee_id__icontains=q)|Q(user__first_name__icontains=q)|Q(user__last_name__icontains=q))
    rows=list(rows.order_by("user__last_name","user__first_name","pk")[:51])
    return JsonResponse({"results":[{"id":str(p.pk),"label":p.user.display_name+" — "+p.employee_id} for p in rows[:50]],"more":len(rows)>50})


class TicketUpdateForm(forms.Form):
    status = forms.ChoiceField(choices=SupportTicket.Status.choices)
    priority = forms.ChoiceField(choices=SupportTicket.Priority.choices)
    queue = forms.ModelChoiceField(queryset=Department.objects.none(), required=False)
    assignee = forms.ModelChoiceField(queryset=EmployeeProfile.objects.none(), required=False)
    due_at = forms.DateTimeField(required=False)
    resolution_reason = forms.CharField(max_length=500, required=False)
    duplicate_reference = forms.CharField(max_length=16, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["queue"].queryset = Department.objects.filter(is_active=True)
        self.fields["assignee"].queryset = eligible_assignees()

    def clean(self):
        cleaned = super().clean()
        assignee, queue = cleaned.get("assignee"), cleaned.get("queue")
        if assignee and (not eligible_profile(assignee) or not queue or assignee.department_id != queue.pk):
            self.add_error("assignee", "Choose an eligible employee in the selected queue.")
        return cleaned


@internal_employee_required
@never_cache
@require_GET
def support_command(request):
    actor = fresh_actor(request.user)
    return render(request, "internal_ops/tickets/command.html", {
        "employee": getattr(actor, "employee_profile", None), "is_internal_superuser": actor.is_superuser,
        "active_nav": "tickets", "support_tab": "command", "can_manage_library":manages_support(actor), **command_context(actor, request.GET),
    })


@internal_employee_required
@never_cache
@require_GET
def ticket_list(request):
    actor = fresh_actor(request.user)
    context = directory_context(request,actor)
    can_bulk = manages_support(actor)
    if can_bulk:
        for ticket in context["tickets"]:
            if ticket.status not in FINAL and ticket.assignee_id is None and ticket.queue_id:
                ticket.bulk_token = signing.dumps(_version(ticket),salt="support.bulk.assign")
    return render(request, "internal_ops/tickets/list.html", {
        "employee": getattr(actor, "employee_profile", None), "is_internal_superuser": actor.is_superuser,
        "active_nav": "tickets", "support_tab": "directory", "can_bulk_assign":can_bulk, **context,
    })


@internal_employee_required
@never_cache
@require_POST
def bulk_assign(request):
    """Bounded all-or-nothing assignment of unowned tickets in a single queue."""
    if not manages_support(fresh_actor(request.user)):
        raise PermissionDenied
    tokens = request.POST.getlist("ticket_version")
    events = []
    try:
        if not 1 <= len(tokens) <= 20 or any(len(token)>4096 for token in tokens):
            raise ValidationError("Select between one and twenty tickets.")
        versions = [signing.loads(token,salt="support.bulk.assign",max_age=3600) for token in tokens]
        ids = [v["id"] for v in versions]
        if len(set(ids)) != len(ids):
            raise ValidationError("Duplicate selection.")
        with transaction.atomic():
            _lock_provisioning()
            actor = fresh_actor(request.user)
            if not manages_support(actor):
                raise PermissionDenied
            request.employee_profile = getattr(actor,"employee_profile",None)
            owner = eligible_assignees().filter(employee_id=request.POST.get("owner","").strip()[:32]).first()
            if not eligible_profile(owner):
                raise ValidationError("Choose an eligible employee ID.")
            tickets = list(visible_tickets(actor).filter(pk__in=ids).order_by("pk").select_for_update())
            expected = {v["id"]:v for v in versions}
            if len(tickets)!=len(ids) or any(_version(t)!=expected[t.pk] or t.status in FINAL or t.assignee_id
                    or t.queue_id!=owner.department_id for t in tickets):
                raise ValidationError("Selection changed or includes tickets outside the employee's queue. Reload and try again.")
            for ticket in tickets:
                before = _version(ticket)
                ticket.assignee=owner
                ticket.save(update_fields=["assignee","updated_at"])
                _audit(request,ticket,"update",{"before":before,"after":_version(ticket),"bulk":True})
                events.append(record_event(ticket,"assigned",old_assignee_id=None,assignee_id=owner.pk))
    except (signing.BadSignature,ValidationError,EmployeeManagementError,KeyError,TypeError) as exc:
        messages.error(request,"Bulk assignment was not applied. "+(str(exc) if isinstance(exc,ValidationError) else "Reload the directory and try again."))
    else:
        for event in events:
            attempt_event(event)
        messages.success(request,f"Assigned {len(events)} tickets.")
    return redirect("internal_ops:tickets")


@internal_employee_required(conceal_ineligible_assignment=True)
@never_cache
@require_http_methods(["GET", "POST"])
def ticket_detail(request, reference):
    current_user = fresh_actor(request.user)
    ticket = get_object_or_404(visible_tickets(current_user).select_related("requester", "assignee__user", "queue"), reference=reference)
    actor = getattr(current_user,"employee_profile",None)
    request.employee_profile = actor
    manager = manages_support(current_user)

    if request.method == "POST":
        action = request.POST.get("action")
        events = []
        try:
            with transaction.atomic():
                # All staff writes serialize with cooperating IW7 provisioning.
                _lock_provisioning()
                current_user = fresh_actor(request.user)
                actor = getattr(current_user, "employee_profile", None)
                request.employee_profile = actor
                manager = manages_support(current_user)
                ticket = get_object_or_404(visible_tickets(current_user).select_for_update(), pk=ticket.pk)
                if action == "update":
                    if not manager:
                        raise PermissionDenied("Support management access is required.")
                    # Legacy compatibility is explicit; production requires a current signed version.
                    version = request.POST.get("version")
                    if (version or settings.SUPPORT_REQUIRE_SIGNED_MUTATIONS) and (not version or len(version)>4096 or signing.loads(version, salt="support.ticket.version", max_age=3600) != _version(ticket)):
                        raise ValidationError("This request changed. Review the current details and try again.")
                    form = TicketUpdateForm(request.POST)
                    if not form.is_valid():
                        raise ValidationError([str(message) for errors in form.errors.values() for message in errors])
                    # Coordinate custom department retirement with queue routing.
                    selected_queue = form.cleaned_data.get("queue")
                    if selected_queue is not None:
                        current_queue = Department.objects.select_for_update().filter(pk=selected_queue.pk, is_active=True).first()
                        if current_queue is None:
                            raise ValidationError("The selected queue is no longer active.")
                        form.cleaned_data["queue"] = current_queue
                    old = _version(ticket)
                    old_status, old_assignee_id = ticket.status, ticket.assignee_id
                    for field in ("status", "priority", "queue", "assignee", "due_at"):
                        setattr(ticket, field, form.cleaned_data[field])
                    if old_status == "closed" and (ticket.status != old_status or ticket.queue_id != old["queue"] or ticket.assignee_id != old["assignee"]):
                        raise ValidationError("Closed requests cannot be reopened or rerouted.")
                    # Existing tokenless clients remain compatible; new browser
                    # finalization must include a reason for prospective evidence.
                    reason = form.cleaned_data["resolution_reason"]
                    if version and old_status not in FINAL and ticket.status in FINAL and not reason:
                        raise ValidationError("Enter a resolution reason before finalizing the request.")
                    if "duplicate_reference" in request.POST:
                        ticket.duplicate_of = duplicate_target(current_user,ticket,form.cleaned_data["duplicate_reference"])
                    apply_status(ticket,old_status,reason)
                    if _version(ticket) != old:
                        ticket.save(update_fields=["status", "priority", "queue", "assignee", "due_at", "resolved_at", "resolution_reason", "duplicate_of", "escalated_at", "updated_at"])
                        _audit(request, ticket, "update", {"before": old, "after": _version(ticket)})
                        if old_status != ticket.status:
                            events.append(record_event(ticket, "status", old_status=old_status, status=ticket.status))
                        if old_assignee_id != ticket.assignee_id and ticket.assignee_id:
                            events.append(record_event(ticket, "assigned", old_assignee_id=old_assignee_id, assignee_id=ticket.assignee_id))
                    success = "Ticket updated."
                elif action == "claim":
                    if not manager or not eligible_profile(actor):
                        raise PermissionDenied("Support management access is required.")
                    version=request.POST.get("version")
                    if not version or len(version)>4096 or signing.loads(version,salt="support.ticket.version",max_age=3600)!=_version(ticket):
                        raise ValidationError("This request changed. Reload before claiming.")
                    if ticket.status in FINAL or ticket.assignee_id or ticket.queue_id!=actor.department_id:
                        raise ValidationError("Only an unowned active ticket in your department can be claimed.")
                    before=_version(ticket)
                    ticket.assignee=actor
                    ticket.save(update_fields=["assignee","updated_at"])
                    _audit(request,ticket,"update",{"before":before,"after":_version(ticket),"claim":True})
                    events.append(record_event(ticket,"assigned",old_assignee_id=None,assignee_id=actor.pk))
                    success="Ticket assigned to you."
                elif action == "safety_referral":
                    version = request.POST.get("version")
                    if not version or len(version)>4096 or signing.loads(version, salt="support.ticket.version", max_age=3600) != _version(ticket):
                        raise ValidationError("This request changed. Review the current details and try again.")
                    try:
                        refer_ticket(current_user, ticket.pk, kind=request.POST.get("kind"))
                    except ValueError as exc:
                        raise ValidationError(str(exc)) from exc
                    success = "Concern referred to Trust & Safety."
                elif action == "escalate":
                    if not manager:
                        raise PermissionDenied("Support management access is required.")
                    version = request.POST.get("version")
                    if not version or len(version)>4096 or signing.loads(version,salt="support.ticket.version",max_age=3600) != _version(ticket):
                        raise ValidationError("This request changed. Review the current details and try again.")
                    reason = request.POST.get("reason","").strip()
                    if not reason or len(reason)>500 or ticket.status in FINAL or ticket.escalated_at:
                        raise ValidationError("An active, not-yet-escalated ticket and reason are required.")
                    ticket.escalated_at = timezone.now()
                    ticket.save(update_fields=["escalated_at","updated_at"])
                    _audit(request,ticket,"escalate",{"reason":reason})
                    events.append(record_event(ticket,"manual_escalation",at=ticket.escalated_at.isoformat()))
                    success = "Ticket escalated."
                elif action in {"note", "reply"}:
                    nonce = None
                    if request.POST.get("reply_token") or settings.SUPPORT_REQUIRE_SIGNED_MUTATIONS:
                        nonce = reply_key(request.user, ticket, f"staff_{action}", request.POST.get("reply_token",""))
                        if ticket.comments.filter(submission_nonce=nonce).exists():
                            return redirect("internal_ops:ticket_detail", reference=ticket.reference)
                    body = request.POST.get("body", "").strip()
                    uploads = request.FILES.getlist("attachment")
                    upload = uploads[0] if uploads else None
                    if len(body) > 12000 or len(uploads) > 1:
                        raise ValidationError("Use up to 12,000 characters and one attachment.")
                    if not body and not upload:
                        raise ValidationError("Enter a message or attach a file.")
                    if action == "reply" and ticket.status == SupportTicket.Status.CLOSED:
                        raise ValidationError("Closed requests cannot receive customer-visible replies.")
                    if upload:
                        validate_support_attachment(upload)
                    is_internal = action == "note"
                    comment = SupportTicketComment.objects.create(ticket=ticket, author_employee=actor,
                        author_user=request.user if actor is None else None, body=body, is_internal=is_internal, submission_nonce=nonce)
                    if upload:
                        create_support_attachment(ticket=ticket, comment=comment, upload=upload,
                            user=request.user if actor is None else None, employee=actor, is_internal=is_internal)
                    _audit(request, ticket, action, {"attachment": bool(upload), "comment_id": comment.pk})
                    if not is_internal:
                        if ticket.status not in FINAL:
                            ticket.status = SupportTicket.Status.WAITING_CUSTOMER
                        ticket.save(update_fields=["status", "updated_at"])
                        staff_replied(ticket,comment.created_at)
                        events.append(record_event(ticket, "staff_reply", comment=comment))
                    success = "Internal note added." if is_internal else "Reply sent to the customer thread."
                else:
                    raise ValidationError("Unknown support action.")
        except signing.BadSignature:
            messages.error(request, "Invalid ticket version. Reload the request.")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        except EmployeeManagementError:
            messages.error(request, "Support changes are temporarily unavailable. Try again.")
        else:
            for event in events:
                attempt_event(event)
            messages.success(request, success)
        return redirect("internal_ops:ticket_detail", reference=ticket.reference)

    _audit(request, ticket, "view")
    comments = ticket.comments.select_related("author_employee__user", "author_user").prefetch_related(
        Prefetch("attachments", queryset=SupportTicketAttachment.objects.filter(ticket=ticket)))
    public_page = Paginator(comments.filter(is_internal=False).order_by("-created_at", "-pk"), 25).get_page(request.GET.get("public_page", 1))
    internal_page = Paginator(comments.filter(is_internal=True).order_by("-created_at", "-pk"), 25).get_page(request.GET.get("internal_page", 1))
    return render(request, "internal_ops/tickets/detail.html", {
        "employee": actor, "is_internal_superuser": request.user.is_superuser, "active_nav": "tickets",
        "ticket": ticket, "can_manage_support": manager, "support_tab": "detail",
        **ticket_context(request.user, ticket), **draft_context(),
        **referral_controls(current_user, ticket.pk),
        "can_claim": bool(manager and eligible_profile(actor) and ticket.status not in FINAL and not ticket.assignee_id and ticket.queue_id==actor.department_id),
        "customer_360_url": account_link(request.user,ticket.requester_id),
        "safe_related_url": safe_related_url(request, ticket.related_url),
        "staff_reply_token": new_reply_token(request.user, ticket, "staff_reply"),
        "staff_note_token": new_reply_token(request.user, ticket, "staff_note"),
        "ticket_version": signing.dumps(_version(ticket), salt="support.ticket.version"),
        "duplicate_reference": (ticket.duplicate_of.reference if ticket.duplicate_of_id and visible_tickets(request.user).filter(pk=ticket.duplicate_of_id).exists() else ""),
        "support_diagnostics": safe_diagnostics(ticket,request),
        "employees": assignment_choices(ticket) if manager else [],
        "current_assignee_unavailable": bool(ticket.assignee_id and (not eligible_profile(ticket.assignee) or ticket.assignee.department_id!=ticket.queue_id)) if manager else False,
        "departments": Department.objects.filter(is_active=True) if manager else [],
        "status_choices": SupportTicket.Status.choices, "priority_choices": SupportTicket.Priority.choices,
        "public_comments": list(reversed(list(public_page.object_list))),
        "internal_comments": list(reversed(list(internal_page.object_list))),
        "public_page": public_page, "internal_page": internal_page,
        "initial_attachments": ticket.attachments.filter(comment__isnull=True).order_by("created_at","pk")[:25],
    })
