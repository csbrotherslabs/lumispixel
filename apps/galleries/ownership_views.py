from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .account_views import available_invitations_for_user
from .activity import log_gallery_activity
from .invitation_views import _owned_gallery, _client_access_url
from .models import Gallery, GalleryActivity, GalleryClientOwner, GalleryInvitation, GalleryOwnershipNomination, GalleryPermission


def _available(gallery, user):
    return (user.email_verified and user.has_client_profile and
            user.client_profile.onboarding_completed and
            available_invitations_for_user(user).filter(gallery=gallery).exists() and
            not GalleryPermission.objects.filter(gallery=gallery, view_gallery=False).exists())


@login_required
@require_POST
@transaction.atomic
def nominate_owner(request, gallery_id, invitation_id):
    gallery = _owned_gallery(request, gallery_id)
    invitation = get_object_or_404(GalleryInvitation, gallery=gallery, pk=invitation_id)
    candidates = list(get_user_model().objects.filter(email__iexact=invitation.email, email_verified=True)[:2])
    if len(candidates) != 1 or not _available(gallery, candidates[0]):
        messages.error(request, "Ownership requires an active invitation and a verified client account.")
        return redirect(_client_access_url(gallery))
    user = candidates[0]
    if GalleryClientOwner.objects.filter(gallery=gallery, user=user).exists():
        messages.info(request, "This client is already an owner.")
        return redirect(_client_access_url(gallery))
    nomination, created = GalleryOwnershipNomination.objects.get_or_create(
        gallery=gallery, user=user, defaults={"nominated_by": request.user})
    if created:
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Client ownership nominated", actor=request.user, related_object=nomination)
    messages.info(request, "Ownership nomination recorded. The client must accept in their account.")
    return redirect(_client_access_url(gallery))


@login_required
@require_GET
def ownership_review(request, invitation_id):
    invitation = get_object_or_404(available_invitations_for_user(request.user), pk=invitation_id)
    if not _available(invitation.gallery, request.user):
        raise Http404
    nomination = GalleryOwnershipNomination.objects.filter(gallery=invitation.gallery, user=request.user).first()
    return render(request, "clients/gallery_ownership.html", {
        "invitation": invitation, "nomination": nomination,
        "is_owner": GalleryClientOwner.objects.filter(gallery=invitation.gallery, user=request.user).exists(),
        "client_dashboard_shell": True,
    })


@login_required
@require_POST
@transaction.atomic
def respond_ownership(request, invitation_id):
    invitation = get_object_or_404(available_invitations_for_user(request.user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    if not _available(gallery, request.user):
        raise Http404
    nomination = get_object_or_404(GalleryOwnershipNomination.objects.select_for_update(), gallery=gallery, user=request.user)
    action = request.POST.get("action")
    if action not in ("accept", "decline"):
        raise Http404
    if nomination.status == GalleryOwnershipNomination.Status.PENDING:
        if action == "accept":
            _, created = GalleryClientOwner.objects.get_or_create(gallery=gallery, user=request.user,
                defaults={"designated_by": nomination.nominated_by})
            if created:
                Gallery.objects.filter(pk=gallery.pk).update(ownership_revision=F("ownership_revision") + 1)
            nomination.status = GalleryOwnershipNomination.Status.ACCEPTED
        else:
            nomination.status = GalleryOwnershipNomination.Status.DECLINED
        nomination.responded_at = timezone.now()
        nomination.save(update_fields=["status", "responded_at"])
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Client ownership " + nomination.status, actor=request.user,
            actor_type=GalleryActivity.ActorType.CLIENT, related_object=nomination)
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)
