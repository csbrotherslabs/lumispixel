from datetime import timedelta

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core import signing
from django.db.models import Exists, OuterRef, Prefetch, Q, Value, BigIntegerField
from django.db.models.functions import Coalesce
from urllib.parse import urlencode
from django.utils import timezone
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError, PermissionDenied, SuspiciousFileOperation
from django.http import FileResponse, Http404, JsonResponse
from django.core.paginator import Paginator
from django.views.decorators.cache import never_cache
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.internal_ops.models import Department, InternalAuditEvent, SupportTicket, SupportTicketAttachment, SupportTicketComment
from apps.internal_ops.support_permissions import can_access_ticket
from apps.internal_ops.support_notification_events import record_event, attempt_event
from apps.internal_ops.support_sla import initialize as initialize_sla
from apps.internal_ops.support_lifecycle import apply_status
from apps.internal_ops.support_attachments import create_support_attachment, validate_support_attachment
from apps.internal_ops.support_notifications import notify_customer_reply, notify_ticket_created

from .support_forms import SupportTicketIntakeForm
from .support_context import diagnostics, new_submission_token, safe_related_url, submission_key, new_reply_token, reply_key

def _requester_type(user):
    if hasattr(user, "photographer_profile"):
        return "photographer"
    if hasattr(user, "client_profile"):
        return "client"
    return "customer"


