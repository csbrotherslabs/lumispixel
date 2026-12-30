"""Authorize a single or grouped export. The receiving app and delivery outcome are unknown."""
from tempfile import SpooledTemporaryFile
from uuid import UUID
from zipfile import ZIP_STORED, ZipFile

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
    values = request.POST.getlist("photo_ids")
    batch = "photo_ids" in request.POST
    if batch:
        if not 1 <= len(values) <= 10 or any(
                not v.isascii() or not v.isdigit() or len(v) > 19 or not 0 < int(v) < 2**63
                for v in values):
            return HttpResponseBadRequest("Select up to ten photos.")
        ids = [int(v) for v in values]
        if ids[0] != photo_id or len(ids) != len(set(ids)):
            return HttpResponseBadRequest("Invalid photo selection.")
    else:
        ids = [photo_id]
    gallery, policy, config, record = _scope(request, token, public_id)
    if _duplicate(gallery, record, operation):
        return HttpResponse(status=409)
    remaining = _check_limit(gallery, policy, config, record, len(ids))
    photos = [_photo(gallery, pk) for pk in ids]
    mark = social_mark(gallery, policy)
    # Process one source at a time. ZIP_STORED lets the browser slice the
    # authorized JPEGs directly without decompressing or exporting again.
    spans = []
    data = None
    try:
        if batch:
            data = SpooledTemporaryFile(max_size=8 * 1024 * 1024)
            with ZipFile(data, "w", compression=ZIP_STORED) as archive:
                for index, photo in enumerate(photos, 1):
                    with sharing_copy(photo, gallery, policy, remaining_downloads=remaining) as jpeg:
                        content = jpeg.getvalue()
                        archive.writestr(f"photo-{index:02d}.jpg", content)
                        spans.append(f"{data.tell() - len(content)}:{len(content)}")
                        del content
            data.seek(0)
        else:
            data = sharing_copy(photos[0], gallery, policy, remaining_downloads=remaining)
        with transaction.atomic():
            _lock_scope(gallery, record)
            current, rules, config, credential = _scope(request, token, public_id)
            if (current.pk != gallery.pk or current.photographer_id != gallery.photographer_id
                    or (record and credential.pk != record.pk)):
                raise Http404
            if _duplicate(current, credential, operation):
                return HttpResponse(status=409)
            remaining = _check_limit(current, rules, config, credential, len(ids))
            locked = {pk: _photo(current, pk, lock=True) for pk in sorted(ids)}
            if (social_mark(current, rules) != mark or
                    any(locked[p.pk].file.name != p.file.name for p in photos)):
                raise PermissionDenied
            for pk in ids:
                _record_export(request, current, credential, locked[pk], operation)
        response = FileResponse(data, as_attachment=True,
                                filename="photos.zip" if batch else "photo.jpg",
                                content_type="application/zip" if batch else "image/jpeg")
        data = None  # FileResponse now owns the stream.
    finally:
        if data is not None:
            data.close()
    if batch:
        response["X-Photo-Spans"] = ",".join(spans)
    response["X-Content-Type-Options"] = "nosniff"
    if remaining is not None:
        response["X-Downloads-Remaining"] = str(remaining - len(ids))
    return response


def _check_limit(gallery, policy, config, record, count):
    remaining = _remaining(gallery, config, record)
    if not photo_share_allowed(gallery, policy, remaining_downloads=remaining):
        raise PermissionDenied
    if remaining is not None and remaining < count:
        raise PermissionDenied
    return remaining


def _record_export(request, current, credential, live, operation):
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
