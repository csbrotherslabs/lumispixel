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
    prefix = "/photographer/workspace/"
    if not url.startswith(prefix):
        raise ValueError("Not a workspace URL")
    return reverse("studio_workspace_entry", kwargs={"studio_id": studio.pk}) + url[len(prefix):]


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



from django.views.decorators.http import require_safe
from django.urls import resolve
from django.utils.cache import patch_cache_control


# Explicitly opt in only the dashboard and read-only module landing pages.
# Mutation routes and pages with unaudited external actions remain disabled.
READ_ONLY_ROUTES = frozenset({
    "dashboard", "bookings", "galleries", "clients", "schedule",
    "invoices", "financial_overview", "transactions", "analytics", "leads", "crm",
})


@bind_studio
@require_safe
def studio_entry(request, workspace_path=""):
    """Dispatch to the original workspace view with its original permission name."""
    from django.http import Http404
    prefix = reverse("photographer_workspace:dashboard")
    match = resolve(prefix + workspace_path)
    if match.namespace != "photographer_workspace" or match.url_name not in READ_ONLY_ROUTES:
        raise Http404
    # Until navigation is scoped, prevent links from silently switching a member\n    # into another studio. Only the legacy-default studio can render this page.\n    from .access import access_for\n    if access_for(request.user).studio.pk != request.studio.pk:\n        raise PermissionDenied("Scoped navigation is not yet available for this studio.")\n    original_match = request.resolver_match
    request.resolver_match = match
    try:
        response = match.func(request, *match.args, **match.kwargs)
    finally:
        request.resolver_match = original_match
    patch_cache_control(response, private=True, no_store=True)
    return response
