from django.core.exceptions import PermissionDenied
import json
from urllib.parse import urlencode
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Case, Count, F, Q, Subquery, OuterRef, Value, When
import tempfile
import zipfile
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponseForbidden, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import PhotographerProfile
from apps.core.views import add

from .activity import log_gallery_activity
from .analytics import track_gallery_event
from .models import (
    AccessToken,
    Album,
    AlbumPhoto,
    Gallery,
    GalleryActivity,
    GalleryAnalyticsEvent,
    GalleryInvitation,
    GalleryPermission,
    GalleryPhoto,
    GalleryPhotoComment,
    GalleryPhotoCommentReaction,
    GallerySettings,
    GalleryStore,
    StoreProduct,
)

add("client_galleries", "Client Galleries", "Products", description="Present polished online galleries for delivering, sharing, favoriting, and selling photography.")


def client_galleries(request):
    """Public gallery product overview, independent of private gallery data."""
    return render(request, "client_galleries.html")



def _semantic_search_available(gallery):
    from django.conf import settings as django_settings
    from apps.visual_search.models import GallerySemanticSearchPolicy
    return bool(
        getattr(django_settings,"VISUAL_SEARCH_SEMANTIC_ENABLED",False)
        and getattr(django_settings,"VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED",False)
        and GallerySemanticSearchPolicy.objects.filter(gallery=gallery,processing_authorized=True).exists()
    )


def _client_gallery_template(gallery):
    """Resolve presentation independently from gallery content and permissions."""
    templates = {
        Gallery.DesignTemplate.KIMONO_STANDARD_FILTERABLE: "galleries/designs/standard_filterable.html",
        Gallery.DesignTemplate.KIMONO_STORY: "galleries/designs/story.html",
        Gallery.DesignTemplate.KIMONO_MASONRY: "galleries/designs/masonry.html",
        Gallery.DesignTemplate.CINEMATIC: "galleries/designs/cinematic.html",
    }
    return templates.get(gallery.design_template, "galleries/client_gallery.html")


CLIENT_GALLERY_PAGE_SIZE = 60


def _client_ready_photos(gallery):
    from apps.dashboard.tenant_integrity import consistent
    return consistent(GalleryPhoto.objects.filter(
        gallery=gallery, photographer_id=gallery.photographer_id,
        is_visible=True, status=GalleryPhoto.Status.COMPLETED,
    ))


def _paginate_client_gallery_photos(request, gallery, *, favorite_events=None):
    from apps.dashboard.tenant_integrity import consistent
    queryset = _client_ready_photos(gallery)
    album = request.GET.get("album", "")
    if album:
        if not album.isascii() or not album.isdigit() or len(album) > 18 or int(album) <= 0:
            queryset = queryset.none()
        else:
            memberships = consistent(AlbumPhoto.objects.filter(
                album_id=int(album), album__gallery=gallery,
            ).exclude(album__visibility=Album.Visibility.HIDDEN))
            queryset = queryset.filter(pk__in=memberships.order_by().values("photo_id"))
    if request.GET.get("favorites") == "1":
        queryset = queryset.none() if favorite_events is None else queryset.filter(
            pk__in=favorite_events.order_by().values("related_photo_id"))
    page = Paginator(queryset.order_by("created_at", "pk"), CLIENT_GALLERY_PAGE_SIZE).get_page(request.GET.get("page"))
    photos = list(page.object_list)
    for photo in photos:
        photo.gallery = gallery
    return page, photos


def _client_page_query(request):
    # Only presentation filters survive pagination; never carry refresh IDs.
    return urlencode({key: request.GET[key] for key in ("album", "favorites")
                      if key in request.GET})


def _semantic_photo_page(request, gallery):
    """Reuse client search validation and repeat the photo visibility boundary."""
    from apps.visual_search.semantic_api import _client_semantic
    response = _client_semantic(request, gallery)
    if response.status_code != 200:
        return None, None, render(request, "galleries/semantic_results_unavailable.html", {
            "gallery": gallery,
            "back_url": request.path.removesuffix("search/"),
            "search_query": request.GET.get("q", "")[:200],
        }, status=response.status_code)
    ids = [item["photo_id"] for item in json.loads(response.content)["results"]][:100]
    allowed = {photo.pk: photo for photo in GalleryPhoto.objects.filter(
        pk__in=ids, gallery=gallery, photographer_id=gallery.photographer_id,
        is_visible=True, status=GalleryPhoto.Status.COMPLETED,
    )}
    photos = [allowed[photo_id] for photo_id in dict.fromkeys(ids) if photo_id in allowed]
    for photo in photos:
        photo.gallery = gallery
    page = Paginator(photos, 100).get_page(1)
    return page, photos, None


