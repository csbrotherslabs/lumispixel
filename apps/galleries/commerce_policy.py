from django.core.exceptions import ValidationError
from django.db.models import Q

from .studio_catalog import CommerceEvent, StudioPrint


def revision(studio):
    return str(CommerceEvent.objects.filter(photographer=studio).order_by("-pk").values_list("pk", flat=True).first() or 0)


def lock_revision(studio, expected):
    type(studio).objects.select_for_update().get(pk=studio.pk)
    current = revision(studio)
    if current != expected:
        raise ValidationError("Commerce changed. Reload and review the latest prices and settings.")
    return current


def available_offers(studio):
    return StudioPrint.objects.filter(price_list__photographer=studio, active=True).filter(
        Q(variant=None) | Q(variant__active=True, variant__product__photographer=studio,
                            variant__product__state="active"))
