"""Canonical public links. Invitation paths and current query strings are never inputs."""
from base64 import urlsafe_b64decode, urlsafe_b64encode
import re
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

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


def gallery_code(public_id):
    """Lossless public UUID spelling, never an invitation or an authorization grant."""
    value = public_id if isinstance(public_id, UUID) else UUID(str(public_id))
    return urlsafe_b64encode(value.bytes).decode("ascii").rstrip("=")


def decode_gallery_code(code):
    if not re.fullmatch(r"[A-Za-z0-9_-]{22}", code):
        raise ValueError("Invalid gallery code")
    public_id = UUID(bytes=urlsafe_b64decode(code + "=="))
    # Reject alternate spellings caused by nonzero padding bits.
    if gallery_code(public_id) != code:
        raise ValueError("Noncanonical gallery code")
    return public_id


def share_url(request, public_id):
    return absolute(request, reverse("short_gallery_access", args=[gallery_code(public_id)]))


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
