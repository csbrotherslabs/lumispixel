from urllib.parse import urlencode

from django import forms
from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, OuterRef, Q, Subquery, Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_GET

from apps.core.support_context import new_reply_token, reply_key, safe_related_url
from .decorators import internal_employee_required
from .customer_links import account_link
from .models import Department, EmployeeProfile, InternalAuditEvent, SupportTicket, SupportTicketComment, SupportTicketAttachment
from .support_attachments import create_support_attachment, validate_support_attachment
from .support_permissions import visible_tickets, manages_support, eligible_assignees, eligible_profile, can_access_ticket
from .support_notification_events import record_event, attempt_event

FINAL = [SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED]


def _actor(request):
    return getattr(request, "employee_profile", None)


def _audit(request, ticket, action, metadata=None):
    InternalAuditEvent.objects.create(actor=_actor(request), category=InternalAuditEvent.Category.SUPPORT,
        action=f"internal.ticket.{action}", target_type="support_ticket", target_id=ticket.reference,
        summary=f"Support ticket {action}", metadata={"superuser": request.user.is_superuser,
        "user_id": str(request.user.pk), **(metadata or {})})


def _version(ticket):
    return {"id": ticket.pk, "status": ticket.status, "priority": ticket.priority,
            "queue": ticket.queue_id, "assignee": ticket.assignee_id,
            "due": ticket.due_at.isoformat() if ticket.due_at else None,
            "updated": ticket.updated_at.isoformat()}


class TicketUpdateForm(forms.Form):
    status = forms.ChoiceField(choices=SupportTicket.Status.choices)
    priority = forms.ChoiceField(choices=SupportTicket.Priority.choices)
    queue = forms.ModelChoiceField(queryset=Department.objects.none(), required=False)
    assignee = forms.ModelChoiceField(queryset=EmployeeProfile.objects.none(), required=False)
    due_at = forms.DateTimeField(required=False)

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
def ticket_list(request):
    scope = visible_tickets(request.user)
    tickets = scope.select_related("requester", "assignee__user", "queue").defer("description")
    now = timezone.now()
    active = ~Q(status__in=FINAL)
    metrics = scope.aggregate(
        open_count=Count("pk", filter=Q(status=SupportTicket.Status.OPEN)),
        progress_count=Count("pk", filter=Q(status=SupportTicket.Status.IN_PROGRESS)),
        waiting_count=Count("pk", filter=Q(status=SupportTicket.Status.WAITING_CUSTOMER)),
        resolved_count=Count("pk", filter=Q(status=SupportTicket.Status.RESOLVED)),
        closed_count=Count("pk", filter=Q(status=SupportTicket.Status.CLOSED)),
        urgent_count=Count("pk", filter=active & Q(priority=SupportTicket.Priority.URGENT)),
        unassigned_count=Count("pk", filter=active & Q(assignee__isnull=True)),
        overdue_count=Count("pk", filter=active & Q(due_at__lt=now)),
    )
    first_reply = SupportTicketComment.objects.filter(ticket_id=OuterRef("pk"), is_internal=False).exclude(
        author_user_id=OuterRef("requester_id"), author_employee__isnull=True
    ).order_by("created_at", "pk").values("created_at")[:1]
    timing = scope.annotate(first_reply=Subquery(first_reply)).aggregate(
        avg_response=Avg(ExpressionWrapper(F("first_reply") - F("created_at"), output_field=DurationField())),
        avg_resolution=Avg(ExpressionWrapper(F("resolved_at") - F("created_at"), output_field=DurationField()),
                           filter=Q(status__in=FINAL, resolved_at__isnull=False)))
    q = request.GET.get("q", "").strip()[:200]
    status = request.GET.get("status", "all")
    priority = request.GET.get("priority", "all")
    mine = request.GET.get("mine") == "1"
    overdue = request.GET.get("overdue") == "1"
    unassigned = request.GET.get("unassigned") == "1"
    if q:
        tickets = tickets.filter(Q(reference__icontains=q) | Q(subject__icontains=q) | Q(requester__email__icontains=q) | Q(requester__first_name__icontains=q) | Q(requester__last_name__icontains=q))
    if status in SupportTicket.Status.values:
        tickets = tickets.filter(status=status)
    if priority in SupportTicket.Priority.values:
        tickets = tickets.filter(priority=priority)
    if mine:
        tickets = tickets.filter(assignee=_actor(request)) if _actor(request) else tickets.none()
    if overdue:
        tickets = tickets.filter(active, due_at__lt=now)
    if unassigned:
        tickets = tickets.filter(active, assignee__isnull=True)
    page = Paginator(tickets.order_by("-updated_at", "-pk"), 50).get_page(request.GET.get("page"))
    return render(request, "internal_ops/tickets/list.html", {
        "employee": _actor(request), "is_internal_superuser": request.user.is_superuser,
        "active_nav": "tickets", "tickets": page.object_list, "ticket_page": page,
        "query": q, "selected_status": status, "selected_priority": priority, "mine": mine, "overdue": overdue, "unassigned": unassigned,
        "status_choices": SupportTicket.Status.choices, "priority_choices": SupportTicket.Priority.choices,
        "page_query": urlencode({"q": q, "status": status, "priority": priority, "mine": int(mine), "overdue": int(overdue), "unassigned": int(unassigned)}),
        "avg_response_hours": round(timing["avg_response"].total_seconds()/3600, 1) if timing["avg_response"] is not None else None,
        "avg_resolution_hours": round(timing["avg_resolution"].total_seconds()/3600, 1) if timing["avg_resolution"] is not None else None,
        **metrics,
    })


