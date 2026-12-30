"""Studio-only settings for an already scoped gallery."""
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from apps.core.templatetags.social_preview import _approved_path
from apps.galleries.activity import log_gallery_activity
from apps.galleries.models import Gallery, GalleryActivity, GalleryPermission
from apps.galleries.sharing_policy import active, pending_access

from .links import gallery_url
from apps.galleries.engagement import OPTIONS, visibility as engagement_visibility
from .models import SharingPreference
from .watermarks import POSITIONS, SIZES, STYLES, logo_name, options, update_options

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
              or pending_access(current))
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
    return HttpResponseRedirect("?tab=client-access#client-share")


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
    policy = getattr(gallery, "permissions", None) or pending_access(gallery)
    context.update(sharing_context(request, gallery, policy), conflict=conflict)
    return render(request, "photographer_workspace/galleries/sharing_form.html",
                  context, status=409 if conflict else 200)


def studio_image(gallery):
    if settings.DEBUG and getattr(gallery, "cover_image", None):
        from .ss1_cards import site_workspace

        if site_workspace():
            from apps.dashboard.workspace_links import reverse

            return reverse("photographer_workspace:gallery_card_thumbnail", args=[gallery.pk])
    return getattr(gallery, "cover_desktop_url", "")


def sharing_context(request, gallery, policy):
    access = request.studio_access
    editable = access.membership is None or access.allows_action("galleries.update")
    prefs = getattr(gallery, "sharing_preferences", None) or SharingPreference(gallery=gallery)
    pending = policy._state.adding
    eligible = not pending and gallery.visibility == "public" and active(gallery, policy, timezone.now())
    cover = _approved_path(gallery.public_id) if eligible else ""
    example = studio_image(gallery) if eligible and not cover else ""
    engagement = engagement_visibility(prefs)
    groups = (
        ("Gallery activity", ("views", "downloads", "shares")),
        ("Client interactions", ("favorites", "comments", "personal")),
    )
    return dict(
        gallery=gallery, policy=policy, prefs=prefs, editable=editable, permissions_pending=pending,
        engagement_groups=[
            (title, [(key, OPTIONS[key], engagement[key]) for key in keys])
            for title, keys in groups
        ],
        revision=revision(policy, prefs), downloads_enabled=downloads_enabled(policy),
        eligible=eligible, domain=urlsplit(gallery_url(request, gallery.public_id)).netloc,
        cover=cover or example, previews_enabled=getattr(settings, "SOCIAL_PREVIEWS_ENABLED", False),
        social_styles=STYLES, social_positions=POSITIONS, social_sizes=SIZES,
        social_options=options(prefs), social_logo=bool(logo_name(gallery.photographer)),
        simulated=not cover, sharing_today=timezone.localdate().isoformat(),
    )