def _prepare_client_gallery_content(gallery, photos, albums):
    """Attach presentation-only metadata without changing persisted gallery data."""
    photo_ids = {photo.pk for photo in photos}
    categories = {photo_id: [] for photo_id in photo_ids}
    memberships = (
        AlbumPhoto.objects.filter(album__in=albums, photo_id__in=photo_ids)
        .select_related("album")
        .order_by("album__display_order", "position", "pk")
    )
    for membership in memberships:
        categories.setdefault(membership.photo_id, []).append(f"album-{membership.album_id}")
    for photo in photos:
        photo.client_filter_categories = " ".join(categories.get(photo.pk, []))
    # Cinematic consumes the same prepared content, but needs lightweight
    # chapter metadata so albums can become the horizontal film-strip rail.
    album_photo_ids = {}
    for membership in memberships:
        album_photo_ids.setdefault(membership.album_id, []).append(membership.photo_id)
    photos_by_id = {photo.pk: photo for photo in photos}
    for album in albums:
        chapter_photos = [photos_by_id[photo_id] for photo_id in album_photo_ids.get(album.pk, []) if photo_id in photos_by_id]
        album.client_photo_count = len(chapter_photos)
        album.client_cover_url = ""
        if album.cover_photo_id and album.cover_photo_id in photos_by_id:
            album.client_cover_url = photos_by_id[album.cover_photo_id].thumbnail_url
        elif chapter_photos:
            album.client_cover_url = chapter_photos[0].thumbnail_url
    # Cinematic chapter cards describe complete accessible albums, not the
    # currently visible page. Keep this extra grouped read design-specific.
    if gallery.design_template == Gallery.DesignTemplate.CINEMATIC and albums:
        eligible = _client_ready_photos(gallery).order_by().values("pk")
        covers = AlbumPhoto.objects.filter(
            album_id=OuterRef("pk"), photo_id__in=eligible,
        ).exclude(photo__file="").annotate(
            cover_priority=Case(When(photo_id=F("album__cover_photo_id"), then=Value(0)), default=Value(1)),
        ).order_by("cover_priority", "position", "pk")
        chapters = Album.objects.filter(gallery=gallery, pk__in=[album.pk for album in albums]).annotate(
            ready_count=Count("album_photos", filter=Q(album_photos__photo_id__in=eligible)),
            ready_cover=Subquery(covers.values("photo__file")[:1]),
        ).values("pk", "ready_count", "ready_cover")
        by_id = {chapter["pk"]: chapter for chapter in chapters}
        for album in albums:
            chapter = by_id.get(album.pk)
            if not chapter:
                continue
            album.client_photo_count = chapter["ready_count"]
            cover = chapter["ready_cover"]
            album.client_cover_url = GalleryPhoto(
                gallery=gallery, photographer_id=gallery.photographer_id, file=cover,
            ).thumbnail_url if cover else ""
    return photos, albums


def _client_gallery_brand(gallery):
    photographer = gallery.photographer
    return photographer.business_name or photographer.display_name or str(photographer)


def _is_gallery_owner(request, gallery):
    """Ownership grants client-view access without a recipient invitation."""
    return bool(request.user.is_authenticated and gallery.photographer.user_id == request.user.pk)


@require_GET
def _client_thumbnail_refresh(request, gallery):
    raw_ids = request.GET.getlist("id")
    if not raw_ids or len(raw_ids) > 50:
        return JsonResponse({"error": "Provide 1 to 50 photo IDs."}, status=400)
    try:
        ids = {int(value) for value in raw_ids}
        if any(value <= 0 or value > 9223372036854775807 for value in ids):
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid photo IDs."}, status=400)
    photos = GalleryPhoto.objects.for_photographer(gallery.photographer).filter(
        gallery=gallery, pk__in=ids, is_visible=True,
        status=GalleryPhoto.Status.COMPLETED,
    )
    photos = list(photos)
    for photo in photos:
        photo.gallery = gallery
    preview = request.GET.get("variant") == "preview"
    response = JsonResponse({"photos": {
        str(photo.pk): (photo.delivery_url if preview else photo.thumbnail_url) for photo in photos if photo.file
    }})
    response["Cache-Control"] = "private, no-store"
    return response


def _delivery_configuration(gallery):
    """Use joined one-to-one rows; absent configuration keeps unsaved defaults."""
    return (getattr(gallery, "permissions", None) or GalleryPermission(gallery=gallery),
            getattr(gallery, "settings", None) or GallerySettings(gallery=gallery, gallery_url=gallery.slug))


def stable_gallery_access(request, public_id, search_results=False):
    from apps.dashboard.tenant_integrity import consistent
    gallery = get_object_or_404(consistent(Gallery.objects.all()).select_related("photographer", "permissions", "settings"), public_id=public_id, archived_at__isnull=True, deleted_at__isnull=True, status__in=[Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED])
    now = timezone.now()
    permissions, settings = _delivery_configuration(gallery)
    if gallery.expires_at and gallery.expires_at <= now:
        # Automatic lock makes gallery expiration an access-control boundary.
        # Without it, the date remains informational/scheduling metadata.
        if permissions.automatic_gallery_lock:
            raise Http404
    if not permissions.view_gallery:
        raise Http404
    if not _is_gallery_owner(request, gallery) and request.user.is_authenticated and getattr(request.user, "email_verified", False) and request.user.email:
        invitation = GalleryInvitation.objects.filter(gallery=gallery, email__iexact=request.user.email, status__in=[GalleryInvitation.Status.PENDING, GalleryInvitation.Status.ACTIVE]).first()
        if invitation:
            _, raw_token = AccessToken.issue(invitation, expires_at=gallery.expires_at)
            if search_results:
                return redirect(reverse("galleries:invited_semantic_results", args=[raw_token]) + "?" + urlencode({"q": request.GET.get("q", "")}))
            return redirect(reverse("galleries:client_gallery_access", args=[raw_token]) + ("?" + request.GET.urlencode() if request.GET else ""))
    if gallery.visibility != Gallery.Visibility.PUBLIC and not _is_gallery_owner(request, gallery):
        if not request.user.is_authenticated:
            return _private_gallery_login(request, gallery)
        request._standalone_presentation = True
        return render(request, "galleries/stable_gallery_gate.html", {"gallery": gallery})
    if request.GET.get("thumbnail_refresh") == "1":
        return _client_thumbnail_refresh(request, gallery)
    if search_results:
        photo_page, photos, error = _semantic_photo_page(request, gallery)
        if error is not None:
            return error
    else:
        photo_page, photos = _paginate_client_gallery_photos(request, gallery, favorite_events=_owner_favorites(gallery) if _is_gallery_owner(request, gallery) else None)
    albums = list(Album.objects.filter(gallery=gallery).exclude(visibility=Album.Visibility.HIDDEN).select_related("cover_photo").order_by("display_order", "pk"))
    photos, albums = _prepare_client_gallery_content(gallery, photos, albums)
    owner = _is_gallery_owner(request, gallery)
    if owner:
        _prepare_owner_interactions(request, gallery, photos)
    view_counts = dict(GalleryAnalyticsEvent.objects.filter(gallery=gallery, related_photo_id__in=[p.pk for p in photos], event_type=GalleryAnalyticsEvent.EventType.PHOTO_VIEW).values("related_photo_id").annotate(total=Count("id")).values_list("related_photo_id", "total"))
    for photo in photos:
        photo.client_view_count = view_counts.get(photo.pk, 0)
    gallery_photo_total = _client_ready_photos(gallery).count() if _client_page_query(request) else photo_page.paginator.count
    if not search_results:
        request._standalone_presentation = True
    return render(request, "galleries/semantic_results.html" if search_results else _client_gallery_template(gallery), {"search_query": request.GET.get("q", "").strip(), "back_url": reverse("galleries:stable_gallery_access", args=[gallery.public_id]), "gallery": gallery, "invitation": None, "photos": photos, "photo_page": photo_page, "gallery_photo_total": gallery_photo_total, "photo_query": _client_page_query(request), "gallery_filters_enabled": not search_results, "albums": albums, "permissions": permissions, "gallery_settings": settings, "access_token": None, "is_gallery_owner": owner, "can_favorite": owner, "can_download": owner, "can_download_gallery": False, "can_download_originals": owner, "can_comment": owner, "can_purchase_prints": False, "stable_gallery_url": request.build_absolute_uri(reverse("galleries:stable_gallery_access", args=[gallery.public_id])), "can_share_gallery": owner or permissions.share_gallery, "semantic_search_available": _semantic_search_available(gallery), "gallery_brand": _client_gallery_brand(gallery)})

