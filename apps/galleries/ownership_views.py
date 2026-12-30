from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.urls import reverse
from .ownership_flags import management_enabled
from apps.accounts.erasure import account_erasure_under_review
from apps.notifications.services import notify_user
from apps.notifications.models import Notification
from django.views.decorators.http import require_GET, require_POST

from .account_views import available_invitations_for_user
from .ownership import ownership_access_available as _available
from .activity import log_gallery_activity
from django.views.decorators.cache import never_cache
from .deletion_ui import deletion_panel
from .deletion_requests import invalidate_deletion_request
from .invitation_views import _owned_gallery, _client_access_url
from .models import Gallery, GalleryActivity, GalleryClientOwner, GalleryInvitation, GalleryOwnershipNomination, AccessToken, GalleryOwnershipTransfer, GalleryOwnershipRelinquishment


def _review_url(gallery, pk):
    base = _client_access_url(gallery).split("#", 1)[0]
    return f"{base}&review={pk}#ownership-request-{pk}"


def _single_value(request, key):
    values = request.POST.getlist(key)
    if len(values) > 1:
        raise Http404
    return values[0] if values else ""


@login_required
@require_POST
@transaction.atomic
def nominate_owner(request, gallery_id, invitation_id):
    if not management_enabled() or not request.user.can_login:
        raise Http404
    gallery = _owned_gallery(request, gallery_id)
    destination = (reverse("galleries:ownership_roster", args=[gallery.pk])
                   if request.POST.get("source") == "roster" else _client_access_url(gallery))
    invitation = get_object_or_404(GalleryInvitation, gallery=gallery, pk=invitation_id)
    if invitation.status not in (GalleryInvitation.Status.PENDING, GalleryInvitation.Status.ACTIVE):
        raise Http404
    candidates = list(get_user_model().objects.filter(email__iexact=invitation.email, email_verified=True)[:2])
    if len(candidates) != 1 or not _available(gallery, candidates[0]):
        messages.error(request, "Ownership requires an active invitation and a verified client account.")
        return redirect(destination)
    user = get_object_or_404(get_user_model().objects.select_for_update(), pk=candidates[0].pk)
    if user.email.casefold() != invitation.email.casefold() or not _available(gallery, user) or account_erasure_under_review(user.pk):
        messages.error(request, "This client is not currently eligible to acquire ownership.")
        return redirect(destination)
    if GalleryClientOwner.objects.filter(gallery=gallery, user=user).exists():
        messages.info(request, "This client is already an owner.")
        return redirect(destination)
    nomination, created = GalleryOwnershipNomination.objects.get_or_create(
        gallery=gallery, user=user, defaults={"nominated_by": request.user})
    if created:
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Client ownership nominated", actor=request.user, related_object=nomination)
        notify_user(recipient=user, category=Notification.Category.GALLERY,
            title="Gallery ownership invitation", message="Your photographer has invited you to accept shared gallery ownership.",
            action_url=reverse("galleries:ownership_review", args=[invitation.pk]), action_label="Review ownership")
    elif nomination.status != GalleryOwnershipNomination.Status.PENDING:
        messages.info(request, "This nomination has already closed. Ownership is unchanged.")
        return redirect(destination)
    messages.info(request, "Ownership nomination recorded. The client must accept in their account.")
    return redirect(destination)


@login_required
@require_GET
@never_cache
def ownership_review(request, invitation_id):
    from apps.clients.models import ClientGalleryArchive
    from apps.clients.views import _prepare_gallery_cards
    from django.db.models import Exists, OuterRef

    scoped = available_invitations_for_user(request.user).filter(pk=invitation_id)
    archived = ClientGalleryArchive.objects.filter(user=request.user, gallery_id=OuterRef("gallery_id"))
    cards = _prepare_gallery_cards(scoped.annotate(is_archived=Exists(archived))[:1])
    if not cards or not _available(cards[0].gallery, request.user):
        raise Http404
    invitation = cards[0]
    nomination = GalleryOwnershipNomination.objects.filter(gallery=invitation.gallery, user=request.user).first()
    current_request = GalleryOwnershipRelinquishment.objects.filter(
        gallery=invitation.gallery, user=request.user, ownership_revision=invitation.gallery.ownership_revision,
        status=GalleryOwnershipRelinquishment.Status.PENDING,
    ).first()
    return render(request, "clients/gallery_ownership.html", {
        "deletion": deletion_panel(invitation.gallery, request.user, params=request.GET),
        "invitation": invitation, "nomination": nomination,
        "is_owner": GalleryClientOwner.objects.filter(gallery=invitation.gallery, user=request.user).exists(),
        "client_dashboard_shell": True,
        "ownership_enabled": management_enabled(),
        "owner_count": GalleryClientOwner.objects.filter(gallery=invitation.gallery).count(),
        "current_request": current_request,
        "outgoing_transfer": GalleryOwnershipTransfer.objects.filter(request=current_request).first() if current_request else None,
        "incoming_transfers": GalleryOwnershipTransfer.objects.filter(request__gallery=invitation.gallery, replacement=request.user, request__ownership_revision=invitation.gallery.ownership_revision, request__status=GalleryOwnershipRelinquishment.Status.PENDING).select_related("request"),
    })


