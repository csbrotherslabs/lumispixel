"""On-demand workspace menu for authorized Internal users."""
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.core.context_processors import studio_navigation
from .decorators import internal_employee_required


@internal_employee_required
@require_GET
def workspace_options(request):
    # Do not resolve studio memberships on ordinary internal page requests.
    # The existing studio/client selection endpoints reauthorize each action.
    context = studio_navigation(request, include_internal_choices=True)
    context.update(
        internal_switcher=True,
        can_access_internal_workspace=True,
        workspace_current={"kind": "internal", "value": "internal", "name": "LumisPixel Internal"},
        professional_active=False,
    )
    return render(request, "partials/workspace_switcher_options.html", context)
