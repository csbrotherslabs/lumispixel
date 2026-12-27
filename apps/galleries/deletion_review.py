"""Independent review of a specific unanimous proposal. No external I/O before commit."""
from datetime import date

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from apps.accounts.models import ClientProfile, PhotographerProfile
from .activity import log_gallery_activity
from .deletion_ui import browser_result
from .deletion_requests import _close, _current, _receipt, _stale_response
from .models import (
    Gallery, GalleryActivity, GalleryClientOwner, GalleryDeletionDecision, GalleryDeletionRequest,
    GalleryInvitation, GalleryOwnershipNomination, GalleryOwnershipRelinquishment,
    GalleryPermission, GalleryPhoto,
)
from .ownership import ownership_access_available
from .storage_cleanup import CleanupConflict, enqueue_gallery_storage_cleanup


def _blocked():
    return JsonResponse({"error": "Gallery deletion is blocked. Review the request and retention requirements."},
                        status=409)


def _locked_ids(rows):
    return list(rows.select_for_update().order_by("pk").values_list("pk", flat=True))


def _privacy_hold(gallery, participants):
    from apps.internal_ops.iw13_models import ComplianceObligation, GovernanceStatus, PrivacyRequest
    from apps.visual_search.models import (
        BiometricDeletionDiscoveryCandidate, FaceDeletionReview, PhotographerDeletionAssessment,
    )

    if ComplianceObligation.objects.filter(hold_active=True, data_class__in=["", "gallery", "biometric"]).exists():
        return True
    if PrivacyRequest.objects.filter(subject_id__in=participants,
            status__in=[GovernanceStatus.OPEN, GovernanceStatus.REVIEW]).exists():
        return True
    return any(model.objects.filter(gallery=gallery).exists() for model in (
        FaceDeletionReview, PhotographerDeletionAssessment, BiometricDeletionDiscoveryCandidate))


def _dependencies_block(gallery, participants):
    if (_privacy_hold(gallery, participants) or gallery.orders.exists()
            or gallery.multipart_uploads.filter(completed_at=None, aborted_at=None).exists()
            or gallery.ownership_nominations.filter(status=GalleryOwnershipNomination.Status.PENDING).exists()
            or gallery.ownership_relinquishments.filter(ownership_revision=gallery.ownership_revision,
                status=GalleryOwnershipRelinquishment.Status.PENDING).exists()):
        return True
    # The gallery cleanup ledger covers photo objects and generated covers.
    # Preserve references to additional assets until their cleanup is supported.
    if (gallery.albums.exclude(cover_image="").exists() or gallery.store_products.exclude(image="").exists()
            or Gallery.objects.filter(pk=gallery.pk, settings__studio_logo__gt="").exists()):
        return True
    photos = list(gallery.photos.select_for_update().order_by("pk").values_list("status", "file", "photographer_id"))
    return any(state != GalleryPhoto.Status.COMPLETED or not name or studio != gallery.photographer_id
               for state, name, studio in photos)


def _valid_consent(gallery, proposal, owners, users):
    decisions = dict(proposal.decisions.select_for_update().order_by("owner_id").values_list("owner_id", "choice"))
    if (not owners or decisions.keys() != owners
            or any(v != GalleryDeletionDecision.Choice.APPROVE for v in decisions.values())
            or set(proposal.events.select_for_update().values_list("kind", flat=True)) != {"opened", "review"}):
        return False
    _locked_ids(ClientProfile.objects.filter(user_id__in=owners))
    _locked_ids(GalleryInvitation.objects.filter(gallery=gallery))
    _locked_ids(GalleryPermission.objects.filter(gallery=gallery))
    return all(users[pk].can_login and ownership_access_available(gallery, users[pk]) for pk in owners)


@login_required
@require_POST
@never_cache
@csrf_protect
@browser_result
def review_gallery_deletion(request, public_id, request_id):
    actions = request.POST.getlist("action")
    if (getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False) is not True
            or getattr(settings, "GALLERY_DELETION_REQUESTS_ENABLED", False) is not True
            or request.POST.getlist("confirm") != ["yes"] or not 0 < request_id < 2**63
            or actions not in (["execute"], ["decline"], ["set_retention"])):
        raise Http404
    execute = actions == ["execute"]
    if execute and (getattr(settings, "GALLERY_DELETION_EXECUTION_ENABLED", False) is not True
                    or request.POST.getlist("retention_confirmed") != ["yes"]):
        raise Http404
    studio = get_object_or_404(PhotographerProfile, user=request.user)
    try:
        with transaction.atomic():
            return _review(request, studio, public_id, request_id, execute)
    except (ProtectedError, CleanupConflict):
        # Catch outside the savepoint so all ledger and audit writes roll back.
        return _blocked()