def _private_gallery_login(request, gallery):
    from django.contrib.auth.views import redirect_to_login
    photographer = gallery.photographer
    user = photographer.user
    request.session['private_gallery_notice'] = {
        'studio': photographer.business_name or photographer.display_name or user.display_name,
        'name': user.full_name or photographer.display_name or user.display_name,
        'email': user.email,
        'next': request.get_full_path(),
    }
    return redirect_to_login(request.get_full_path())


class PrivateGalleryLoginRequired(PermissionDenied):
    """Valid private invitation requires an authenticated recipient."""
    def __init__(self, gallery):
        super().__init__()
        self.gallery = gallery


def _client_gallery_access(raw_token, request):
    token_hash = AccessToken.digest(raw_token)
    token = (
        AccessToken.objects.select_related("invitation__gallery__photographer", "invitation__gallery__permissions", "invitation__gallery__settings")
        .filter(token_hash=token_hash)
        .first()
    )
    if not token or token.revoked_at:
        raise Http404
    now = timezone.now()
    if token.expires_at and token.expires_at <= now:
        raise Http404

    invitation = token.invitation
    gallery = invitation.gallery
    if invitation.status not in {GalleryInvitation.Status.PENDING, GalleryInvitation.Status.ACTIVE}:
        raise Http404
    if gallery.deleted_at or gallery.archived_at:
        raise Http404
    if gallery.status not in {Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED}:
        raise Http404
    permissions, settings = _delivery_configuration(gallery)
    if gallery.expires_at and gallery.expires_at <= now and permissions.automatic_gallery_lock:
        raise Http404

    if not permissions.view_gallery:
        raise Http404
    if gallery.visibility != Gallery.Visibility.PUBLIC and not _is_gallery_owner(request, gallery):
        user = request.user
        if not user.is_authenticated:
            raise PrivateGalleryLoginRequired(gallery)
        if (not getattr(user, "email_verified", False)
                or not user.email
                or user.email.strip().casefold() != invitation.email.strip().casefold()):
            raise PermissionDenied
    return token, invitation, gallery, permissions, settings


def _session_identifier(request):
    if not request.session.session_key:
        request.session.create()
    return request.session.session_key or ""


def _record_client_access(request, token, invitation, gallery):
    if _is_gallery_owner(request, gallery):
        return  # An owner preview is not a client visit or invitation acceptance.
    now = timezone.now()
    from .replacement_links import activate_replacement
    activate_replacement(token=token, user=request.user)
    AccessToken.objects.filter(pk=token.pk).update(last_used_at=now)
    GalleryInvitation.objects.filter(pk=invitation.pk, status__in=[GalleryInvitation.Status.PENDING, GalleryInvitation.Status.ACTIVE]).update(
        last_access_at=now,
        status=GalleryInvitation.Status.ACTIVE,
    )
    track_gallery_event(
        gallery=gallery,
        event_type=GalleryAnalyticsEvent.EventType.VIEW,
        visitor_identifier=token.token_hash,
        session_identifier=_session_identifier(request),
        user=request.user,
        source="invite_link",
    )
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.CLIENT_VIEWED,
        actor=request.user,
        actor_type=GalleryActivity.ActorType.CLIENT,
        related_object=invitation,
    )


