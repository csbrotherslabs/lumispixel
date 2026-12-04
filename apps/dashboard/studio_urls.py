"""Explicit workspace routing primitives.

Do not expose additional routes until their URL propagation and tenant
authorization have been audited.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from .access import request_studio_access


def studio_url(studio, name, *, args=None, kwargs=None):
    """Build an explicit workspace URL from a named legacy workspace route."""
    url = reverse(name, args=args, kwargs=kwargs)
    prefix = reverse("photographer_workspace:dashboard")
    if not url.startswith(prefix):
        raise ValueError("Not a workspace URL")
    return f"{prefix}studios/{studio.pk}/{url[len(prefix):]}"


def bind_studio(view):
    """Authorize the URL tenant before invoking a workspace view."""
    @login_required
    @wraps(view)
    def wrapped(request, studio_id, *args, **kwargs):
        access = request_studio_access(request, studio_id=studio_id)
        if access.studio.pk != studio_id:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapped
