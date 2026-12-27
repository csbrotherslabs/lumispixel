from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import Http404, JsonResponse
from django.utils.timesince import timesince
from django.views.decorators.cache import never_cache
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import PhotographerProfile

from .activity import log_gallery_activity
from .models import AccessToken, Gallery, GalleryActivity, GalleryInvitation
from .services import GalleryInvitationDeliveryError, send_gallery_invitation_email


def _client_access_url(gallery):
    return f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=client-access#invite-client"


def _owned_gallery(request, gallery_id):
    profile = PhotographerProfile.objects.filter(user=request.user).first()
    if not profile:
        raise Http404
    return get_object_or_404(Gallery.objects.select_for_update(), pk=gallery_id, photographer=profile)


def _issue_and_email(request, invitation):
    """Queue a replacement while preserving existing valid links."""
    gallery = invitation.gallery
    if invitation.status == GalleryInvitation.Status.DISABLED or gallery.deleted_at or gallery.archived_at or gallery.status not in {Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED}:
        raise GalleryInvitationDeliveryError("Gallery is not available for delivery")
    token_record, raw_token = AccessToken.issue(invitation, expires_at=gallery.expires_at)
    from apps.notifications.intents import require_email
    require_email(event_key=f"gallery.invite:{invitation.pk}:{token_record.pk}",
        recipients=[invitation.email], kind="gallery.invite")
    try:
        gallery_url = send_gallery_invitation_email(
            request,
            invitation=invitation,
            raw_token=raw_token,
        )
    except GalleryInvitationDeliveryError:
        token_record.revoked_at = timezone.now()
        token_record.save(update_fields=["revoked_at"])
        raise

    # Previous valid links remain usable until verified client activation or explicit revocation.
    return token_record, gallery_url


@login_required
@require_POST
@transaction.atomic
def prepare_client_gallery_invitation(request, gallery_id):
    gallery = _owned_gallery(request, gallery_id)
    redirect_url = _client_access_url(gallery)
    if gallery.deleted_at or gallery.archived_at or gallery.status not in {Gallery.Status.DRAFT, Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED}:
        messages.error(request, "Restore this gallery before adding clients.")
        return redirect(redirect_url)

    name = request.POST.get("client_name", "").strip()
    email = request.POST.get("email", "").strip().lower()
    try:
        validate_email(email)
        if not name or len(name) > 160:
            raise ValidationError("Invalid client name")
    except ValidationError:
        messages.error(request, "Enter a client name and email address.")
        return redirect(redirect_url)

    invitation, created = GalleryInvitation.objects.select_for_update().get_or_create(
        gallery=gallery,
        email__iexact=email,
        defaults={"client_name": name, "email": email, "status": GalleryInvitation.Status.NOT_SENT},
    )
    if not created:
        invitation.client_name = name
        invitation.save(update_fields=["client_name"])

    if gallery.status == Gallery.Status.DRAFT:
        messages.success(request, f"{name} added. No email sent; publish the gallery, then send invitations.")
        return redirect(redirect_url)

    try:
        _issue_and_email(request, invitation)
    except GalleryInvitationDeliveryError:
        messages.error(
            request,
            "The invitation was prepared, but the email could not be sent. Please try again.",
        )
        return redirect(redirect_url)

    invitation.status = GalleryInvitation.Status.ACTIVE if invitation.status == GalleryInvitation.Status.ACTIVE else GalleryInvitation.Status.PENDING
    invitation.save(update_fields=["status"])
    if not created:
        invitation.resent_at = timezone.now()
        invitation.save(update_fields=["resent_at"])
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.CLIENT_INVITED,
        description=f"A secure gallery invitation was queued for {name}.",
        actor=request.user,
        related_object=invitation,
        metadata={"client": name, "delivery": "email"},
    )
    messages.success(request, f"Gallery invitation queued for {email}.")
    return redirect(redirect_url)