def _review(request, studio, public_id, request_id, execute):
    from apps.internal_ops.employee_services import EmployeeManagementError, _lock_provisioning

    if execute:
        # Serialize with IW13 hold changes and privacy intake before locking users.
        try:
            _lock_provisioning()
        except EmployeeManagementError:
            return _blocked()
    gallery = Gallery.objects.select_for_update().filter(public_id=public_id, photographer=studio).first()
    owners = set()
    if gallery:
        owners = set(GalleryClientOwner.objects.select_for_update().filter(
            gallery=gallery).order_by("user_id").values_list("user_id", flat=True))
    participants = owners | {request.user.pk}
    users = {u.pk: u for u in get_user_model().objects.select_for_update().filter(
        pk__in=participants).order_by("pk")}
    reviewer = users.get(request.user.pk)
    if (users.keys() != participants or reviewer.pk in owners or not reviewer.can_login
            or not reviewer.email_verified or reviewer.account_status != reviewer.AccountStatus.ACTIVE
            or not PhotographerProfile.objects.select_for_update().filter(pk=studio.pk, user=reviewer).exists()):
        raise Http404
    proposal = get_object_or_404(GalleryDeletionRequest.objects.select_for_update(),
        pk=request_id, gallery_public_id=public_id, studio_id=studio.pk)
    if (reviewer.pk == proposal.requester_id or str(reviewer.pk) in proposal.owner_snapshot
            or request.POST.getlist("ownership_revision") != [str(proposal.ownership_revision)]):
        raise Http404
    status = GalleryDeletionRequest.Status
    from .asset_removal import check_scope, remove_selection, resolve
    check_scope(request, proposal)
    desired = status.EXECUTED if execute else status.DECLINED
    if request.POST.get("action") != "set_retention" and proposal.status == desired and proposal.events.filter(kind=desired, actor_id=reviewer.pk).exists():
        return _receipt(proposal)
    if (not gallery or proposal.gallery_id != gallery.pk or proposal.status != status.REVIEW
            or proposal.closed_at is not None):
        raise Http404
    if not _current(gallery, proposal, sorted(map(str, owners))):
        return _stale_response(gallery, proposal)
    if request.POST.get("action") == "set_retention":
        return _set_retention(request, gallery, proposal, reviewer)
    if not execute:
        _close(gallery, proposal, desired, reviewer)
        return _receipt(proposal)
    if request.POST.getlist("gallery_name") != [gallery.name]:
        raise Http404
    if (_retained(gallery) or not _valid_consent(gallery, proposal, owners, users)
            or _dependencies_block(gallery, participants)):
        return _blocked()
    if proposal.asset_scope is not None:
        try:
            selected = resolve(gallery, proposal.asset_scope)
        except Http404:
            return _stale_response(gallery, proposal)
        if proposal.asset_scope["kind"] == "photos":
            names = [p.file.name for p in selected]
            if (len(set(names)) != len(names) or gallery.cover_image.name in names
                    or GalleryPhoto.objects.filter(file__in=names).exclude(pk__in=proposal.asset_scope["ids"]).exists()):
                return _blocked()
    proposal.cleared_retention_until = gallery.retention_until
    proposal.save(update_fields=["cleared_retention_until"])
    _close(gallery, proposal, desired, reviewer)
    if proposal.asset_scope is not None:
        remove_selection(gallery, proposal, selected)
        return _receipt(proposal)
    enqueue_gallery_storage_cleanup([gallery])
    from .deletion_guard import delete_reviewed_gallery
    delete_reviewed_gallery(gallery, proposal)
    return _receipt(proposal)


def _retained(gallery):
    # A schedule is never execution authority. Retain through the entire local date.
    return (gallery.retention_type != Gallery.RetentionType.UNTIL_DATE
            or gallery.retention_until is None or gallery.retention_until >= timezone.localdate()
            or gallery.scheduled_deletion_at is not None)


def _set_retention(request, gallery, proposal, reviewer):
    try:
        raw, = request.POST.getlist("retention_until")
        until = date.fromisoformat(raw)
    except ValueError:
        raise Http404 from None
    if (raw != until.isoformat() or until < timezone.localdate()
            or gallery.retention_type not in (Gallery.RetentionType.INDEFINITE, Gallery.RetentionType.UNTIL_DATE)
            or gallery.scheduled_deletion_at is not None
            or (gallery.retention_until and until < gallery.retention_until)):
        return _blocked()
    if gallery.retention_type != Gallery.RetentionType.UNTIL_DATE or gallery.retention_until != until:
        gallery.retention_type = Gallery.RetentionType.UNTIL_DATE
        gallery.retention_until = until
        gallery.save(update_fields=["retention_type", "retention_until", "updated_at"])
        log_gallery_activity(
            gallery=gallery, actor=reviewer, event_type=GalleryActivity.EventType.SETTINGS_CHANGED,
            related_object=proposal, title="Gallery retention date set",
            metadata={"retention_until": until.isoformat()},
        )
    return _receipt(proposal)
