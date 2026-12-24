"""Shared gallery deletion intake and consent. No storage or deletion authority."""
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
from .deletion_ui import browser_result, invitation_review_url
from .models import Gallery, GalleryActivity, GalleryClientOwner, GalleryDeletionDecision, GalleryDeletionEvent, GalleryDeletionRequest
from .ownership import ownership_access_available


def _record(gallery, proposal, kind, actor=None):
    GalleryDeletionEvent.objects.create(request=proposal, kind=kind, actor_id=actor.pk if actor else None)
    log_gallery_activity(
        gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_UPDATED,
        title=("Asset removal request " if proposal.asset_scope is not None else "Gallery deletion request ") + kind, related_object=proposal, actor=actor,
        actor_type=(GalleryActivity.ActorType.SYSTEM if actor is None else
                    GalleryActivity.ActorType.PHOTOGRAPHER if actor.pk == gallery.photographer.user_id
                    else GalleryActivity.ActorType.CLIENT),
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
        gallery=gallery, status__in=GalleryDeletionRequest.OPEN_STATES).first()
    if pending:
        _close(gallery, pending, GalleryDeletionRequest.Status.STALE)


def _owner_context(request, invitation_id, *, lock_roster=False):
    if (getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False) is not True
            or getattr(settings, "GALLERY_DELETION_REQUESTS_ENABLED", False) is not True
            or request.POST.getlist("confirm") != ["yes"] or not 0 < invitation_id < 2**63):
        raise Http404
    invite = get_object_or_404(available_invitations_for_user(request.user), pk=invitation_id)
    gallery = get_object_or_404(Gallery.objects.select_for_update(), pk=invite.gallery_id)
    owners = frozenset(GalleryClientOwner.objects.select_for_update().filter(
        gallery=gallery).order_by("user_id").values_list("user_id", flat=True))
    if request.user.pk not in owners:
        raise Http404
    # Take account locks in a consistent order across galleries with overlapping owners.
    users = get_user_model().objects.select_for_update()
    if lock_roster:
        roster = {user.pk: user for user in users.filter(pk__in=owners).order_by("pk")}
        if roster.keys() != owners:
            raise Http404
        actor = roster[request.user.pk]
    else:
        roster = None
        actor = get_object_or_404(users, pk=request.user.pk)
    if not actor.can_login or not ownership_access_available(gallery, actor):
        raise Http404
    get_object_or_404(available_invitations_for_user(actor).select_for_update(of=("self",)),
                      pk=invitation_id, gallery_id=gallery.pk)
    return gallery, actor, sorted(map(str, owners)), roster


def _current(gallery, proposal, snapshot):
    """Recheck persisted identity and the full roster under the gallery lock."""
    return (bool(snapshot) and proposal.gallery_id == gallery.pk
            and proposal.gallery_public_id == gallery.public_id
            and proposal.studio_id == gallery.photographer_id
            and proposal.ownership_revision == gallery.ownership_revision
            and proposal.owner_snapshot == snapshot and str(proposal.requester_id) in snapshot)


def _stale_response(gallery, proposal):
    # Returning a response commits the invalidation. Raising Http404 would roll it back.
    if proposal.status in GalleryDeletionRequest.OPEN_STATES:
        _close(gallery, proposal, GalleryDeletionRequest.Status.STALE)
    return JsonResponse({"error": "Request unavailable."}, status=404)


def _receipt(proposal):
    data = {"request_id": proposal.pk, "status": proposal.status}
    if proposal.asset_scope is not None:
        from .asset_removal import fingerprint
        data.update(asset_kind=proposal.asset_scope["kind"], asset_ids=proposal.asset_scope["ids"],
                    asset_token=fingerprint(proposal.asset_scope))
    return JsonResponse(data)


@login_required
@require_POST
@never_cache
@csrf_protect
@browser_result
@transaction.atomic
def request_gallery_deletion(request, invitation_id, *, assets=False):
    from .asset_removal import submitted_scope
    gallery, actor, snapshot, _ = _owner_context(request, invitation_id)
    if request.POST.getlist("ownership_revision") != [str(gallery.ownership_revision)]:
        raise Http404
    try:
        submission, = request.POST.getlist("submission_id")
        key = UUID(submission)
    except ValueError:
        raise Http404 from None
    if key.version != 4:
        raise Http404
    scope = submitted_scope(request, gallery, assets=assets)
    requests = GalleryDeletionRequest.objects.select_for_update()
    previous = requests.filter(requester_id=actor.pk, submission_id=key).first()
    if previous:
        if previous.gallery_id != gallery.pk or previous.asset_scope != scope:
            raise Http404
        if not _current(gallery, previous, snapshot):
            return _stale_response(gallery, previous)
        return _receipt(previous)
    active = requests.filter(gallery=gallery, status__in=GalleryDeletionRequest.OPEN_STATES).first()
    if active:
        if _current(gallery, active, snapshot):
            return JsonResponse({"error": "A request is already pending."}, status=409)
        _close(gallery, active, GalleryDeletionRequest.Status.STALE)
    proposal = GalleryDeletionRequest.objects.create(
        gallery=gallery, gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
        requester_id=actor.pk, submission_id=key, ownership_revision=gallery.ownership_revision,
        owner_snapshot=snapshot, asset_scope=scope,
    )
    _record(gallery, proposal, GalleryDeletionEvent.Kind.OPENED, actor)
    return _receipt(proposal)


