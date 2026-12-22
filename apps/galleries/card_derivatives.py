"""One deterministic photo-card selection shared by rendering and background jobs."""
from django.db import transaction
from django.db.models import F

from .models import GalleryPhoto

CARD_PHOTO_ORDER = ("-is_cover", "-created_at", "-pk")


def card_photo_candidates(queryset):
    return queryset.filter(
        photographer_id=F("gallery__photographer_id"),
        is_visible=True, status=GalleryPhoto.Status.COMPLETED,
    ).exclude(file="").order_by(*CARD_PHOTO_ORDER)


def selected_card_photo(gallery):
    # An explicitly uploaded cover always wins over the photo fallback.
    if gallery.cover_image or gallery.deleted_at:
        return None
    return card_photo_candidates(GalleryPhoto.objects.filter(gallery=gallery)).first()


def queue_card_refresh(gallery_id):
    from .tasks import generate_gallery_cover_derivatives
    transaction.on_commit(
        lambda: generate_gallery_cover_derivatives.delay(gallery_id), robust=True
    )