@require_GET
def client_gallery_access(request, token, search_results=False):
    from apps.core.public_performance import public_phase
    with public_phase(request, "gallery_access_policy"):
        token_record, invitation, gallery, permissions, settings = _client_gallery_access(token, request)
    if _is_gallery_owner(request, gallery):
        if search_results:
            return redirect(reverse("galleries:public_semantic_results", args=[gallery.public_id]) + "?" + urlencode({"q": request.GET.get("q", "")}))
        return redirect(reverse("galleries:stable_gallery_access", args=[gallery.public_id]) + ("?" + request.GET.urlencode() if request.GET else ""))
    if request.GET.get("thumbnail_refresh") == "1":
        return _client_thumbnail_refresh(request, gallery)
    with public_phase(request, "gallery_access_tracking"):
        _record_client_access(request, token_record, invitation, gallery)

    with public_phase(request, "gallery_page_data"):
        favorite_events = GalleryAnalyticsEvent.objects.filter(
            gallery=gallery, visitor_identifier=token_record.token_hash,
            event_type=GalleryAnalyticsEvent.EventType.FAVORITE,
        )
        if search_results:
            photo_page, photos, error = _semantic_photo_page(request, gallery)
            if error is not None:
                return error
        else:
            photo_page, photos = _paginate_client_gallery_photos(request, gallery, favorite_events=favorite_events if permissions.favorite_photos else None)
        albums = list(
            Album.objects.filter(gallery=gallery)
            .exclude(visibility=Album.Visibility.HIDDEN)
            .order_by("display_order", "pk")
        )
        photos, albums = _prepare_client_gallery_content(gallery, photos, albums)
        page_photo_ids = [photo.pk for photo in photos]

    with public_phase(request, "gallery_interactions"):
        comments_by_photo = {}
        if permissions.comment:
            for comment in GalleryPhotoComment.objects.filter(
                gallery=gallery,
                photo_id__in=page_photo_ids,
            ).select_related("invitation", "author").prefetch_related("reactions"):
                reactions = list(comment.reactions.all())
                comment.like_count = sum(r.value == 1 for r in reactions)
                comment.liked_by_viewer = any(r.value == 1 and r.user_id == request.user.pk for r in reactions)
                comment.can_delete_for_viewer = _owns_photo_comment(request, comment, invitation)
                comments_by_photo.setdefault(comment.photo_id, []).append(comment)

        interaction_counts = {}
        favorite_ids = set()
        for row in (
            GalleryAnalyticsEvent.objects.filter(
                gallery=gallery,
                related_photo_id__in=page_photo_ids,
                event_type__in=[
                    GalleryAnalyticsEvent.EventType.FAVORITE,
                    GalleryAnalyticsEvent.EventType.DOWNLOAD,
                    GalleryAnalyticsEvent.EventType.PHOTO_VIEW,
                ],
            )
            .values("related_photo_id", "event_type")
            .annotate(total=Count("id"), visitor_total=Count("id", filter=Q(visitor_identifier=token_record.token_hash)))
        ):
            interaction_counts.setdefault(row["related_photo_id"], {})[row["event_type"]] = row["total"]
            if row["event_type"] == GalleryAnalyticsEvent.EventType.FAVORITE and row["visitor_total"]:
                favorite_ids.add(row["related_photo_id"])

        for photo in photos:
            photo.is_client_favorite = photo.pk in favorite_ids
            photo.client_comment_list = comments_by_photo.get(photo.pk, [])
            counts = interaction_counts.get(photo.pk, {})
            photo.client_favorite_count = counts.get(GalleryAnalyticsEvent.EventType.FAVORITE, 0)
            photo.client_download_count = counts.get(GalleryAnalyticsEvent.EventType.DOWNLOAD, 0)
            photo.client_view_count = counts.get(GalleryAnalyticsEvent.EventType.PHOTO_VIEW, 0)

    with public_phase(request, "gallery_store"):
        # GalleryStore is one-to-one with the gallery. One query preserves the
        # same enabled/unexpired eligibility, including non-expiring stores.
        store = GalleryStore.objects.filter(gallery=gallery, enabled=True).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        ).first()
        print_products = []
        if permissions.purchase_prints and store:
            print_products = list(
                StoreProduct.objects.filter(
                    store=store,
                    gallery=gallery,
                    active=True,
                    product_type__in=[
                        StoreProduct.ProductType.PRINT,
                        StoreProduct.ProductType.CANVAS,
                        StoreProduct.ProductType.FRAMED,
                        StoreProduct.ProductType.ALBUM,
                    ],
                ).prefetch_related("variants")
            )

    downloads_active = permissions.download_images and (
        not permissions.download_expires_at or permissions.download_expires_at > timezone.now()
    )
    remaining_downloads = None
    if settings.download_limit is not None:
        used_downloads = GalleryAnalyticsEvent.objects.filter(
            gallery=gallery,
            visitor_identifier=token_record.token_hash,
            event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
        ).count()
        remaining_downloads = max(settings.download_limit - used_downloads, 0)
    can_download = downloads_active and (remaining_downloads is None or remaining_downloads > 0)
    # A filtered page or semantic search is not the size of a full download.
    full_count = photo_page.paginator.count
    if _client_page_query(request) or (remaining_downloads is not None and search_results):
        full_count = _client_ready_photos(gallery).count()
    can_download_gallery = can_download and (remaining_downloads is None or remaining_downloads >= full_count)

    if not search_results:
        request._standalone_presentation = True
    return render(
        request,
        "galleries/semantic_results.html" if search_results else _client_gallery_template(gallery),
        {
            "search_query": request.GET.get("q", "").strip(),
            "back_url": reverse("galleries:client_gallery_access", args=[token]),
            "gallery": gallery,
            "invitation": invitation,
            "photos": photos,
            "photo_page": photo_page,
            "gallery_photo_total": full_count,
            "photo_query": _client_page_query(request),
            "gallery_filters_enabled": not search_results,
            "albums": albums,
            "permissions": permissions,
            "gallery_settings": settings,
            "access_token": token,
            "semantic_search_available": _semantic_search_available(gallery),
            "can_favorite": permissions.favorite_photos,
            "can_download": can_download,
            "can_download_gallery": can_download_gallery,
            "remaining_downloads": remaining_downloads,
            "can_download_originals": can_download and permissions.download_originals,
            "can_comment": permissions.comment,
            "can_purchase_prints": permissions.purchase_prints and bool(store) and bool(print_products),
            "store": store,
            "print_products": print_products,
            "stable_gallery_url": request.build_absolute_uri(reverse("galleries:stable_gallery_access", args=[gallery.public_id])),
            "can_share_gallery": permissions.share_gallery,
            "gallery_brand": _client_gallery_brand(gallery),
        },
    )


