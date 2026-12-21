"""Workspace selection is a navigation preference, never an authorization grant."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.cache import patch_cache_control
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from .access import available_studio_accesses
from .studio_urls import studio_url


def preferred_access(user, accesses=None):
    accesses = available_studio_accesses(user) if accesses is None else accesses
    return next((item for item in accesses if item.studio.pk == user.preferred_studio_id), None)


def studio_destination(access):
    if access.membership is None and not access.studio.onboarding_completed:
        return reverse("photographers:setup-dashboard")
    return studio_url(access.studio, "photographer_workspace:dashboard")


def workspace_settings_destination(user):
    accesses = available_studio_accesses(user)
    selected = preferred_access(user, accesses) or (accesses[0] if accesses else None)
    if selected is None or not selected.allows_view("settings"):
        return ""
    return studio_url(selected.studio, "photographer_workspace:settings")


def remember_workspace(user, *, access=None):
    # Persist only the preference. Every subsequent URL is independently authorized.
    user.last_active_workspace = User.Workspace.PHOTOGRAPHER if access else User.Workspace.CLIENT
    fields = ["last_active_workspace", "updated_at"]
    if access:
        user.preferred_studio_id = access.studio.pk
        fields.append("preferred_studio")
    user.save(update_fields=fields)


@login_required
@require_POST
def select_workspace(request):
    user = request.user
    if not user.can_login or user.required_password_reset:
        raise PermissionDenied
    if not user.email_verified:
        return redirect("accounts:email-verification-required")
    selection = request.POST.get("workspace", "")
    if selection == "client":
        if not user.has_client_profile:
            raise PermissionDenied
        remember_workspace(user)
        response = redirect("clients:dashboard" if user.client_profile.onboarding_completed else "clients:setup-dashboard")
    elif selection.startswith("studio:"):
        studio_id = selection.removeprefix("studio:")
        access = next((item for item in available_studio_accesses(user)
                       if str(item.studio.pk) == studio_id), None)
        if access is None:
            raise PermissionDenied
        remember_workspace(user, access=access)
        response = redirect(studio_destination(access))
    else:
        return HttpResponseBadRequest("Choose an available workspace.")
    patch_cache_control(response, private=True, no_store=True)
    return response


@login_required
def workspace_unavailable(request):
    """Recovery page without disclosing the inaccessible studio's identity."""
    response = render(request, "photographer_workspace/workspace_unavailable.html", status=403)
    patch_cache_control(response, private=True, no_store=True)
    return response
