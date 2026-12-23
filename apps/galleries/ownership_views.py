from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from django.conf import settings
from apps.notifications.services import notify_user
from apps.notifications.models import Notification
from django.views.decorators.http import require_GET, require_POST

from .account_views import available_invitations_for_user
from .activity import log_gallery_activity
from .invitation_views import _owned_gallery, _client_access_url
from .models import Gallery, GalleryActivity, GalleryClientOwner, GalleryInvitation, GalleryOwnershipNomination, GalleryPermission, AccessToken, GalleryOwnershipTransfer, GalleryOwnershipRelinquishment


def _available(gallery, user):
    return (user.is_active and user.account_status == user.AccountStatus.ACTIVE and user.email_verified and user.has_client_profile and
            user.client_profile.onboarding_completed and
            available_invitations_for_user(user).filter(gallery=gallery).exists() and
            not GalleryPermission.objects.filter(gallery=gallery, view_gallery=False).exists())


@login_required
@require_POST
@transaction.atomic
def nominate_owner(request, gallery_id, invitation_id):
    if not getattr(settings, 'GALLERY_OWNERSHIP_MANAGEMENT_ENABLED', False) or not request.user.can_login:
        raise Http404
    gallery = _owned_gallery(request, gallery_id)
    invitation = get_object_or_404(GalleryInvitation, gallery=gallery, pk=invitation_id)
    if invitation.status not in (GalleryInvitation.Status.PENDING, GalleryInvitation.Status.ACTIVE):
        raise Http404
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
        notify_user(recipient=user, category=Notification.Category.GALLERY,
            title="Gallery ownership invitation", message="Your photographer has invited you to accept shared gallery ownership.",
            action_url=reverse("galleries:ownership_review", args=[invitation.pk]), action_label="Review ownership")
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
        "ownership_enabled": getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False),
        "owner_count": GalleryClientOwner.objects.filter(gallery=invitation.gallery).count(),
        "outgoing_transfer": GalleryOwnershipTransfer.objects.filter(request__gallery=invitation.gallery, request__user=request.user, request__ownership_revision=invitation.gallery.ownership_revision).first(),
        "incoming_transfers": GalleryOwnershipTransfer.objects.filter(request__gallery=invitation.gallery, replacement=request.user, request__ownership_revision=invitation.gallery.ownership_revision).select_related("request"),
    })


@login_required
@require_POST
@transaction.atomic
def respond_ownership(request, invitation_id):
    if not getattr(settings, 'GALLERY_OWNERSHIP_MANAGEMENT_ENABLED', False):
        raise Http404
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
        notify_user(recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
            title="Gallery ownership response", message="A client has responded to an ownership nomination.",
            action_url=reverse("galleries:ownership_roster", args=[gallery.pk]), action_label="View ownership")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)


@login_required
@require_GET
def ownership_roster(request, gallery_id):
    if not request.user.can_login:
        raise Http404
    gallery = get_object_or_404(Gallery, pk=gallery_id, photographer__user=request.user)
    return render(request, "galleries/ownership_roster.html", {
        "gallery": gallery,
        "owners": gallery.client_owners.select_related("user").order_by("designated_at", "pk"),
        "nominations": gallery.ownership_nominations.select_related("user").order_by("-created_at", "-pk"),
        "relinquishments": gallery.ownership_relinquishments.select_related("user", "transfer", "transfer__replacement").order_by("-created_at", "-pk"),
        "ownership_enabled": getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False),
    })


@login_required
@require_POST
@transaction.atomic
def remove_personal_access(request, invitation_id):
    """Relinquish invited access, not gallery content or ownership."""
    if not getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False):
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    if not _available(gallery, user):
        raise Http404
    if GalleryClientOwner.objects.filter(gallery=gallery, user=user).exists():
        messages.error(request, "Registered owners must use the ownership relinquishment process.")
        return redirect("galleries:ownership_review", invitation_id=invitation.pk)
    if request.POST.get("confirm") != "yes":
        raise Http404
    invitations = list(GalleryInvitation.objects.select_for_update().filter(
        gallery=gallery, email__iexact=user.email))
    ids = [item.pk for item in invitations]
    GalleryInvitation.objects.filter(pk__in=ids).update(status=GalleryInvitation.Status.DISABLED)
    AccessToken.objects.filter(invitation_id__in=ids, revoked_at__isnull=True).update(revoked_at=timezone.now())
    nomination = GalleryOwnershipNomination.objects.filter(gallery=gallery, user=user,
        status=GalleryOwnershipNomination.Status.PENDING).first()
    if nomination:
        nomination.status = GalleryOwnershipNomination.Status.DECLINED
        nomination.responded_at = timezone.now()
        nomination.save(update_fields=["status", "responded_at"])
    log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
        title="Client relinquished invited access", actor=user, actor_type=GalleryActivity.ActorType.CLIENT,
        related_object=invitation)
    notify_user(recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
        title="Client removed gallery access", message="A client relinquished their invited gallery access.",
        action_url=_client_access_url(gallery), action_label="View client access")
    messages.success(request, "Gallery removed from your account. No photographs were deleted.")
    return redirect("clients:gallery-library")


