from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import FileResponse
from django.core.paginator import Paginator
from django.views.decorators.cache import never_cache
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.internal_ops.models import Department, EmployeeProfile, SupportTicket, SupportTicketAttachment, SupportTicketComment
from apps.internal_ops.support_attachments import create_support_attachment, validate_support_attachment
from apps.internal_ops.support_notifications import notify_customer_reply, notify_ticket_created

from .support_forms import SupportTicketIntakeForm


def _requester_type(user):
    if hasattr(user, "photographer_profile"):
        return "photographer"
    if hasattr(user, "client_profile"):
        return "client"
    return "customer"


def _has_internal_support_access(user):
    if user.is_superuser:
        return True
    employee = getattr(user, "employee_profile", None)
    return bool(employee and employee.can_access_internal)


@never_cache
@require_http_methods(["GET", "POST"])
def help_center(request):
    active_tab = "requests" if request.method == "GET" and request.GET.get("tab") == "requests" else "contact"
    submitted_reference = request.session.pop("support_ticket_reference", None)
    form = SupportTicketIntakeForm()

    if request.method == "POST":
        if not request.user.is_authenticated:
            messages.info(request, "Sign in to submit a LumisPixel support ticket so we can securely connect it to your account.")
            return redirect("accounts:login")

        form = SupportTicketIntakeForm(request.POST)
        upload = request.FILES.get("attachment")
        if upload:
            try:
                validate_support_attachment(upload)
            except ValidationError as exc:
                form.add_error(None, exc.messages[0])

        if form.is_valid():
            with transaction.atomic():
                ticket = form.save(commit=False)
                ticket.requester = request.user
                ticket.requester_type = _requester_type(request.user)
                ticket.queue = Department.objects.filter(code="customer-support", is_active=True).first()
                ticket.save()
                if upload:
                    create_support_attachment(ticket=ticket, upload=upload, user=request.user)
            # Notification delivery is deliberately outside the database
            # transaction: a mail outage must not roll back a valid ticket.
            notify_ticket_created(ticket)
            request.session["support_ticket_reference"] = ticket.reference
            return redirect("support_ticket_detail", reference=ticket.reference)

    recent_tickets = []
    ticket_page = None
    if request.user.is_authenticated and active_tab == "requests":
        tickets = SupportTicket.objects.filter(requester=request.user).order_by("-updated_at", "-pk")
        ticket_page = Paginator(tickets, 15).get_page(request.GET.get("page"))
        recent_tickets = ticket_page.object_list

    return render(request, "core/help_center.html", {
        "form": form,
        "submitted_reference": submitted_reference,
        "recent_tickets": recent_tickets,
        "active_tab": active_tab,
        "ticket_page": ticket_page,
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def support_ticket_detail(request, reference):
    ticket = get_object_or_404(
        SupportTicket.objects.select_related("assignee__user", "queue"),
        reference=reference,
        requester=request.user,
    )

    if request.method == "POST":
        body = request.POST.get("body", "").strip()
        upload = request.FILES.get("attachment")
        if not body and not upload:
            messages.error(request, "Enter a reply or attach a file before sending.")
        elif ticket.status == SupportTicket.Status.CLOSED:
            messages.error(request, "This ticket is closed and can no longer receive replies.")
        else:
            try:
                if upload:
                    validate_support_attachment(upload)
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
            else:
                with transaction.atomic():
                    comment = SupportTicketComment.objects.create(
                        ticket=ticket,
                        author_user=request.user,
                        body=body,
                        is_internal=False,
                    )
                    if upload:
                        create_support_attachment(ticket=ticket, comment=comment, upload=upload, user=request.user)
                    if ticket.status == SupportTicket.Status.WAITING_CUSTOMER:
                        ticket.status = SupportTicket.Status.OPEN
                        ticket.save(update_fields=["status", "updated_at"])
                # Persist the support conversation before attempting optional
                # notification delivery so SMTP cannot create a partial write.
                notify_customer_reply(ticket, comment)
                messages.success(request, "Your reply was sent to LumisPixel Support.")
                return redirect("support_ticket_detail", reference=ticket.reference)

    conversation = ticket.comments.filter(is_internal=False).select_related("author_employee__user", "author_user").prefetch_related("attachments")
    initial_attachments = ticket.attachments.filter(comment__isnull=True, is_internal=False)
    return render(request, "core/support_ticket_detail.html", {
        "ticket": ticket,
        "conversation": conversation,
        "initial_attachments": initial_attachments,
    })


@login_required
def support_attachment_download(request, reference, attachment_id):
    attachment = get_object_or_404(
        SupportTicketAttachment.objects.select_related("ticket", "uploaded_by_employee"),
        pk=attachment_id,
        ticket__reference=reference,
    )
    internal_access = _has_internal_support_access(request.user)
    if not internal_access:
        if attachment.ticket.requester_id != request.user.pk or attachment.is_internal:
            get_object_or_404(SupportTicketAttachment, pk=None)
    return FileResponse(
        attachment.file.open("rb"),
        as_attachment=True,
        filename=attachment.original_name,
        content_type=attachment.content_type or "application/octet-stream",
    )