@login_required
@require_POST
@never_cache
@csrf_protect
@browser_result
@transaction.atomic
def withdraw_gallery_deletion(request, invitation_id, request_id):
    gallery, actor, snapshot, _ = _owner_context(request, invitation_id)
    if not 0 < request_id < 2**63:
        raise Http404
    proposal = get_object_or_404(GalleryDeletionRequest.objects.select_for_update(),
        gallery=gallery, gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
        requester_id=actor.pk, pk=request_id)
    if not _current(gallery, proposal, snapshot):
        return _stale_response(gallery, proposal)
    if proposal.status in GalleryDeletionRequest.OPEN_STATES:
        _close(gallery, proposal, GalleryDeletionRequest.Status.WITHDRAWN, actor)
    elif proposal.status != GalleryDeletionRequest.Status.WITHDRAWN:
        raise Http404
    return _receipt(proposal)


@login_required
@require_POST
@never_cache
@csrf_protect
@browser_result
@transaction.atomic
def decide_gallery_deletion(request, invitation_id, request_id):
    """Only validated unanimous decisions advance to independent review."""
    choices = request.POST.getlist("decision")
    if (len(choices) != 1 or choices[0] not in GalleryDeletionDecision.Choice.values
            or not 0 < request_id < 2**63):
        raise Http404
    choice = choices[0]
    gallery, actor, snapshot, roster = _owner_context(request, invitation_id, lock_roster=True)
    proposal = get_object_or_404(
        GalleryDeletionRequest.objects.select_for_update(), pk=request_id, gallery=gallery,
        gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
    )
    status = GalleryDeletionRequest.Status
    if not _current(gallery, proposal, snapshot):
        return _stale_response(gallery, proposal)
    if (request.POST.getlist("ownership_revision") != [str(gallery.ownership_revision)]
            or proposal.status not in (*GalleryDeletionRequest.OPEN_STATES, status.REJECTED)):
        raise Http404

    from .asset_removal import check_scope, resolve
    check_scope(request, proposal)
    if proposal.asset_scope is not None and choice == GalleryDeletionDecision.Choice.APPROVE:
        try:
            resolve(gallery, proposal.asset_scope)
        except Http404:
            return _stale_response(gallery, proposal)
    votes = dict(proposal.decisions.values_list("owner_id", "choice"))
    if actor.pk in votes:
        if votes[actor.pk] == choice:
            return _receipt(proposal)
        return JsonResponse({"error": "Decision already recorded."}, status=409)
    if proposal.status != status.PENDING or proposal.closed_at is not None:
        raise Http404

    votes[actor.pk] = choice
    unanimous = (bool(roster) and votes.keys() == roster.keys()
                 and all(value == GalleryDeletionDecision.Choice.APPROVE for value in votes.values()))
    if unanimous and not all(user.can_login and ownership_access_available(gallery, user)
                             for user in roster.values()):
        # Leave the final ballot uncast so the owner can retry after access is restored.
        return JsonResponse({"error": "Owner eligibility needs review."}, status=409)

    decision = proposal.decisions.create(owner_id=actor.pk, choice=choice)
    if choice == GalleryDeletionDecision.Choice.REJECT:
        _close(gallery, proposal, status.REJECTED, actor)
    else:
        log_gallery_activity(
            gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_UPDATED,
            title="Asset removal approval recorded" if proposal.asset_scope is not None else "Gallery deletion approval recorded", actor=actor,
            actor_type=GalleryActivity.ActorType.CLIENT, related_object=decision,
            metadata={"ownership_revision": proposal.ownership_revision, "request_id": proposal.pk},
        )
        if unanimous:
            proposal.status = status.REVIEW
            proposal.save(update_fields=["status"])
            _record(gallery, proposal, GalleryDeletionEvent.Kind.REVIEW)
            from apps.notifications.models import Notification
            from apps.notifications.services import notify_user
            if gallery.photographer.user_id not in roster:
                notify_user(
                    recipient=gallery.photographer.user, category=Notification.Category.GALLERY,
                    title="Content removal review" if proposal.asset_scope is not None else "Gallery deletion review",
                    message="All registered owners have approved. Review the request in Client Invitations.",
                    action_url=invitation_review_url(gallery.pk, proposal.pk), action_label="Review request",
                )
    return _receipt(proposal)


@login_required
@require_POST
@never_cache
@csrf_protect
@browser_result
@transaction.atomic
def withdraw_deletion_consent(request, invitation_id, request_id):
    """A prior approver can end the entire proposal, preserving all decision evidence."""
    gallery, actor, snapshot, _ = _owner_context(request, invitation_id)
    if not 0 < request_id < 2**63:
        raise Http404
    proposal = get_object_or_404(
        GalleryDeletionRequest.objects.select_for_update(), pk=request_id, gallery=gallery,
        gallery_public_id=gallery.public_id, studio_id=gallery.photographer_id,
    )
    if not _current(gallery, proposal, snapshot):
        return _stale_response(gallery, proposal)
    if (request.POST.getlist("ownership_revision") != [str(proposal.ownership_revision)]
            or not proposal.decisions.filter(owner_id=actor.pk, choice=GalleryDeletionDecision.Choice.APPROVE).exists()):
        raise Http404
    status = GalleryDeletionRequest.Status
    if proposal.status in GalleryDeletionRequest.OPEN_STATES:
        _close(gallery, proposal, status.REVOKED, actor)
    elif proposal.status != status.REVOKED or not proposal.events.filter(
            kind=GalleryDeletionEvent.Kind.REVOKED, actor_id=actor.pk).exists():
        raise Http404
    return _receipt(proposal)
