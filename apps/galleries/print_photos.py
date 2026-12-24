"""Use references only. Recheck client eligibility at every catalog read."""
import json

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import JsonResponse


def eligible(gallery):
    from .views import _client_ready_photos
    return _client_ready_photos(gallery).exclude(file="").order_by("created_at", "pk")


def photo_scope(gallery, post, previous):
    mode = post.get("photo_mode", "none")
    if mode not in ("none", "all", "selected") or (previous and "photo_mode" not in post):
        raise ValidationError("Review the photos for this catalog before saving.")
    if mode == "none":
        return None
    if mode == "all":
        return {"mode": "all"}
    try:
        ids = json.loads(post.get("photo_ids", "[]"))
    except (ValueError, RecursionError):
        raise ValidationError("Invalid photo selection.")
    if (not isinstance(ids, list) or not 0 < len(ids) <= 10000
            or any(not isinstance(i, str) or not i.isascii() or not i.isdigit()
                   or len(i) > 19 or not 0 < int(i) < 2**63 for i in ids)):
        raise ValidationError("Select between 1 and 10,000 visible photos.")
    if eligible(gallery).filter(pk__in=ids).count() != len(ids):
        raise ValidationError("Some selected photos are unavailable. Review your selection.")
    return {"mode": "selected", "ids": ids}


def photo_choices(request, gallery):
    rows = eligible(gallery)
    query = request.GET.get("q", "").strip()[:150]
    if query:
        rows = rows.filter(original_name__icontains=query)
    page = Paginator(rows, 24).get_page(request.GET.get("page"))
    items = []
    for photo in page:
        photo.gallery = gallery
        items.append({"id": str(photo.pk), "name": photo.original_name, "image": photo.thumbnail_url})
    response = JsonResponse({"items": items, "total": page.paginator.count,
                             "page": page.number, "pages": page.paginator.num_pages})
    response["Cache-Control"] = "private, no-store"
    return response


def catalog_photos(request, gallery, plan):
    scope = (plan or {}).get("photos")
    if not scope:
        return {}
    rows = eligible(gallery)
    if scope.get("mode") != "all":
        rows = rows.filter(pk__in=scope.get("ids", []))
    page = Paginator(rows, 12).get_page(request.GET.get("photo_page"))
    for photo in page:
        photo.gallery = gallery
    chosen = next((p for p in page if str(p.pk) == request.GET.get("photo")), None)
    return {"print_page": page, "print_photo": chosen or next(iter(page), None)}
