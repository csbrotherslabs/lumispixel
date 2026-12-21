"""Legacy workspace URLs cannot select a tenant for a multi-studio account."""
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseRedirect
from django.utils.cache import patch_cache_control, patch_vary_headers

from .access import studio_account_eligible
from .models import StudioMembership
from .studio_external import is_scoped_external_match
from .workspace_links import scope_workspace_url


class StudioLegacyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        match = getattr(request, "resolver_match", None)
        if request.path_info.startswith("/photographer/workspace/") or (match and is_scoped_external_match(match)):
            patch_cache_control(response, private=True, no_store=True)
            patch_vary_headers(response, ("Cookie",))
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.user.is_authenticated:
            return None
        match = request.resolver_match
        path = request.path_info
        if not match:
            return None
        prefix = "/photographer/workspace/"
        if path.startswith(prefix + "studios/"):
            return None
        is_workspace = path.startswith(prefix) and match.url_name != "invitation_accept"
        is_external = is_scoped_external_match(match)
        if not (is_workspace or is_external):
            return None
        if not studio_account_eligible(request.user):
            raise PermissionDenied

        # Include former linked memberships: an old tab must not fall back
        # to a different studio after one of its memberships is suspended.
        studio_ids = set(StudioMembership.objects.filter(user=request.user).values_list("studio_id", flat=True))
        owned = getattr(request.user, "photographer_profile", None)
        if owned:
            studio_ids.add(owned.pk)
        if len(studio_ids) <= 1:
            return None

        if request.method not in ("GET", "HEAD", "OPTIONS"):
            response = HttpResponse("Open the intended studio workspace before submitting this request.", status=409)
        elif path != prefix or is_external:
            from .workspace_selection import workspace_unavailable
            return workspace_unavailable(request)
        else:
            from .workspace_selection import preferred_access, studio_destination, workspace_unavailable
            from .access import available_studio_accesses
            accesses = available_studio_accesses(request.user)
            if not accesses:
                return workspace_unavailable(request)
            selected = preferred_access(request.user, accesses) or accesses[0]
            response = HttpResponseRedirect(studio_destination(selected))
        patch_cache_control(response, private=True, no_store=True)
        return response