@sensitive_post_parameters("gallery_password")
@sensitive_variables("encoded")
@transaction.atomic
def save_access(request, gallery, scoped):
    """Commit the whole Client Access form under the same lock as legacy sharing saves."""
    access = request.studio_access
    if access.membership is not None and not access.allows_action("galleries.update"):
        raise PermissionDenied
    gallery = get_object_or_404(
        Gallery.objects.select_for_update().filter(pk__in=scoped.values("pk")),
        pk=gallery.pk, photographer=request.studio,
    )
    permissions = (GalleryPermission.objects.select_for_update().filter(gallery=gallery).first()
                   or pending_access(gallery))
    integrated = "sharing_revision" in request.POST
    if integrated:
        prefs = (SharingPreference.objects.select_for_update().filter(gallery=gallery).first()
                 or SharingPreference(gallery=gallery))
        if request.POST.get("sharing_revision") != revision(permissions, prefs):
            return HttpResponse("Client access changed. Reload Client Access before saving again.", status=409)
        if any(request.POST.getlist(key) not in ([], ["on"]) for key in FIELDS):
            return HttpResponseBadRequest("Invalid sharing settings.")
    try:
        density = int(request.POST.get("watermark_density", permissions.watermark_density))
    except (ValueError, TypeError):
        return HttpResponseBadRequest("Choose a watermark density from 1 to 5.")
    if not 1 <= density <= 5:
        return HttpResponseBadRequest("Choose a watermark density from 1 to 5.")
    permissions.watermark_density = density
    visibility = request.POST.get("visibility")
    if visibility in Gallery.Visibility.values:
        gallery.visibility = visibility
    from .gallery_passwords import prepare_password
    from .models import GalleryPassword
    try:
        encoded = prepare_password(gallery, request.POST.get("gallery_password", ""))
    except ValidationError as exc:
        return HttpResponseBadRequest(" ".join(exc.messages), content_type="text/plain")
    expiration = request.POST.get("expiration_date")
    gallery.expires_at = timezone.make_aware(timezone.datetime.fromisoformat(expiration)) if expiration else None
    # Viewing restrictions are independent of the editable client actions.
    boolean_fields = ("download_images", "download_originals", "favorite_photos", "comment", "share_gallery", "automatic_gallery_lock")
    for field in boolean_fields:
        setattr(permissions, field, field in request.POST)
    if not permissions.download_images:
        permissions.download_originals = False
    watermark = request.POST.get("watermark")
    if watermark in GalleryPermission.Watermark.values:
        permissions.watermark = watermark
    download_expiration = request.POST.get("download_expiration")
    permissions.download_expires_at = timezone.make_aware(timezone.datetime.fromisoformat(download_expiration)) if download_expiration else None
    audit = {}
    if integrated:
        if not downloads_enabled(permissions) and "allow_photo_sharing" in request.POST:
            return HttpResponseBadRequest("Enable downloads before sharing photo files.")
        # Disabled preview controls are omitted when gallery sharing is off.
        if permissions.share_gallery or "show_title" in request.POST or "show_cover" in request.POST:
            prefs.show_title = "show_title" in request.POST
            prefs.show_cover = "show_cover" in request.POST
        if downloads_enabled(permissions):
            prefs.allow_photo_sharing = "allow_photo_sharing" in request.POST
        try:
            update_options(request.POST, prefs, gallery, permissions)
        except ValueError as exc:
            return HttpResponseBadRequest(str(exc))
        if "engagement_settings" in request.POST:
            if request.POST.getlist("engagement_settings") != ["1"] or any(
                    request.POST.getlist("engagement_" + key) not in ([], ["on"]) for key in OPTIONS):
                return HttpResponseBadRequest("Invalid engagement visibility settings.")
            prefs.engagement_visibility = {key: "engagement_" + key in request.POST for key in OPTIONS}
        prefs.save()
        audit = {"social_watermark": prefs.social_watermark, "engagement_visibility": prefs.engagement_visibility,
                 "share_gallery": permissions.share_gallery, "show_title": prefs.show_title,
                 "show_cover": prefs.show_cover, "allow_photo_sharing": prefs.allow_photo_sharing}
    gallery.save(update_fields=["visibility", "expires_at", "updated_at"])
    if encoded:
        GalleryPassword.objects.update_or_create(
            gallery=gallery, defaults={"encoded": encoded, "failures": {}, "window": None},
        )
    # Store owns purchase_prints. Never overwrite it from a stale Access page.
    # An unchanged checkbox on an older Client Access page must not undo a sharing edit.
    if not integrated and request.POST.get("original_share_gallery") == str(int(permissions.share_gallery)):
        boolean_fields = tuple(key for key in boolean_fields if key != "share_gallery")
    access_fields = (*boolean_fields, "watermark", "watermark_density", "download_expires_at")
    permissions, _ = GalleryPermission.objects.update_or_create(
        gallery=gallery, defaults={key: getattr(permissions, key) for key in access_fields},
    )
    log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
                         description="Client access permissions were updated.", actor=request.user,
                         related_object=permissions, metadata={"new_value": {**audit, "visibility": gallery.visibility, "watermark": permissions.watermark, "watermark_density": permissions.watermark_density}})
    messages.success(request, "Client access settings saved.")
    return HttpResponseRedirect("?tab=client-access")
