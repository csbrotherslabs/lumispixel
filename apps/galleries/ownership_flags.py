from django.conf import settings


def management_enabled():
    return getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False) is True
