"""Studio-only settings for an already scoped gallery."""
from urllib.parse import urlsplit

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.core.templatetags.social_preview import _approved_path
from apps.galleries.activity import log_gallery_activity
from apps.galleries.models import Gallery, GalleryActivity, GalleryPermission
from apps.galleries.sharing_policy import active

from .links import gallery_url
from .models import SharingPreference

FIELDS = ("share_gallery", "show_title", "show_cover", "allow_photo_sharing")


def revision(policy, prefs):
    return f"{policy.updated_at or '-'}|{prefs.updated_at or '-'}"


def downloads_enabled(policy):
    return policy.download_images and (
        not policy.download_expires_at or policy.download_expires_at > timezone.now()
    )


@transaction.atomic
def save(request, gallery, scoped):
    data = request.POST
    if data.getlist("action") != ["save_sharing"] or any(
        data.getlist(field) not in ([], ["on"]) for field in FIELDS
    ):
        return HttpResponseBadRequest("Invalid sharing settings.")
    current = get_object_or_404(
        Gallery.objects.select_for_update().filter(pk__in=scoped.values("pk")),
        pk=gallery.pk, photographer=request.studio,
    )
    policy = (GalleryPermission.objects.select_for_update().filter(gallery=current).first()
              or GalleryPermission(gallery=current))
    prefs = (SharingPreference.objects.select_for_update().filter(gallery=current).first()
             or SharingPreference(gallery=current))
    if data.get("revision") != revision(policy, prefs):
        return None
    if not downloads_enabled(policy) and "allow_photo_sharing" in data:
        return HttpResponseBadRequest("Enable downloads in Client Access first.")
    policy.share_gallery = "share_gallery" in data
    prefs.show_title = "show_title" in data
    prefs.show_cover = "show_cover" in data
    if downloads_enabled(policy):
        prefs.allow_photo_sharing = "allow_photo_sharing" in data
    prefs.save()
    # The existing permissions signal schedules cover reconciliation after commit.
    policy.save(update_fields=None if policy._state.adding else ["share_gallery", "updated_at"])
    log_gallery_activity(
        gallery=current, actor=request.user, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
        description="Sharing settings updated.",
        metadata={"share_gallery": policy.share_gallery, "show_title": prefs.show_title,
                  "show_cover": prefs.show_cover, "allow_photo_sharing": prefs.allow_photo_sharing},
    )
    messages.success(request, "Sharing settings saved.")
    return HttpResponseRedirect("?tab=client-access&section=sharing")


@never_cache
def sharing_settings(request, gallery, context, scoped):
    access = request.studio_access
    editable = access.membership is None or access.allows_action("galleries.update")
    conflict = request.method == "POST"
    if conflict:
        if not editable:
            raise PermissionDenied
        response = save(request, gallery, scoped)
        if response is not None:
            return response
        gallery = get_object_or_404(scoped, pk=gallery.pk)
    policy = getattr(gallery, "permissions", None) or GalleryPermission(gallery=gallery)
    prefs = getattr(gallery, "sharing_preferences", None) or SharingPreference(gallery=gallery)
    eligible = gallery.visibility == "public" and active(gallery, policy, timezone.now())
    cover = _approved_path(gallery.public_id) if eligible else ""
    context.update(
        gallery=gallery, policy=policy, prefs=prefs, editable=editable, conflict=conflict,
        revision=revision(policy, prefs), downloads_enabled=downloads_enabled(policy),
        eligible=eligible, domain=urlsplit(gallery_url(request, gallery.public_id)).netloc,
        cover=cover or (getattr(gallery, "cover_desktop_url", "") if eligible else ""),
        simulated=not cover,
    )
    return render(request, "photographer_workspace/galleries/sharing_settings.html",
                  context, status=409 if conflict else 200)