@require_POST
def record_photo_view(request, photo_id, token=None, public_id=None):
    if token is not None:
        token_record, _, gallery, _, _ = _client_gallery_access(token, request)
        visitor = token_record.token_hash
    else:
        gallery = get_object_or_404(Gallery, public_id=public_id, visibility=Gallery.Visibility.PUBLIC,
                                    deleted_at__isnull=True, archived_at__isnull=True,
                                    status__in=[Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED])
        permissions = GalleryPermission.objects.filter(gallery=gallery).first() or GalleryPermission(gallery=gallery)
        if not permissions.view_gallery or (gallery.expires_at and gallery.expires_at <= timezone.now() and permissions.automatic_gallery_lock):
            raise Http404
        visitor = ""
    with transaction.atomic():
        photo = get_object_or_404(GalleryPhoto.objects.select_for_update(), pk=photo_id, gallery=gallery,
                                  is_visible=True, status=GalleryPhoto.Status.COMPLETED)
        events = GalleryAnalyticsEvent.objects.filter(gallery=gallery, related_photo=photo,
                                                       event_type=GalleryAnalyticsEvent.EventType.PHOTO_VIEW)
        if not _is_gallery_owner(request, gallery):
            session = _session_identifier(request)
            if not events.filter(session_identifier=session).exists():
                track_gallery_event(gallery=gallery, event_type=GalleryAnalyticsEvent.EventType.PHOTO_VIEW,
                                    visitor_identifier=visitor or session, session_identifier=session,
                                    user=request.user, photo=photo, source="photo_preview")
        response = JsonResponse({"view_count": events.count()})
        response["Cache-Control"] = "private, no-store"
        return response


@require_GET
def client_gallery_photo_media(request, token, photo_id):
    _, _, gallery, _, _ = _client_gallery_access(token, request)
    photo = get_object_or_404(
        GalleryPhoto,
        pk=photo_id,
        gallery=gallery,
        is_visible=True,
        status=GalleryPhoto.Status.COMPLETED,
    )
    return FileResponse(photo.open_owned_file("rb"), as_attachment=False, filename=photo.original_name)


@require_POST
def client_gallery_comment(request, token, photo_id):
    token_record, invitation, gallery, permissions, _ = _client_gallery_access(token, request)
    if not permissions.comment:
        return HttpResponseForbidden()
    photo = get_object_or_404(
        GalleryPhoto,
        pk=photo_id,
        gallery=gallery,
        is_visible=True,
        status=GalleryPhoto.Status.COMPLETED,
    )
    body = (request.POST.get("comment") or "").strip()
    if not body:
        return redirect(f"{reverse('galleries:client_gallery_access', args=[token])}#photo-{photo.pk}")
    if len(body) > 2000:
        return HttpResponseForbidden("Comment is too long.")

    comment = GalleryPhotoComment.objects.create(
        gallery=gallery,
        photo=photo,
        invitation=invitation,
        author=request.user if request.user.is_authenticated else None,
        body=body,
    )
    track_gallery_event(
        gallery=gallery,
        event_type=GalleryAnalyticsEvent.EventType.COMMENT,
        visitor_identifier=token_record.token_hash,
        session_identifier=_session_identifier(request),
        user=request.user,
        photo=photo,
        source="invite_link",
    )
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.CLIENT_COMMENTED,
        actor=request.user,
        actor_type=GalleryActivity.ActorType.CLIENT,
        related_object=photo,
        metadata={"client_name": invitation.client_name},
    )
    comment_count = GalleryPhotoComment.objects.filter(gallery=gallery, photo=photo).count()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({
            "comment_count": comment_count,
            "comment": {"id": comment.pk, "author": comment.display_author, "created_at": comment.created_at.isoformat(), "is_photographer": comment.is_studio_comment, "body": body, "delete_url": reverse("galleries:client_gallery_comment_delete", args=[token, photo.pk, comment.pk])},
        })
    return redirect(f"{reverse('galleries:client_gallery_access', args=[token])}#photo-{photo.pk}")



def _owns_photo_comment(request, comment, invitation):
    if comment.author_id:
        return request.user.is_authenticated and comment.author_id == request.user.pk
    return invitation is not None and comment.invitation_id == invitation.pk


@require_POST
def client_comment_like(request, token, photo_id):
    _, _, gallery, permissions, _ = _client_gallery_access(token, request)
    if not permissions.comment or not request.user.is_authenticated:
        return HttpResponseForbidden("Sign in to like comments.")
    photo = get_object_or_404(GalleryPhoto, pk=photo_id, gallery=gallery, is_visible=True, status=GalleryPhoto.Status.COMPLETED)
    try:
        comment_id = int(request.POST.get("comment_id", ""))
        if not 0 < comment_id <= 9223372036854775807:
            raise ValueError
    except ValueError:
        return HttpResponseBadRequest("Invalid comment.")
    with transaction.atomic():
        comment = get_object_or_404(GalleryPhotoComment.objects.select_for_update(), pk=comment_id, gallery=gallery, photo=photo)
        reactions = GalleryPhotoCommentReaction.objects.filter(comment=comment)
        if request.POST.get("liked") == "true":
            GalleryPhotoCommentReaction.objects.update_or_create(comment=comment, user=request.user, defaults={"value": 1})
        else:
            reactions.filter(user=request.user, value=1).delete()
        return JsonResponse({"liked": reactions.filter(user=request.user, value=1).exists(), "count": reactions.filter(value=1).count()})


@require_POST
def client_gallery_comment_delete(request, token, photo_id, comment_id):
    _, invitation, gallery, permissions, _ = _client_gallery_access(token, request)
    if not permissions.comment:
        return HttpResponseForbidden()
    photo = get_object_or_404(GalleryPhoto, pk=photo_id, gallery=gallery, is_visible=True, status=GalleryPhoto.Status.COMPLETED)
    with transaction.atomic():
        comment = get_object_or_404(GalleryPhotoComment.objects.select_for_update(), pk=comment_id, photo=photo, gallery=gallery)
        if not _owns_photo_comment(request, comment, invitation):
            return HttpResponseForbidden("You can only delete your own comments.")
        deleted_ids = [comment.pk] + list(comment.replies.values_list("pk", flat=True))
        comment.delete()
    count = GalleryPhotoComment.objects.filter(photo=photo, gallery=gallery).count()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"comment_count": count, "deleted_ids": deleted_ids})
    return redirect(f"{reverse('galleries:client_gallery_access', args=[token])}#photo-{photo.pk}")


