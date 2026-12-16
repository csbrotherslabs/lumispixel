"""Bounded native integer keyset pages, replay-safe after interrupted scans."""
from django.db import transaction
from .models import EmailEvidenceCursor


@transaction.atomic
def candidate_page(key, queryset, limit):
    if not 1 <= limit <= 500:
        raise ValueError("Invalid evidence scan limit")
    cursor, _ = EmailEvidenceCursor.objects.select_for_update().get_or_create(key=key)
    ids = list(queryset.filter(pk__gt=cursor.last_pk).order_by("pk").values_list("pk", flat=True)[:limit])
    if not ids and cursor.last_pk:
        ids = list(queryset.order_by("pk").values_list("pk", flat=True)[:limit])
    cursor.last_pk = ids[-1] if len(ids) == limit else 0
    cursor.save(update_fields=["last_pk", "updated_at"])
    return ids
