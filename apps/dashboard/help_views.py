from apps.dashboard.workspace_links import redirect


from .views import photographer_workspace_required
from django.utils import timezone
from apps.core.support_context import safe_related_url


@photographer_workspace_required
def workspace_help(request):
    """Send photographer workspace users to the real LumisPixel Help Center."""
    request.session["support_workspace_context"] = {
        "uid": str(request.user.pk), "studio_id": request.studio.pk,
        "at": timezone.now().timestamp(),
        "page": safe_related_url(request, request.META.get("HTTP_REFERER", "")),
    }
    return redirect("support_help_center")