@login_required
@require_POST
@transaction.atomic
def request_ownership_relinquishment(request, invitation_id):
    """Record a request only; never reduce the approval quorum here."""
    if not getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False):
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    if not _available(gallery, user) or request.POST.get("confirm") != "yes":
        raise Http404
    owner = get_object_or_404(GalleryClientOwner, gallery=gallery, user=user)
    from .models import GalleryOwnershipRelinquishment
    record, created = GalleryOwnershipRelinquishment.objects.get_or_create(
        gallery=gallery, user=user, ownership_revision=gallery.ownership_revision)
    if created:
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Client requested ownership relinquishment", actor=user,
            actor_type=GalleryActivity.ActorType.CLIENT, related_object=record)
        notify_user(recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
            title="Ownership relinquishment requested",
            message="An owner requested relinquishment. Ownership remains unchanged pending governed review.",
            action_url=reverse("galleries:ownership_roster", args=[gallery.pk]), action_label="View ownership")
    messages.info(request, "Your request is recorded. You remain an owner until governed review is completed.")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)


@login_required
@require_POST
@transaction.atomic
def propose_ownership_transfer(request, invitation_id):
    if not getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False):
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    if not _available(gallery, user) or request.POST.get("confirm") != "yes":
        raise Http404
    get_object_or_404(GalleryClientOwner, gallery=gallery, user=user)
    email = request.POST.get("replacement_email", "").strip()
    candidates = list(get_user_model().objects.filter(email__iexact=email, email_verified=True)[:2])
    if len(candidates) != 1 or candidates[0].pk == user.pk or not _available(gallery, candidates[0]) or GalleryClientOwner.objects.filter(gallery=gallery, user=candidates[0]).exists():
        messages.error(request, "Choose an eligible invited client who is not already an owner.")
        return redirect("galleries:ownership_review", invitation_id=invitation.pk)
    replacement = candidates[0]
    record, _ = GalleryOwnershipRelinquishment.objects.get_or_create(
        gallery=gallery, user=user, ownership_revision=gallery.ownership_revision)
    transfer, created = GalleryOwnershipTransfer.objects.get_or_create(request=record, defaults={"replacement": replacement})
    if transfer.replacement_id != replacement.pk:
        messages.error(request, "A transfer already exists for this ownership revision.")
        return redirect("galleries:ownership_review", invitation_id=invitation.pk)
    if created:
        target = available_invitations_for_user(replacement).filter(gallery=gallery).first()
        if target is None:
            raise Http404
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Ownership transfer proposed", actor=user, actor_type=GalleryActivity.ActorType.CLIENT, related_object=transfer)
        notify_user(recipient=replacement, category=Notification.Category.GALLERY,
            title="Gallery ownership transfer invitation", message="An owner has proposed transferring ownership to you.",
            action_url=reverse("galleries:ownership_review", args=[target.pk]), action_label="Review transfer")
    messages.info(request, "Transfer proposal recorded. Ownership remains unchanged.")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)


@login_required
@require_POST
@transaction.atomic
def respond_ownership_transfer(request, invitation_id, transfer_id):
    if not getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False):
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    if not _available(gallery, user):
        raise Http404
    transfer = get_object_or_404(GalleryOwnershipTransfer.objects.select_for_update(),
        pk=transfer_id, replacement=user, request__gallery=gallery, request__ownership_revision=gallery.ownership_revision)
    action = request.POST.get("action")
    if action not in ("accept", "decline"):
        raise Http404
    if not GalleryClientOwner.objects.filter(gallery=gallery, user_id=transfer.request.user_id).exists() or GalleryClientOwner.objects.filter(gallery=gallery, user=user).exists():
        raise Http404
    if transfer.status == GalleryOwnershipTransfer.Status.PENDING:
        transfer.status = GalleryOwnershipTransfer.Status.ACCEPTED if action == "accept" else GalleryOwnershipTransfer.Status.DECLINED
        transfer.responded_at = timezone.now()
        transfer.save(update_fields=["status", "responded_at"])
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Ownership transfer " + transfer.status, actor=user, actor_type=GalleryActivity.ActorType.CLIENT, related_object=transfer)
        notify_user(recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
            title="Ownership transfer response", message="A proposed replacement has responded. Governed review is still required.",
            action_url=reverse("galleries:ownership_roster", args=[gallery.pk]), action_label="View ownership")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)