@login_required
@require_POST
@transaction.atomic
def respond_ownership(request, invitation_id):
    if not management_enabled():
        raise Http404
    invitation = get_object_or_404(available_invitations_for_user(request.user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    user = get_object_or_404(get_user_model().objects.select_for_update(), pk=request.user.pk)
    if not _available(gallery, user) or not available_invitations_for_user(user).filter(pk=invitation.pk).exists():
        raise Http404
    nomination = get_object_or_404(GalleryOwnershipNomination.objects.select_for_update(), gallery=gallery, user=request.user)
    action = _single_value(request, "action")
    if action not in ("accept", "decline"):
        raise Http404
    if nomination.status == GalleryOwnershipNomination.Status.PENDING:
        if action == "accept":
            if account_erasure_under_review(user.pk):
                raise Http404
            _, created = GalleryClientOwner.objects.get_or_create(gallery=gallery, user=request.user,
                defaults={"designated_by": nomination.nominated_by})
            if created:
                Gallery.objects.filter(pk=gallery.pk).update(ownership_revision=F("ownership_revision") + 1)
                invalidate_deletion_request(gallery)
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
            action_url=_client_access_url(gallery), action_label="View client invitations")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)


@login_required
@require_GET
@never_cache
def ownership_roster(request, gallery_id):
    if not request.user.can_login:
        raise Http404
    gallery = get_object_or_404(Gallery, pk=gallery_id, photographer__user=request.user)
    return render(request, "galleries/ownership_roster.html", {
        "gallery": gallery,
        "deletion": deletion_panel(gallery, request.user, studio=True),
        "candidates": gallery.invitations.filter(
            status__in=(GalleryInvitation.Status.ACTIVE, GalleryInvitation.Status.PENDING)
        ).exclude(email__in=gallery.client_owners.values("user__email")).exclude(
            email__in=gallery.ownership_nominations.values("user__email")
        ).order_by("email", "pk")[:50] if management_enabled() else (),
        "owners": gallery.client_owners.select_related("user").order_by("designated_at", "pk"),
        "nominations": gallery.ownership_nominations.select_related("user").order_by("-created_at", "-pk"),
        "relinquishments": gallery.ownership_relinquishments.select_related("user", "transfer", "transfer__replacement").order_by("-created_at", "-pk"),
        "ownership_enabled": management_enabled(),
    })


@login_required
@require_POST
@transaction.atomic
def remove_personal_access(request, invitation_id):
    """Relinquish invited access, not gallery content or ownership."""
    if not management_enabled():
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    if not _available(gallery, user):
        raise Http404
    if GalleryClientOwner.objects.filter(gallery=gallery, user=user).exists():
        messages.error(request, "Registered owners must use the ownership relinquishment process.")
        return redirect("galleries:ownership_review", invitation_id=invitation.pk)
    if request.POST.getlist("confirm") != ["yes"]:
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
    if not management_enabled():
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    user = get_object_or_404(get_user_model().objects.select_for_update(), pk=user.pk)
    if not available_invitations_for_user(user).filter(pk=invitation.pk).exists():
        raise Http404
    if not _available(gallery, user) or request.POST.getlist("confirm") != ["yes"]:
        raise Http404
    get_object_or_404(GalleryClientOwner, gallery=gallery, user=user)
    record, created = GalleryOwnershipRelinquishment.objects.get_or_create(
        gallery=gallery, user=user, ownership_revision=gallery.ownership_revision,
        status=GalleryOwnershipRelinquishment.Status.PENDING)
    if created:
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Client requested ownership relinquishment", actor=user,
            actor_type=GalleryActivity.ActorType.CLIENT, related_object=record)
        notify_user(recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
            title="Ownership relinquishment requested",
            message="An owner requested relinquishment. Ownership remains unchanged pending governed review.",
            action_url=_review_url(gallery, record.pk), action_label="View client invitations")
    messages.info(request, "Your request is recorded. You remain an owner until governed review is completed.")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)