@require_POST
def client_gallery_favorite(request, token, photo_id):
    token_record, _, gallery, permissions, settings = _client_gallery_access(token, request)
    if not permissions.favorite_photos:
        return HttpResponseForbidden()
    photo = get_object_or_404(
        GalleryPhoto,
        pk=photo_id,
        gallery=gallery,
        is_visible=True,
        status=GalleryPhoto.Status.COMPLETED,
    )
    with transaction.atomic():
        # Serialize toggles for one gallery so simultaneous requests from the
        # same client cannot both observe "not favorited" and create duplicates.
        Gallery.objects.select_for_update().get(pk=gallery.pk)
        favorite_event = GalleryAnalyticsEvent.objects.filter(
            gallery=gallery,
            visitor_identifier=token_record.token_hash,
            event_type=GalleryAnalyticsEvent.EventType.FAVORITE,
            related_photo=photo,
        ).order_by("-occurred_at", "-pk").first()
        if favorite_event:
            favorite_event.delete()
            Gallery.objects.filter(pk=gallery.pk, favorite_count__gt=0).update(favorite_count=F("favorite_count") - 1)
            favorited = False
        else:
            track_gallery_event(
                gallery=gallery,
                event_type=GalleryAnalyticsEvent.EventType.FAVORITE,
                visitor_identifier=token_record.token_hash,
                session_identifier=_session_identifier(request),
                user=request.user,
                photo=photo,
                source="invite_link",
            )
            Gallery.objects.filter(pk=gallery.pk).update(favorite_count=F("favorite_count") + 1)
            log_gallery_activity(
                gallery=gallery,
                event_type=GalleryActivity.EventType.CLIENT_FAVORITED,
                actor=request.user,
                actor_type=GalleryActivity.ActorType.CLIENT,
                related_object=photo,
            )
            favorited = True
    favorite_count = GalleryAnalyticsEvent.objects.filter(
        gallery=gallery,
        event_type=GalleryAnalyticsEvent.EventType.FAVORITE,
        related_photo=photo,
    ).count()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"favorited": favorited, "favorite_count": favorite_count})
    return render(
        request,
        "galleries/favorite_result.html",
        {"gallery": gallery, "photo": photo, "access_token": token, "favorited": favorited},
    )


@require_GET
def client_gallery_download(request, token, photo_id):
    token_record, _, gallery, permissions, settings = _client_gallery_access(token, request)
    now = timezone.now()
    if not permissions.download_images:
        return HttpResponseForbidden()
    if permissions.download_expires_at and permissions.download_expires_at <= now:
        return HttpResponseForbidden()

    photo = get_object_or_404(
        GalleryPhoto,
        pk=photo_id,
        gallery=gallery,
        is_visible=True,
        status=GalleryPhoto.Status.COMPLETED,
    )
    requested_size = request.GET.get("size")
    if requested_size and requested_size not in {"small", "medium", "large"}:
        return HttpResponseBadRequest("Choose small, medium, or large.")
    resized = None
    if requested_size:
        from .photo_downloads import resized_download
        resized = resized_download(photo, requested_size)
    with transaction.atomic():
        # Lock the gallery while enforcing the per-client quota. Without this,
        # simultaneous requests can both observe the same remaining slot.
        Gallery.objects.select_for_update().get(pk=gallery.pk)
        if settings.download_limit is not None:
            used = GalleryAnalyticsEvent.objects.filter(
                gallery=gallery,
                visitor_identifier=token_record.token_hash,
                event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
            ).count()
            if used >= settings.download_limit:
                return HttpResponseForbidden()

        track_gallery_event(
            gallery=gallery,
            event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
            visitor_identifier=token_record.token_hash,
            session_identifier=_session_identifier(request),
            user=request.user,
            photo=photo,
            source="invite_link",
        )
        Gallery.objects.filter(pk=gallery.pk).update(download_count=F("download_count") + 1)
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.PHOTO_DOWNLOADED,
        actor=request.user,
        actor_type=GalleryActivity.ActorType.CLIENT,
        related_object=photo,
    )
    if resized is not None:
        return FileResponse(resized, as_attachment=True, filename=f"photo-{photo.pk}-{requested_size}.jpg", content_type="image/jpeg")
    return FileResponse(photo.open_owned_file("rb"), as_attachment=True, filename=photo.original_name)


@require_GET
def client_gallery_download_original(request, token, photo_id):
    token_record, _, gallery, permissions, _ = _client_gallery_access(token, request)
    now = timezone.now()
    # Originals are an elevated download capability: the photographer must
    # allow downloads generally and explicitly allow original files.
    if not (permissions.download_images and permissions.download_originals):
        return HttpResponseForbidden()
    if permissions.download_expires_at and permissions.download_expires_at <= now:
        return HttpResponseForbidden()

    photo = get_object_or_404(
        GalleryPhoto,
        pk=photo_id,
        gallery=gallery,
        is_visible=True,
        status=GalleryPhoto.Status.COMPLETED,
    )
    settings = GallerySettings.objects.filter(gallery=gallery).first()
    if settings and settings.download_limit is not None:
        used = GalleryAnalyticsEvent.objects.filter(
            gallery=gallery,
            visitor_identifier=token_record.token_hash,
            event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
        ).count()
        if used >= settings.download_limit:
            return HttpResponseForbidden()

    track_gallery_event(
        gallery=gallery,
        event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
        visitor_identifier=token_record.token_hash,
        session_identifier=_session_identifier(request),
        user=request.user,
        photo=photo,
        source="original_download",
        metadata={"original": True},
    )
    Gallery.objects.filter(pk=gallery.pk).update(download_count=F("download_count") + 1)
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.PHOTO_DOWNLOADED,
        actor=request.user,
        actor_type=GalleryActivity.ActorType.CLIENT,
        related_object=photo,
        metadata={"original": True},
    )
    return FileResponse(photo.open_owned_file("rb"), as_attachment=True, filename=photo.original_name)


