from celery import shared_task
from django.conf import settings
from django.db.models import Q

from apps.galleries.models import Gallery

from .models import Preview
from .service import collect, namespace, refresh


@shared_task(autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True, max_retries=4)
def generate(gallery_uuid):
    if settings.SOCIAL_PREVIEWS_ENABLED:
        return refresh(gallery_uuid)
    return "disabled"


@shared_task(autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def reconcile(after=None):
    """Bounded keyset pages repair missed signals, bulk updates, expiry and hard deletes."""
    if not settings.SOCIAL_PREVIEWS_ENABLED:
        return
    candidates = Gallery.objects.filter(
        visibility="public", deleted_at__isnull=True, archived_at__isnull=True,
        status__in=("published", "delivered"), permissions__share_gallery=True,
        permissions__view_gallery=True,
    ).exclude(sharing_preferences__show_cover=False).filter(~Q(cover_image="") | Q(photos__is_cover=True))
    live = Preview.objects.filter(namespace=namespace(), ready=True)
    if after:
        candidates = candidates.filter(public_id__gt=after)
        live = live.filter(gallery_uuid__gt=after)
    ids = candidates.order_by().values_list("public_id", flat=True).union(
        live.order_by().values_list("gallery_uuid", flat=True)
    ).order_by("public_id")
    page = list(ids[:101])
    for key in page[:100]:
        generate.delay(str(key))
    if len(page) > 100:
        reconcile.apply_async(args=[str(page[99])], countdown=30)
    if not after:
        collect()