@login_required
@require_POST
@transaction.atomic
def propose_ownership_transfer(request, invitation_id):
    if not management_enabled():
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    user = get_object_or_404(get_user_model().objects.select_for_update(), pk=user.pk)
    if not available_invitations_for_user(user).filter(pk=invitation.pk).exists():
        raise Http404
    if not _available(gallery, user) or request.POST.getlist("confirm") != ["yes"]:
        raise Http404
    get_object_or_404(GalleryClientOwner, gallery=gallery, user=user)
    email = _single_value(request, "replacement_email").strip()
    candidates = list(get_user_model().objects.filter(email__iexact=email, email_verified=True)[:2])
    if len(candidates) != 1 or candidates[0].pk == user.pk or not _available(gallery, candidates[0]) or GalleryClientOwner.objects.filter(gallery=gallery, user=candidates[0]).exists():
        messages.error(request, "Choose an eligible invited client who is not already an owner.")
        return redirect("galleries:ownership_review", invitation_id=invitation.pk)
    replacement = candidates[0]
    if account_erasure_under_review(replacement.pk):
        messages.error(request, "Choose an eligible invited client who is not already an owner.")
        return redirect("galleries:ownership_review", invitation_id=invitation.pk)
    record, _ = GalleryOwnershipRelinquishment.objects.get_or_create(
        gallery=gallery, user=user, ownership_revision=gallery.ownership_revision,
        status=GalleryOwnershipRelinquishment.Status.PENDING)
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
    if not management_enabled():
        raise Http404
    user = request.user
    invitation = get_object_or_404(available_invitations_for_user(user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    user = get_object_or_404(get_user_model().objects.select_for_update(), pk=user.pk)
    if not available_invitations_for_user(user).filter(pk=invitation.pk).exists():
        raise Http404
    if not _available(gallery, user):
        raise Http404
    transfer = get_object_or_404(GalleryOwnershipTransfer.objects.select_for_update(),
        pk=transfer_id, replacement=user, request__gallery=gallery, request__ownership_revision=gallery.ownership_revision,
        request__status=GalleryOwnershipRelinquishment.Status.PENDING)
    action = _single_value(request, "action")
    if action not in ("accept", "decline"):
        raise Http404
    proposer = transfer.request.user
    if (not _available(gallery, proposer)
            or not GalleryClientOwner.objects.filter(gallery=gallery, user=proposer).exists()
            or GalleryClientOwner.objects.filter(gallery=gallery, user=user).exists()):
        raise Http404
    if action == "accept" and account_erasure_under_review(user.pk):
        raise Http404
    desired = GalleryOwnershipTransfer.Status.ACCEPTED if action == "accept" else GalleryOwnershipTransfer.Status.DECLINED
    if transfer.status not in (GalleryOwnershipTransfer.Status.PENDING, desired):
        raise Http404
    if transfer.status == GalleryOwnershipTransfer.Status.PENDING:
        transfer.status = desired
        transfer.responded_at = timezone.now()
        transfer.save(update_fields=["status", "responded_at"])
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
            title="Ownership transfer " + transfer.status, actor=user, actor_type=GalleryActivity.ActorType.CLIENT, related_object=transfer)
        notify_user(recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
            title="Ownership transfer response", message="A proposed replacement has responded. Governed review is still required.",
            action_url=_review_url(gallery, transfer.request_id), action_label="View client invitations")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)


def _close_relinquishment(record, actor, status):
    """Close the durable request exactly once while the gallery is locked."""
    record.status = status
    record.closed_at = timezone.now()
    record.closed_by = actor
    record.save(update_fields=["status", "closed_at", "closed_by"])
    log_gallery_activity(
        gallery=record.gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
        title="Ownership relinquishment " + status, actor=actor,
        actor_type=(GalleryActivity.ActorType.PHOTOGRAPHER
                    if actor.pk == record.gallery.photographer.user_id else GalleryActivity.ActorType.CLIENT),
        related_object=record, metadata={"ownership_revision": record.ownership_revision},
    )


def _notice_review_outcome(gallery, record, transfer):
    """Inbox rows are written in the same transaction; no external send."""
    participant_ids = {record.user_id}
    if transfer:
        participant_ids.add(transfer.replacement_id)
    for participant in get_user_model().objects.filter(pk__in=participant_ids):
        notify_user(
            recipient=participant, category=Notification.Category.GALLERY,
            title="Gallery ownership review update",
            message="An ownership request was " + record.get_status_display().lower() + ".",
            action_url=reverse("clients:gallery-library"), action_label="View galleries",
        )