@require_GET
def client_gallery_download_all(request, token):
    token_record, _, gallery, permissions, _ = _client_gallery_access(token, request)
    now = timezone.now()
    if not permissions.download_images:
        return HttpResponseForbidden()
    if permissions.download_expires_at and permissions.download_expires_at <= now:
        return HttpResponseForbidden()
    photos = GalleryPhoto.objects.filter(
        gallery=gallery,
        is_visible=True,
        status=GalleryPhoto.Status.COMPLETED,
    ).order_by("created_at", "pk")
    photo_count = photos.count()
    if not photo_count:
        raise Http404
    settings = GallerySettings.objects.filter(gallery=gallery).first()
    if settings and settings.download_limit is not None:
        used = GalleryAnalyticsEvent.objects.filter(
            gallery=gallery,
            visitor_identifier=token_record.token_hash,
            event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
        ).count()
        if used + photo_count > settings.download_limit:
            return HttpResponseForbidden()

    # Spool larger archives to a temporary file instead of holding an entire
    # high-resolution gallery in application memory.
    archive = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024, mode="w+b")
    used_names = set()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as bundle:
        for photo in photos.iterator():
            base_name = photo.original_name or f"photo-{photo.pk}.jpg"
            name, suffix = base_name, 1
            while name in used_names:
                stem, dot, ext = base_name.rpartition(".")
                name = f"{stem or base_name}-{suffix}{dot}{ext}" if dot else f"{base_name}-{suffix}"
                suffix += 1
            used_names.add(name)
            with photo.open_owned_file("rb") as source, bundle.open(name, "w", force_zip64=True) as destination:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    destination.write(chunk)
    archive.seek(0)
    track_gallery_event(gallery=gallery, event_type=GalleryAnalyticsEvent.EventType.GALLERY_DOWNLOAD,
                        visitor_identifier=token_record.token_hash, session_identifier=_session_identifier(request),
                        user=request.user, source="invite_link")
    Gallery.objects.filter(pk=gallery.pk).update(download_count=F("download_count") + photo_count)
    GalleryAnalyticsEvent.objects.bulk_create([
        GalleryAnalyticsEvent(
            photographer=gallery.photographer,
            gallery=gallery,
            visitor_identifier=token_record.token_hash,
            authenticated_user=request.user if request.user.is_authenticated else None,
            session_identifier=_session_identifier(request),
            event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD,
            related_photo=photo,
            source="gallery_zip",
        )
        for photo in photos
    ])
    log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_DOWNLOADED,
                         actor=request.user, actor_type=GalleryActivity.ActorType.CLIENT)
    return FileResponse(archive, as_attachment=True, filename=f"{gallery.slug}-gallery.zip", content_type="application/zip")


@require_GET
def client_gallery_print_store(request, token):
    token_record, _, gallery, permissions, _ = _client_gallery_access(token, request)
    if not permissions.purchase_prints:
        return HttpResponseForbidden()
    store = GalleryStore.objects.filter(gallery=gallery, enabled=True).first()
    if not store or (store.expires_at and store.expires_at <= timezone.now()):
        raise Http404
    products = list(
        StoreProduct.objects.filter(
            store=store,
            gallery=gallery,
            active=True,
            product_type__in=[
                StoreProduct.ProductType.PRINT,
                StoreProduct.ProductType.CANVAS,
                StoreProduct.ProductType.FRAMED,
                StoreProduct.ProductType.ALBUM,
            ],
        ).prefetch_related("variants")
    )
    if not products:
        raise Http404
    return render(
        request,
        "galleries/client_print_store.html",
        {
            "gallery": gallery,
            "store": store,
            "products": products,
            "access_token": token,
        },
    )


@require_POST
def client_gallery_share(request, token):
    token_record, _, gallery, permissions, _ = _client_gallery_access(token, request)
    if not permissions.share_gallery:
        return HttpResponseForbidden()
    stable_url = request.build_absolute_uri(
        reverse("galleries:stable_gallery_access", args=[gallery.public_id])
    )
    track_gallery_event(
        gallery=gallery,
        event_type=GalleryAnalyticsEvent.EventType.SHARE,
        visitor_identifier=token_record.token_hash,
        session_identifier=_session_identifier(request),
        user=request.user,
        source="client_gallery",
        metadata={"shared_url": stable_url},
    )
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.GALLERY_SHARED,
        actor=request.user,
        actor_type=GalleryActivity.ActorType.CLIENT,
        metadata={"shared_url": stable_url},
    )
    return redirect("galleries:client_gallery_access", token=token)


@login_required
@require_POST
def issue_client_gallery_share_link(request, gallery_id, invitation_id):
    profile = PhotographerProfile.objects.filter(user=request.user).first()
    if not profile:
        raise Http404
    invitation = get_object_or_404(
        GalleryInvitation.objects.select_related("gallery"),
        pk=invitation_id,
        gallery_id=gallery_id,
        gallery__photographer=profile,
    )
    gallery = invitation.gallery
    if gallery.status not in {Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED}:
        return HttpResponseForbidden("Publish the gallery before creating a client link.")
    if invitation.status not in {GalleryInvitation.Status.PENDING, GalleryInvitation.Status.ACTIVE}:
        return HttpResponseForbidden("This invitation is disabled.")

    invitation.access_tokens.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
    _, raw_token = AccessToken.issue(invitation, expires_at=gallery.expires_at)
    share_url = request.build_absolute_uri(reverse("galleries:client_gallery_access", args=[raw_token]))
    log_gallery_activity(
        gallery=gallery,
        event_type=GalleryActivity.EventType.GALLERY_SHARED,
        actor=request.user,
        related_object=invitation,
    )
    return render(
        request,
        "galleries/share_link_ready.html",
        {"gallery": gallery, "invitation": invitation, "share_url": share_url},
    )


