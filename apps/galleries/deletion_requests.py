"""Shared gallery deletion intake. No approval, storage or deletion authority."""
from uuid import UUID

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from .account_views import available_invitations_for_user
from .activity import log_gallery_activity
from .models import Gallery, GalleryActivity, GalleryDeletionEvent, GalleryDeletionRequest
from .ownership import owner_ids, ownership_access_available


def _record(gallery, proposal, kind, actor=None):
    GalleryDeletionEvent.objects.create(request=proposal, kind=kind, actor_id=actor.pk if actor else None)
    log_gallery_activity(
        gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_UPDATED,
        title="Gallery deletion request " + kind, related_object=proposal, actor=actor,
        actor_type=GalleryActivity.ActorType.CLIENT if actor else GalleryActivity.ActorType.SYSTEM,
        metadata={"ownership_revision": proposal.ownership_revision},
    )


def _close(gallery, proposal, status, actor=None):
    proposal.status = status
    proposal.closed_at = timezone.now()
    proposal.save(update_fields=["status", "closed_at"])
    _record(gallery, proposal, status, actor)


def invalidate_deletion_request(gallery):
    """Called inside the roster mutation transaction with the gallery locked."""
    pending = GalleryDeletionRequest.objects.select_for_update().filter(
        gallery=gallery, status=GalleryDeletionRequest.Status.PENDING).first()
    if pending:
        _close(gallery, pending, GalleryDeletionRequest.Status.STALE)


def _owner_context(request, invitation_id):
    if (getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False) is not True
            or getattr(settings, "GALLERY_DELETION_REQUESTS_ENABLED", False) is not True
            or request.POST.getlist("confirm") != ["yes"] or not 0 < invitation_id < 2**63):
        raise Http404
    invite = get_object_or_404(available_invitations_for_user(request.user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invite.gallery_id)
    actor = get_object_or_404(get_user_model().objects.select_for_update(), pk=request.user.pk)
    if not actor.can_login or not ownership_access_available(gallery, actor):
        raise Http404
    get_object_or_404(available_invitations_for_user(actor).select_for_update(of=("self",)),
                      pk=invitation_id, gallery_id=gallery.pk)
    owners = owner_ids(gallery)
    if actor.pk not in owners:
        raise Http404
    return gallery, actor, sorted(map(str, owners))


def _receipt(proposal):
    return JsonResponse({"request_id": proposal.pk, "status": proposal.status})


@login_required
@require_POST
@never_cache
@csrf_protect
@transaction.atomic
def request_gallery_deletion(request, invitation_id):
    gallery, actor, snapshot = _owner_context(request, invitation_id)
    if request.POST.getlist("ownership_revision") != [str(gallery.ownership_revision)]:
        raise Http404
    try:
        submission, = request.POST.getlist("submission_id")
        key = UUID(submission)
    except ValueError:
        raise Http404 from None
    if key.version != 4:
        raise Http404
    requests = GalleryDeletionRequest.objects.select_for_update()
    previous = requests.filter(requester_id=actor.pk, submission_id=key).first()
    if previous:
        if (previous.gallery_id != gallery.pk or previous.gallery_public_id != gallery.public_id
                or previous.studio_id != gallery.photographer_id
                or previous.ownership_revision != gallery.ownership_revision or previous.owner_snapshot != snapshot):
            raise Http404
        return _receipt(previous)
    if requests.filter(gallery=gallery, status=GalleryDeletionRequest.Status.PENDING).exists():
        return JsonResponse({"error": "A request is already pending."}, status=409)
    proposal = GalleryDeletionRequest.objects.create(
        gallery=gallery, gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
        requester_id=actor.pk, submission_id=key, ownership_revision=gallery.ownership_revision,
        owner_snapshot=snapshot,
    )
    _record(gallery, proposal, GalleryDeletionEvent.Kind.OPENED, actor)
    return _receipt(proposal)


@login_required
@require_POST
@never_cache
@csrf_protect
@transaction.atomic
def withdraw_gallery_deletion(request, invitation_id, request_id):
    gallery, actor, _ = _owner_context(request, invitation_id)
    if not 0 < request_id < 2**63:
        raise Http404
    proposal = get_object_or_404(GalleryDeletionRequest.objects.select_for_update(),
        gallery=gallery, gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
        requester_id=actor.pk, pk=request_id)
    if proposal.status == GalleryDeletionRequest.Status.PENDING:
        _close(gallery, proposal, GalleryDeletionRequest.Status.WITHDRAWN, actor)
    elif proposal.status != GalleryDeletionRequest.Status.WITHDRAWN:
        raise Http404
    return _receipt(proposal)
