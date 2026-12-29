"""Authorize a single export. The receiving app and delivery outcome are unknown."""
from uuid import UUID

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from apps.dashboard.tenant_integrity import consistent

from .activity import log_gallery_activity
from .analytics import track_gallery_event
from .models import (AccessToken, Gallery, GalleryActivity, GalleryAnalyticsEvent,
                     GalleryInvitation, GalleryPermission, GalleryPhoto, GallerySettings)
from .photo_downloads import sharing_copy
from .sharing_policy import photo_share_allowed
from apps.social_previews.watermarks import social_mark
from .views import _client_gallery_access, _delivery_configuration, _session_identifier


def _scope(request, token, public_id):
    if token is not None:
        record, _, gallery, policy, config = _client_gallery_access(token, request)
        return gallery, policy, config, record
    if not request.user.is_authenticated:
        raise Http404
    gallery = get_object_or_404(
        consistent(Gallery.objects.all()).select_related("photographer", "permissions", "sharing_preferences", "settings"),
        public_id=public_id, photographer__user=request.user,
        archived_at__isnull=True, deleted_at__isnull=True, status__in=["published", "delivered"],
    )
    policy, config = _delivery_configuration(gallery)
    return gallery, policy, config, None


def _photo(gallery, photo_id, *, lock=False):
    photos = consistent(GalleryPhoto.objects.all())
    if lock:
        photos = photos.select_for_update()
    return get_object_or_404(photos, gallery=gallery, photographer_id=gallery.photographer_id,
                             pk=photo_id, is_visible=True, status=GalleryPhoto.Status.COMPLETED)


def _remaining(gallery, config, record):
    # Photographer exports do not consume client quotas or inflate client analytics.
    if record is None or config.download_limit is None:
        return None
    used = GalleryAnalyticsEvent.objects.filter(
        gallery=gallery, visitor_identifier=record.token_hash,
        event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
    ).count()
    return max(0, config.download_limit - used)


def _duplicate(gallery, record, operation):
    if record is None:
        return GalleryActivity.objects.filter(
            gallery=gallery, actor_type=GalleryActivity.ActorType.PHOTOGRAPHER,
            event_type=GalleryActivity.EventType.PHOTO_DOWNLOADED, metadata__export_id=operation,
        ).exists()
    return GalleryAnalyticsEvent.objects.filter(
        gallery=gallery, visitor_identifier=record.token_hash, source="photo_export",
        event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD, metadata__export_id=operation,
    ).exists()


def _lock_scope(gallery, record):
    # Same serialization point as ordinary, original, and archive downloads.
    get_object_or_404(Gallery.objects.select_for_update(), pk=gallery.pk)
    GalleryPermission.objects.select_for_update().filter(gallery=gallery).first()
    GallerySettings.objects.select_for_update().filter(gallery=gallery).first()
    if record:
        get_object_or_404(GalleryInvitation.objects.select_for_update(),
                          pk=record.invitation_id, gallery=gallery)
        get_object_or_404(AccessToken.objects.select_for_update(),
                          pk=record.pk, invitation_id=record.invitation_id)


@never_cache
@require_POST
@csrf_protect
def export_photo(request, photo_id, token=None, public_id=None):
    if not settings.SOCIAL_PHOTO_EXPORTS_ENABLED:
        return HttpResponse(status=404)
    try:
        operation = str(UUID(request.headers.get("X-Photo-Export", "")))
    except ValueError:
        return HttpResponseBadRequest("Invalid export identifier.")
    gallery, policy, config, record = _scope(request, token, public_id)
    photo = _photo(gallery, photo_id)
    if _duplicate(gallery, record, operation):
        return HttpResponse(status=409)
    remaining = _remaining(gallery, config, record)
    if not photo_share_allowed(gallery, policy, remaining_downloads=remaining):
        raise PermissionDenied
    mark = social_mark(gallery, policy)
    # Storage I/O and rendering stay outside the quota critical section.
    data = sharing_copy(photo, gallery, policy, remaining_downloads=remaining)
    with transaction.atomic():
        _lock_scope(gallery, record)
        current, rules, config, credential = _scope(request, token, public_id)
        if (current.pk != gallery.pk or current.photographer_id != gallery.photographer_id
                or (record and credential.pk != record.pk)):
            raise Http404
        live = _photo(current, photo_id, lock=True)
        if live.file.name != photo.file.name or social_mark(current, rules) != mark:
            raise PermissionDenied
        if _duplicate(current, credential, operation):
            return HttpResponse(status=409)
        remaining = _remaining(current, config, credential)
        if not photo_share_allowed(current, rules, remaining_downloads=remaining):
            raise PermissionDenied
        metadata = {"export_id": operation, "purpose": "photo_export"}
        if credential:
            track_gallery_event(
                gallery=current, event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
                visitor_identifier=credential.token_hash, session_identifier=_session_identifier(request),
                user=request.user, photo=live, source="photo_export", metadata=metadata,
            )
            Gallery.objects.filter(pk=current.pk).update(download_count=F("download_count") + 1)
        log_gallery_activity(
            gallery=current, event_type=GalleryActivity.EventType.PHOTO_DOWNLOADED,
            actor=request.user, actor_type=(GalleryActivity.ActorType.CLIENT if credential
                                            else GalleryActivity.ActorType.PHOTOGRAPHER),
            title="Photo prepared for sharing", related_object=live, metadata=metadata,
        )
    response = FileResponse(data, as_attachment=True, filename="photo.jpg", content_type="image/jpeg")
    response["X-Content-Type-Options"] = "nosniff"
    if remaining is not None:
        response["X-Downloads-Remaining"] = str(remaining - 1)
    return response