def _owner_gallery(request, public_id):
    if not request.user.is_authenticated:
        raise Http404
    return get_object_or_404(Gallery, public_id=public_id, photographer__user=request.user,
        archived_at__isnull=True, deleted_at__isnull=True,
        status__in=[Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED])


def _owner_photo(request, public_id, photo_id):
    gallery = _owner_gallery(request, public_id)
    return gallery, get_object_or_404(GalleryPhoto, gallery=gallery, pk=photo_id,
        is_visible=True, status=GalleryPhoto.Status.COMPLETED)


def _owner_favorites(gallery):
    # Separate event type: never increment client favorite counters.
    return GalleryAnalyticsEvent.objects.filter(gallery=gallery, event_type="owner_favorite")


def _prepare_owner_interactions(request, gallery, photos):
    ids = [p.pk for p in photos]
    favorites = set(_owner_favorites(gallery).filter(related_photo_id__in=ids).values_list("related_photo_id", flat=True))
    counts = dict(GalleryAnalyticsEvent.objects.filter(gallery=gallery, event_type=GalleryAnalyticsEvent.EventType.FAVORITE, related_photo_id__in=ids).values("related_photo_id").annotate(total=Count("pk")).values_list("related_photo_id", "total"))
    threads = {}
    for comment in GalleryPhotoComment.objects.filter(gallery=gallery, photo_id__in=ids).select_related("author", "invitation").prefetch_related("reactions"):
        reactions = list(comment.reactions.all())
        comment.like_count = sum(r.value == 1 for r in reactions)
        comment.liked_by_viewer = any(r.value == 1 and r.user_id == request.user.pk for r in reactions)
        comment.can_delete_for_viewer = comment.author_id == request.user.pk
        threads.setdefault(comment.photo_id, []).append(comment)
    for photo in photos:
        photo.is_client_favorite = photo.pk in favorites
        photo.client_favorite_count = counts.get(photo.pk, 0) + int(photo.is_client_favorite)
        photo.client_comment_list = threads.get(photo.pk, [])


@require_POST
def owner_gallery_favorite(request, public_id, photo_id):
    gallery, photo = _owner_photo(request, public_id, photo_id)
    with transaction.atomic():
        Gallery.objects.select_for_update().get(pk=gallery.pk)
        events = _owner_favorites(gallery).filter(related_photo=photo)
        favorited = not events.exists()
        if favorited:
            events.create(gallery=gallery, event_type="owner_favorite", photographer=gallery.photographer, authenticated_user=request.user, related_photo=photo, source="owner_gallery")
        else:
            events.delete()
        count = GalleryAnalyticsEvent.objects.filter(gallery=gallery, related_photo=photo, event_type=GalleryAnalyticsEvent.EventType.FAVORITE).count() + int(favorited)
    return JsonResponse({"favorited": favorited, "favorite_count": count})


@require_POST
def owner_gallery_comment(request, public_id, photo_id):
    gallery, photo = _owner_photo(request, public_id, photo_id)
    body = (request.POST.get("comment") or "").strip()
    if not body or len(body) > 2000:
        return HttpResponseBadRequest("Enter a comment between 1 and 2,000 characters.")
    comment = GalleryPhotoComment.objects.create(gallery=gallery, photo=photo, author=request.user, body=body)
    return JsonResponse({"comment_count": photo.client_comments.count(), "comment": {
        "id": comment.pk, "author": comment.display_author, "body": body,
        "created_at": comment.created_at.isoformat(), "is_photographer": True,
        "delete_url": reverse("galleries:owner_gallery_comment_delete", args=[public_id, photo.pk, comment.pk])}})


@require_POST
def owner_gallery_comment_like(request, public_id, photo_id):
    gallery, photo = _owner_photo(request, public_id, photo_id)
    try:
        comment_id = int(request.POST.get("comment_id", ""))
        if not 0 < comment_id <= 9223372036854775807:
            raise ValueError
    except ValueError:
        return HttpResponseBadRequest("Invalid comment.")
    with transaction.atomic():
        comment = get_object_or_404(GalleryPhotoComment.objects.select_for_update(), gallery=gallery, photo=photo, pk=comment_id)
        liked = request.POST.get("liked") == "true"
        if liked:
            GalleryPhotoCommentReaction.objects.update_or_create(comment=comment, user=request.user, defaults={"value": 1})
        else:
            comment.reactions.filter(user=request.user, value=1).delete()
        return JsonResponse({"liked": liked, "count": comment.reactions.filter(value=1).count()})


@require_POST
def owner_gallery_comment_delete(request, public_id, photo_id, comment_id):
    gallery, photo = _owner_photo(request, public_id, photo_id)
    with transaction.atomic():
        comment = get_object_or_404(GalleryPhotoComment.objects.select_for_update(), gallery=gallery, photo=photo, pk=comment_id, author=request.user)
        ids = [comment.pk] + list(comment.replies.values_list("pk", flat=True))
        comment.delete()
    return JsonResponse({"deleted_ids": ids, "comment_count": photo.client_comments.count()})


@require_GET
def owner_gallery_download(request, public_id, photo_id, original=False):
    gallery, photo = _owner_photo(request, public_id, photo_id)
    size = request.GET.get("size")
    if not original and size:
        if size not in {"small", "medium", "large"}:
            return HttpResponseBadRequest("Choose small, medium, or large.")
        from .photo_downloads import resized_download
        return FileResponse(resized_download(photo, size), as_attachment=True, filename=f"photo-{photo.pk}-{size}.jpg", content_type="image/jpeg")
    return FileResponse(photo.open_owned_file("rb"), as_attachment=True, filename=photo.original_name)