@login_required
@require_POST
@transaction.atomic
def resend_client_gallery_invitation(request, gallery_id, invitation_id):
    gallery = _owned_gallery(request, gallery_id)
    redirect_url = _client_access_url(gallery)
    invitation = get_object_or_404(GalleryInvitation.objects.select_for_update(), pk=invitation_id, gallery=gallery)

    if gallery.status not in {Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED}:
        messages.error(request, "Publish the gallery before resending a client invitation.")
        return redirect(redirect_url)
    if invitation.status == GalleryInvitation.Status.DISABLED:
        messages.error(request, "Enable this invitation before resending it.")
        return redirect(redirect_url)

    first_send = invitation.status == GalleryInvitation.Status.NOT_SENT
    try:
        _issue_and_email(request, invitation)
    except GalleryInvitationDeliveryError:
        messages.error(request, "The email could not be sent. Saved invitees remain unsent; existing secure links remain valid.")
        return redirect(redirect_url)

    invitation.status = GalleryInvitation.Status.ACTIVE if invitation.status == GalleryInvitation.Status.ACTIVE else GalleryInvitation.Status.PENDING
    invitation.resent_at = timezone.now()
    invitation.save(update_fields=["status", "resent_at"])
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.CLIENT_INVITED,
        description=f"A fresh secure gallery invitation was queued for {invitation.client_name}.",
        actor=request.user,
        related_object=invitation,
        metadata={"client": invitation.client_name, "delivery": "email", "resent": True},
    )
    messages.success(request, f"Gallery invitation queued for {invitation.email}.")
    return redirect(redirect_url)


@login_required
@require_POST
@transaction.atomic
def send_saved_gallery_invitations(request, gallery_id):
    gallery = _owned_gallery(request, gallery_id)
    if gallery.status not in {Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED} or gallery.deleted_at or gallery.archived_at:
        messages.error(request, "Publish the gallery before sending saved invitations.")
        return redirect(_client_access_url(gallery))
    sent = failed = 0
    for invitation in gallery.invitations.select_for_update().filter(status=GalleryInvitation.Status.NOT_SENT).order_by("pk"):
        try:
            _issue_and_email(request, invitation)
        except GalleryInvitationDeliveryError:
            failed += 1
            continue
        invitation.status = GalleryInvitation.Status.ACTIVE if invitation.status == GalleryInvitation.Status.ACTIVE else GalleryInvitation.Status.PENDING
        invitation.save(update_fields=["status"])
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.CLIENT_INVITED,
            description=f"A secure gallery invitation was queued for {invitation.client_name}.",
            actor=request.user, related_object=invitation,
            metadata={"client": invitation.client_name, "delivery": "email"})
        sent += 1
    if sent:
        messages.success(request, f"Queued {sent} gallery invitation(s).")
    if failed:
        messages.error(request, f"{failed} invitation(s) could not be sent. They remain saved for retry.")
    if not sent and not failed:
        messages.info(request, "No unsent invitations remain.")
    return redirect(_client_access_url(gallery))


@never_cache
@login_required
@require_GET
def invitation_activity(request, gallery_id):
    """Read only the displayed invitation activity for the gallery's photographer."""
    from apps.dashboard.tenant_integrity import consistent

    ids = request.GET.getlist("id")
    if not 1 <= len(ids) <= 100 or any(
        not value.isascii() or not value.isdigit() or len(value) > 19 or not 0 < int(value) < 2**63
        for value in ids
    ):
        raise Http404
    gallery = get_object_or_404(
        consistent(Gallery.objects.all()).only("pk"), pk=gallery_id,
        photographer__user=request.user, deleted_at__isnull=True, archived_at__isnull=True,
    )
    invitations = GalleryInvitation.objects.filter(
        gallery=gallery, pk__in=ids, status__in=(GalleryInvitation.Status.PENDING, GalleryInvitation.Status.ACTIVE),
    ).only("pk", "status", "last_access_at")
    now = timezone.now()
    return JsonResponse({"rows": [
        {"id": str(row.pk), "status": row.status, "label": row.get_status_display(),
         "access": f"{timesince(row.last_access_at, now)} ago" if row.last_access_at else "Never"}
        for row in invitations
    ]})
