"""Explicit workspace routing through the existing business views."""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.urls import resolve, reverse
from django.utils.cache import patch_cache_control

from .access import request_studio_access
from .workspace_links import scope_workspace_url, workspace_link_context


def studio_url(studio, name, *, args=None, kwargs=None):
    """Build a studio URL independently of the active request context."""
    url = reverse(name, args=args, kwargs=kwargs)
    scoped = scope_workspace_url(url, studio_id=studio.pk)
    if scoped == url:
        raise ValueError("Not a studio-scoped workspace URL")
    return scoped


def bind_studio(view):
    """Authorize the URL tenant before invoking a workspace view."""
    @login_required
    @wraps(view)
    def wrapped(request, studio_id, *args, **kwargs):
        try:
            access = request_studio_access(request, studio_id=studio_id)
        except PermissionDenied:
            if request.method == "GET" and not request.headers.get("X-Requested-With") and "text/html" in request.headers.get("Accept", ""):
                from .workspace_selection import workspace_unavailable
                return workspace_unavailable(request)
            raise
        if access.studio.pk != studio_id:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapped


@bind_studio
def studio_entry(request, workspace_path=""):
    """Preserve the legacy view, route permission name and request method."""
    from .client_contracts import client_contracts
    from .workspace_settings import workspace_settings

    prefix = reverse("photographer_workspace:dashboard")
    # resolve() takes a path relative to the application's SCRIPT_NAME.
    from django.urls import get_script_prefix
    script_prefix = get_script_prefix().rstrip("/")
    if workspace_path.startswith("external/"):
        from .studio_external import is_scoped_external_match
        match = resolve("/" + workspace_path[len("external/"):])
        if not is_scoped_external_match(match):
            raise Http404
        # Existing sensitive owner APIs retain their original owner boundary.
        if request.studio_access.membership is not None:
            raise PermissionDenied
    else:
        match = resolve(prefix[len(script_prefix):] + workspace_path)
        if match.namespace == "photographer_workspace":
            if match.url_name == "invitation_accept":
                raise Http404
        elif match.func not in (workspace_settings, client_contracts):
            raise Http404

    # Enforce the same route permission ceiling for every authorized studio.
    # Direct views must not bypass the checks applied by the legacy decorator.
    access = request.studio_access
    if access.membership is not None:
        from .route_permissions import route_permission, route_actions
        if match.url_name != "profile":
            permission = route_permission(match.url_name)
            if permission is None or (permission != "workspace" and not access.allows(permission)):
                raise PermissionDenied
            if permission == "manage_members" and not access.allows("team"):
                raise PermissionDenied
            if not all(access.allows_action(action) for action in route_actions(match.url_name, request.method)):
                raise PermissionDenied

    original_match = request.resolver_match
    request.resolver_match = match
    try:
        from django.utils import timezone
        from .scheduling import studio_timezone
        with timezone.override(studio_timezone(request.studio)), workspace_link_context(request.studio.pk):
            response = match.func(request, *match.args, **match.kwargs)
            if hasattr(response, "render") and not response.is_rendered:
                response.render()
            if response.has_header("Location"):
                response["Location"] = scope_workspace_url(response["Location"])
    finally:
        request.resolver_match = original_match
    patch_cache_control(response, private=True, no_store=True)
    return response
