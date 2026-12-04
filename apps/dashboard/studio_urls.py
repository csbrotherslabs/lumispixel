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


from django.http import HttpResponse
from django.utils.html import format_html, format_html_join
from django.views.decorators.http import require_safe
from .access import available_studio_accesses


@bind_studio
@require_safe
def studio_entry(request):
    """Safe entry point while workspace-wide URL propagation is in progress."""
    access = request.studio_access
    links = format_html_join(
        "", '<li><a href="{}">{}</a></li>',
        ((studio_url(item.studio, "photographer_workspace:dashboard"),
          item.studio.business_name or item.studio.display_name or "Studio")
         for item in available_studio_accesses(request.user)),
    )
    response = HttpResponse(format_html(
        '<!doctype html><html lang="en"><title>Studio workspace</title>'
        '<main><h1>{}</h1><p>Studio access verified. Scoped workspace navigation '
        'is not yet enabled.</p><ul>{}</ul></main></html>',
        access.studio.business_name or access.studio.display_name or "Studio", links,
    ))
    response["Cache-Control"] = "private, no-store"
    return response
