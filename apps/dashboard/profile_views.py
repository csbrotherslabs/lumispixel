from django.contrib.auth.decorators import login_required
from apps.dashboard.workspace_links import reverse, redirect
from django.shortcuts import render

from django.views.decorators.http import require_GET

from apps.accounts.models import User
from apps.dashboard.access import request_studio_access, available_studio_accesses
from apps.dashboard.identity import personal_photo_url


def _initials(name):
    return "".join(part[:1] for part in name.split()[:2]).upper() or "LP"


@login_required
@require_GET
def photographer_profile(request):
    """Show the signed-in person's profile; editing belongs in account settings."""
    if not request.user.can_login or not request.user.can_use_photographer_workspace:
        return redirect("accounts:post-login-redirect")
    access = request_studio_access(request)
    name = request.user.full_name or request.user.email
    owned_studio = getattr(request.user, "photographer_profile", None)
    memberships = [a.membership for a in available_studio_accesses(request.user) if a.membership is not None]
    contexts = []
    if request.user.has_client_profile:
        contexts.append({"label": "Personal photo space", "kind": "Client", "icon": "bi-images"})
    if owned_studio:
        contexts.append({"label": owned_studio.business_name or owned_studio.display_name or "My photography business", "kind": "Owner", "icon": "bi-building"})
    for item in memberships:
        contexts.append({"label": item.studio.business_name or item.studio.display_name or "Photography studio", "kind": item.get_role_display(), "icon": "bi-people"})
    image_url = personal_photo_url(request.user)
    return render(request, "photographer_workspace/profile.html", {
        "page_title": "My Profile",
        "hide_topbar_heading": True,
        "hide_workspace_sidebar": True,
        "identity": {"name": name, "initials": _initials(name), "image_url": image_url, "image_alt": f"{name} profile photo" if image_url else ""},
        "profile_user": request.user,
        "current_access": access,
        "contexts": contexts,
        "workspace_url": reverse("photographer_workspace:dashboard"),
        "account_status_label": User.AccountStatus(request.user.account_status).label,
    })
