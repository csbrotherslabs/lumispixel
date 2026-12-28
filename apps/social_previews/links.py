"""Canonical public links. Invitation paths and current query strings are never inputs."""
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.urls import reverse


def absolute(request, path):
    base = getattr(settings, "PUBLIC_BASE_URL", "").strip() or request.build_absolute_uri("/")
    origin = urlsplit(base)
    if (origin.scheme not in {"https", "http"} or not origin.hostname or origin.username is not None
            or origin.query or origin.fragment or origin.path not in ("", "/") or "\\" in origin.netloc):
        raise ImproperlyConfigured("DJANGO_PUBLIC_BASE_URL must be an HTTP(S) origin.")
    local = origin.hostname in {"localhost", "127.0.0.1", "::1", "testserver"}
    scheme = origin.scheme if local else "https"
    return urlunsplit((scheme, origin.netloc, path, "", ""))


def gallery_url(request, public_id):
    return absolute(request, reverse("galleries:stable_gallery_access", args=[public_id]))


def artwork_url(request, asset):
    """Only static artwork may use the configured static CDN."""
    if not asset:
        return ""
    parts = urlsplit(asset)
    if parts.query or parts.fragment or parts.username is not None:
        return ""
    if parts.netloc:
        if parts.scheme not in ("", "https", "http"):
            return ""
        return urlunsplit(("https", parts.netloc, parts.path, "", ""))
    if parts.scheme:
        return ""
    return absolute(request, "/" + parts.path.lstrip("/"))