@never_cache
@require_http_methods(["GET", "POST"])
def help_center(request):
    active_tab = "requests" if request.method == "GET" and request.GET.get("tab") == "requests" else "contact"
    submitted_reference = request.session.pop("support_ticket_reference", None)
    token = new_submission_token(request.user) if request.user.is_authenticated else ""
    workspace = request.session.get("support_workspace_context", {})
    initial_url = safe_related_url(request, request.META.get("HTTP_REFERER", ""))
    if workspace.get("uid") == str(request.user.pk) and 0 <= timezone.now().timestamp() - workspace.get("at", 0) <= 1800:
        initial_url = workspace.get("page") or initial_url
    form = SupportTicketIntakeForm(initial={"related_url": initial_url})

    if request.method == "POST":
        if not request.user.is_authenticated:
            messages.info(request, "Sign in to submit a LumisPixel support ticket so we can securely connect it to your account.")
            return redirect("accounts:login")

        posted_token = request.POST.get("submission_token", "")
        key = ""
        invalid_token = False
        if posted_token or settings.SUPPORT_REQUIRE_SIGNED_MUTATIONS:
            try:
                key = submission_key(request.user, posted_token)
                if not key:
                    raise signing.BadSignature("Invalid token")
                token = posted_token
            except signing.BadSignature:
                invalid_token = True
        data = request.POST.copy()
        data["related_url"] = safe_related_url(request, data.get("related_url", ""))
        form = SupportTicketIntakeForm(data)
        uploads = request.FILES.getlist("attachment")
        upload = uploads[0] if uploads else None
        if invalid_token:
            form.add_error(None, "Your submission expired. Please review and submit again.")
        if len(uploads) > 1:
            form.add_error(None, "Choose one attachment per request.")
        if upload:
            try:
                validate_support_attachment(upload)
            except ValidationError as exc:
                form.add_error(None, exc.messages[0])

        if form.is_valid():
            with transaction.atomic():
                # Serialize submissions from the same account across web workers.
                current = get_user_model().objects.select_for_update().get(pk=request.user.pk)
                if not current.is_active or not current.can_login:
                    raise PermissionDenied
                if key:
                    previous = SupportTicket.objects.filter(requester=request.user, submission_nonce=key).first()
                    if previous:
                        return redirect("support_ticket_detail", reference=previous.reference)
                    # Compatibility for valid tokens used just before the HC6 migration.
                    existing = InternalAuditEvent.objects.filter(
                        category=InternalAuditEvent.Category.SUPPORT,
                        action="support.intake.created",
                        created_at__gte=timezone.now() - timedelta(days=1),
                        metadata__submission_key=key,
                        metadata__requester_id=str(request.user.pk),
                    ).first()
                    if existing:
                        previous = SupportTicket.objects.filter(
                            reference=existing.target_id, requester=request.user).first()
                        if previous:
                            return redirect("support_ticket_detail", reference=previous.reference)
                ticket = form.save(commit=False)
                ticket.requester = request.user
                ticket.submission_nonce = key or None
                ticket.requester_type = _requester_type(request.user)
                ticket.queue = Department.objects.select_for_update().filter(code="customer-support", is_active=True).first()
                ticket.save()
                initialize_sla(ticket)
                if upload:
                    create_support_attachment(ticket=ticket, upload=upload, user=request.user)
                InternalAuditEvent.objects.create(
                    category=InternalAuditEvent.Category.SUPPORT,
                    action="support.intake.created", target_type="support_ticket",
                    target_id=ticket.reference, summary="Customer support request created",
                    metadata={"requester_id": str(request.user.pk), "submission_key": key,
                              "diagnostics": diagnostics(request, ticket.related_url)},
                )
                event = record_event(ticket, "created")
            attempt_event(event, notify_ticket_created)
            request.session.pop("support_workspace_context", None)
            messages.success(request, f"Request {ticket.reference} submitted. We will respond here.")
            return redirect("support_ticket_detail", reference=ticket.reference)

    recent_tickets = []
    ticket_page = None
    search = ""
    status_filter = "all"
    history_query = "tab=requests"
    if request.user.is_authenticated and active_tab == "requests":
        search = request.GET.get("q", "").strip()[:200]
        status_filter = request.GET.get("status", "all")
        if status_filter not in {"all", "active", *SupportTicket.Status.values}:
            status_filter = "all"
        tickets = SupportTicket.objects.filter(requester=request.user)
        if search:
            tickets = tickets.filter(Q(reference__icontains=search) | Q(subject__icontains=search) | Q(description__icontains=search))
        if status_filter == "active":
            tickets = tickets.exclude(status__in=[SupportTicket.Status.RESOLVED, SupportTicket.Status.CLOSED])
        elif status_filter != "all":
            tickets = tickets.filter(status=status_filter)
        staff_replies = SupportTicketComment.objects.filter(ticket_id=OuterRef("pk"), is_internal=False).exclude(
            author_user_id=request.user.pk, author_employee__isnull=True
        ).filter(Q(ticket__customer_last_read_at__isnull=True)
            | Q(created_at__gt=OuterRef("customer_last_read_at"))
            | Q(created_at=OuterRef("customer_last_read_at"), pk__gt=Coalesce(
                OuterRef("customer_last_read_comment_id"), Value(0), output_field=BigIntegerField())))
        tickets = tickets.annotate(has_unread=Exists(staff_replies)).order_by("-updated_at", "-pk")
        history_query = urlencode({"tab": "requests", "q": search, "status": status_filter})
        ticket_page = Paginator(tickets, 15).get_page(request.GET.get("page"))
        recent_tickets = ticket_page.object_list

    return render(request, "core/help_center.html", {
        "form": form,
        "submitted_reference": submitted_reference,
        "recent_tickets": recent_tickets,
        "active_tab": active_tab,
        "ticket_page": ticket_page,
        "search": search,
        "status_filter": status_filter,
        "status_choices": SupportTicket.Status.choices,
        "history_query": history_query,
        "submission_token": token,
        "automatic_page": initial_url,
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

    reply_body = ""
    reply_error = ""
    token = new_reply_token(request.user, ticket)
    reopen_token = new_reply_token(request.user, ticket, "reopen")
    if request.method == "POST":
        action = request.POST.get("action", "reply")
        if action == "privacy_request":
            # Dedicated signed action; no ticket reply, attachment or status mutation.
            from apps.internal_ops.iw13_governance import submit_privacy_request
            html = request.POST.get("presentation") == "html"
            def privacy_error(message):
                if html:
                    messages.error(request, message, extra_tags="privacy-intake")
                    return redirect("support_ticket_detail", reference=ticket.reference)
                return JsonResponse({"error": message}, status=400)
            try:
                reply_key(request.user, ticket, action, request.POST.get("reply_token", ""))
            except signing.BadSignature:
                return privacy_error("Invalid request token.")
            try:
                receipt = submit_privacy_request(request.user, kind=request.POST.get("kind"), ticket_id=ticket.pk)
            except ValueError:
                return privacy_error("Invalid privacy classification.")
            except PermissionDenied:
                if not html:
                    raise
                return privacy_error("Privacy request unavailable. Check your account verification or start a new primary support request.")
            if html:
                return redirect("support_ticket_detail", reference=ticket.reference)
            return JsonResponse({"receipt": str(receipt)}, status=202)
        posted_token = request.POST.get("reply_token", "")
        nonce = None
        if posted_token or settings.SUPPORT_REQUIRE_SIGNED_MUTATIONS:
            try:
                nonce = reply_key(request.user, ticket, action, posted_token)
                if action == "reply":
                    token = posted_token
                elif action == "reopen":
                    reopen_token = posted_token
            except signing.BadSignature:
                reply_error = "Your reply form expired. Please review and send again."
        reply_body = request.POST.get("body", "").strip()
        uploads = request.FILES.getlist("attachment")
        upload = uploads[0] if uploads else None
        if reply_error:
            pass
        elif action not in {"reply", "reopen"}:
            reply_error = "Unknown support action."
        elif len(reply_body) > 12000:
            reply_error = "Keep your reply within 12,000 characters."
        elif len(uploads) > 1:
            reply_error = "Choose one attachment per reply."
        elif action == "reply" and not reply_body and not upload:
            reply_error = "Enter a reply or attach a file before sending."
        elif action == "reopen" and upload:
            reply_error = "Reopen the request before adding an attachment."
        else:
            try:
                if upload:
                    validate_support_attachment(upload)
            except ValidationError as exc:
                reply_error = exc.messages[0]

        if not reply_error:
            with transaction.atomic():
                current = get_user_model().objects.select_for_update().get(pk=request.user.pk)
                if not current.is_active or not current.can_login:
                    raise PermissionDenied
                # Check current state under a row lock, not the stale GET state.
                ticket = get_object_or_404(SupportTicket.objects.select_for_update(),
                    pk=ticket.pk, requester=request.user)
                if nonce and ticket.comments.filter(submission_nonce=nonce, author_user=request.user).exists():
                    return redirect("support_ticket_detail", reference=ticket.reference)
                if ticket.status == SupportTicket.Status.CLOSED:
                    reply_error = "This request is closed. Start a new request if you need help."
                elif action == "reopen" and ticket.status != SupportTicket.Status.RESOLVED:
                    reply_error = "Only resolved requests can be reopened."
                else:
                    old_status = ticket.status
                    reopened = ticket.status == SupportTicket.Status.RESOLVED
                    comment = SupportTicketComment.objects.create(
                        ticket=ticket, author_user=request.user,
                        body="I still need help with this request." if action == "reopen" else reply_body,
                        is_internal=False, submission_nonce=nonce,
                    )
                    if upload:
                        create_support_attachment(ticket=ticket, comment=comment, upload=upload, user=request.user)
                    if ticket.status in {SupportTicket.Status.WAITING_CUSTOMER, SupportTicket.Status.RESOLVED}:
                        ticket.status = SupportTicket.Status.OPEN
                        apply_status(ticket,old_status)
                    ticket.save(update_fields=["status", "resolved_at", "resolution_reason", "escalated_at", "updated_at"])
                    if reopened:
                        InternalAuditEvent.objects.create(category=InternalAuditEvent.Category.SUPPORT,
                            action="support.customer.reopened", target_type="support_ticket",
                            target_id=ticket.reference, summary="Customer reopened resolved request",
                            metadata={"requester_id": str(request.user.pk)})
                    event = record_event(ticket, "customer_reply", comment=comment)
            if not reply_error:
                attempt_event(event, notify_customer_reply)
                messages.success(request, "Request reopened." if reopened else "Your reply was sent to LumisPixel Support.")
                return redirect("support_ticket_detail", reference=ticket.reference)

    # Latest page first; each page is displayed oldest-to-newest.
    visible = ticket.comments.filter(is_internal=False).order_by("-created_at", "-pk").prefetch_related(
        Prefetch("attachments", queryset=SupportTicketAttachment.objects.filter(is_internal=False, ticket=ticket)))
    conversation_page = Paginator(visible, 25).get_page(request.GET.get("page", 1))
    conversation = list(reversed(list(conversation_page.object_list)))
    for comment in conversation:
        comment.is_customer = comment.author_user_id == request.user.pk and not comment.author_employee_id
    if request.method == "GET" and conversation_page.number == 1 and conversation:
        newest = conversation[-1]
        SupportTicket.objects.filter(pk=ticket.pk, requester=request.user).filter(
            Q(customer_last_read_at__isnull=True) | Q(customer_last_read_at__lt=newest.created_at)
            | Q(customer_last_read_at=newest.created_at, customer_last_read_comment_id__isnull=True)
            | Q(customer_last_read_at=newest.created_at, customer_last_read_comment_id__lt=newest.pk)
        ).update(customer_last_read_at=newest.created_at, customer_last_read_comment_id=newest.pk)
    initial_attachments = ticket.attachments.filter(comment__isnull=True, is_internal=False).order_by("created_at","pk")[:25]
    from apps.internal_ops.iw13_models import PrivacyRequest
    privacy_eligible = bool(request.user.can_login and request.user.email_verified
        and request.user.account_status == request.user.AccountStatus.ACTIVE
        and not request.user.required_password_reset and not ticket.duplicate_of_id)
    privacy_receipt = (PrivacyRequest.objects.filter(source_ticket=ticket, subject=request.user)
        .values_list("pk", flat=True).first() if privacy_eligible else None)
    return render(request, "core/support_ticket_detail.html", {
        "ticket": ticket,
        "conversation": conversation,
        "conversation_page": conversation_page,
        "initial_attachments": initial_attachments,
        "reply_body": reply_body,
        "reply_error": reply_error,
        "reply_token": token,
        "reopen_token": reopen_token,
        "privacy_token": new_reply_token(request.user, ticket, "privacy_request") if privacy_eligible else "",
        "privacy_eligible": privacy_eligible,
        "privacy_receipt": privacy_receipt,
        "privacy_choices": PrivacyRequest.Kind.choices,
    })


@login_required
@never_cache
@require_http_methods(["GET"])
def support_attachment_download(request, reference, attachment_id):
    attachment = get_object_or_404(
        SupportTicketAttachment.objects.select_related("ticket", "uploaded_by_employee", "comment"),
        pk=attachment_id,
        ticket__reference=reference,
    )
    if attachment.comment_id and (attachment.comment.ticket_id != attachment.ticket_id or attachment.comment.is_internal != attachment.is_internal):
        get_object_or_404(SupportTicketAttachment, pk=None)
    current = get_user_model().objects.select_related("employee_profile__role","employee_profile__department").filter(pk=request.user.pk,is_active=True).first()
    if current is None:
        raise Http404("Attachment not available.")
    internal_access = can_access_ticket(current, attachment.ticket)
    if not internal_access:
        if not current.can_login or attachment.ticket.requester_id != current.pk or attachment.is_internal or (attachment.comment_id and attachment.comment.is_internal):
            get_object_or_404(SupportTicketAttachment, pk=None)
    try:
        if not attachment.file.name.startswith(f"support-attachments/{attachment.ticket.reference}/"):
            raise Http404("Attachment not available.")
        stream = attachment.file.open("rb")
    except (FileNotFoundError, SuspiciousFileOperation):
        raise Http404("Attachment not available.")
    response = FileResponse(
        stream,
        as_attachment=True,
        filename=attachment.original_name,
        content_type="application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Referrer-Policy"] = "no-referrer"
    return response