@internal_employee_required(conceal_ineligible_assignment=True)
@never_cache
@require_http_methods(["GET", "POST"])
def ticket_detail(request, reference):
    ticket = get_object_or_404(visible_tickets(request.user).select_related("requester", "assignee__user", "queue"), reference=reference)
    actor = _actor(request)
    manager = manages_support(request.user)

    if request.method == "POST":
        action = request.POST.get("action")
        events = []
        try:
            with transaction.atomic():
                if action == "update":
                    from .employee_services import _lock_provisioning
                    _lock_provisioning()
                ticket = get_object_or_404(visible_tickets(request.user).select_for_update(), pk=ticket.pk)
                if action == "update":
                    # Legacy API submissions omit the version; browser forms always include it.
                    version = request.POST.get("version")
                    if version and signing.loads(version, salt="support.ticket.version") != _version(ticket):
                        raise ValidationError("This request changed. Review the current details and try again.")
                    if not manager:
                        # Routed specialists can collaborate but only support managers route or change controls.
                        raise PermissionDenied("Support management access is required.")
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
                    for field, value in form.cleaned_data.items():
                        setattr(ticket, field, value)
                    if old_status == SupportTicket.Status.CLOSED and ticket.status != old_status:
                        raise ValidationError("Closed requests cannot be reopened; create a new request.")
                    if ticket.status in FINAL:
                        if not ticket.resolved_at:
                            ticket.resolved_at = timezone.now()
                    else:
                        ticket.resolved_at = None
                    if _version(ticket) != old:
                        ticket.save(update_fields=["status", "priority", "queue", "assignee", "due_at", "resolved_at", "updated_at"])
                        _audit(request, ticket, "update", {"before": old, "after": _version(ticket)})
                        if old_status != ticket.status:
                            events.append(record_event(ticket, "status", old_status=old_status, status=ticket.status))
                        if old_assignee_id != ticket.assignee_id and ticket.assignee_id:
                            events.append(record_event(ticket, "assigned", old_assignee_id=old_assignee_id, assignee_id=ticket.assignee_id))
                    success = "Ticket updated."
                elif action in {"note", "reply"}:
                    nonce = None
                    if request.POST.get("reply_token"):
                        nonce = reply_key(request.user, ticket, f"staff_{action}", request.POST["reply_token"])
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
                        events.append(record_event(ticket, "staff_reply", comment=comment))
                    success = "Internal note added." if is_internal else "Reply sent to the customer thread."
                else:
                    raise ValidationError("Unknown support action.")
        except signing.BadSignature:
            messages.error(request, "Invalid ticket version. Reload the request.")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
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
        "ticket": ticket, "can_manage_support": manager,
        "customer_360_url": account_link(request.user,ticket.requester_id),
        "safe_related_url": safe_related_url(request, ticket.related_url),
        "staff_reply_token": new_reply_token(request.user, ticket, "staff_reply"),
        "staff_note_token": new_reply_token(request.user, ticket, "staff_note"),
        "ticket_version": signing.dumps(_version(ticket), salt="support.ticket.version"),
        "support_diagnostics": (InternalAuditEvent.objects.filter(category=InternalAuditEvent.Category.SUPPORT,
            action="support.intake.created", target_type="support_ticket", target_id=ticket.reference)
            .values_list("metadata", flat=True).first() or {}).get("diagnostics", {}),
        "employees": [profile for profile in eligible_assignees() if eligible_profile(profile)] if manager else [],
        "departments": Department.objects.filter(is_active=True) if manager else [],
        "status_choices": SupportTicket.Status.choices, "priority_choices": SupportTicket.Priority.choices,
        "public_comments": list(reversed(list(public_page.object_list))),
        "internal_comments": list(reversed(list(internal_page.object_list))),
        "public_page": public_page, "internal_page": internal_page,
        "initial_attachments": ticket.attachments.filter(comment__isnull=True),
    })