@login_required
@require_POST
@transaction.atomic
def withdraw_ownership_relinquishment(request, invitation_id, request_id):
    if not management_enabled():
        raise Http404
    invitation = get_object_or_404(available_invitations_for_user(request.user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invitation.gallery_id)
    user = get_object_or_404(get_user_model().objects.select_for_update(), pk=request.user.pk)
    if (not available_invitations_for_user(user).filter(pk=invitation.pk).exists()
            or not _available(gallery, user) or request.POST.getlist("confirm") != ["yes"]):
        raise Http404
    record = get_object_or_404(GalleryOwnershipRelinquishment.objects.select_for_update(),
                               pk=request_id, gallery=gallery)
    transfer = GalleryOwnershipTransfer.objects.select_for_update().filter(request=record).first()
    is_requester = record.user_id == user.pk
    is_replacement = transfer is not None and transfer.replacement_id == user.pk
    if not (is_requester or is_replacement):
        raise Http404
    if record.status == GalleryOwnershipRelinquishment.Status.WITHDRAWN:
        return redirect("galleries:ownership_review", invitation_id=invitation.pk)
    if record.status != GalleryOwnershipRelinquishment.Status.PENDING:
        raise Http404
    if is_replacement and transfer.status != GalleryOwnershipTransfer.Status.ACCEPTED:
        raise Http404
    _close_relinquishment(record, user, GalleryOwnershipRelinquishment.Status.WITHDRAWN)
    _notice_review_outcome(gallery, record, transfer)
    notify_user(recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
        title="Gallery ownership request withdrawn", message="A participant withdrew an ownership request. No ownership changed.",
        action_url=_review_url(gallery, record.pk), action_label="View client invitations")
    messages.info(request, "Request withdrawn. Ownership has not changed.")
    return redirect("galleries:ownership_review", invitation_id=invitation.pk)


@login_required
@require_POST
@transaction.atomic
def review_ownership_relinquishment(request, gallery_id, request_id):
    """Independent photographer review; never execute without current client consent."""
    if not management_enabled():
        raise Http404
    gallery = _owned_gallery(request, gallery_id)
    record = get_object_or_404(GalleryOwnershipRelinquishment.objects.select_for_update(),
                               gallery=gallery, pk=request_id)
    transfer = GalleryOwnershipTransfer.objects.select_for_update().filter(request=record).first()
    action = _single_value(request, "action")
    if action not in ("approve", "reject") or request.POST.getlist("confirm") != ["yes"]:
        raise Http404
    # Bind review to the actual proposal, not a possibly obsolete roster page.
    if _single_value(request, "transfer_id") != (str(transfer.pk) if transfer else ""):
        raise Http404
    user_ids = {request.user.pk, record.user_id}
    if transfer:
        user_ids.add(transfer.replacement_id)
    users = {user.pk: user for user in get_user_model().objects.select_for_update()
             .filter(pk__in=user_ids).order_by("pk")}
    reviewer = users.get(request.user.pk)
    old_user = users.get(record.user_id)
    replacement = users.get(transfer.replacement_id) if transfer else None
    if (not reviewer or not reviewer.can_login or reviewer.pk == record.user_id
            or (transfer and reviewer.pk == transfer.replacement_id)
            or GalleryClientOwner.objects.filter(gallery=gallery, user=reviewer).exists()):
        raise Http404
    status = GalleryOwnershipRelinquishment.Status
    desired = status.EXECUTED if action == "approve" else status.REJECTED
    destination = (_review_url(gallery, record.pk) if request.POST.get("source") == "invitations"
                   else reverse("galleries:ownership_roster", args=[gallery.pk]))
    if record.status == desired:
        return redirect(destination)
    if record.status != status.PENDING:
        raise Http404
    if action == "approve":
        if record.ownership_revision != gallery.ownership_revision or not old_user or not _available(gallery, old_user):
            raise Http404
        owner = get_object_or_404(GalleryClientOwner, gallery=gallery, user=old_user)
        if transfer:
            if (transfer.status != GalleryOwnershipTransfer.Status.ACCEPTED or not transfer.responded_at or not replacement
                    or replacement.pk == old_user.pk or not _available(gallery, replacement)
                    or account_erasure_under_review(replacement.pk)
                    or GalleryClientOwner.objects.filter(gallery=gallery, user=replacement).exists()):
                raise Http404
            # Establish the replacement BEFORE removing the existing owner.
            GalleryClientOwner.objects.create(gallery=gallery, user=replacement, designated_by=reviewer)
        else:
            remaining = GalleryClientOwner.objects.filter(gallery=gallery).exclude(pk=owner.pk).select_related("user")
            if not any(_available(gallery, item.user) for item in remaining):
                raise Http404
        owner.delete()
        # A historic, still-pending nomination must not silently restore relinquished rights.
        GalleryOwnershipNomination.objects.filter(gallery=gallery, user=old_user,
            status=GalleryOwnershipNomination.Status.PENDING).update(
                status=GalleryOwnershipNomination.Status.DECLINED, responded_at=timezone.now())
        Gallery.objects.filter(pk=gallery.pk).update(ownership_revision=F("ownership_revision") + 1)
        invalidate_deletion_request(gallery)
    _close_relinquishment(record, reviewer, desired)
    _notice_review_outcome(gallery, record, transfer)
    messages.success(request, "Ownership review recorded.")
    return redirect(destination)
