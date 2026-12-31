"""Keep account-specific markup out of shared gallery pages."""
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.decorators.vary import vary_on_cookie


@never_cache
@vary_on_cookie
@require_GET
def gallery_account(request):
    if not request.user.is_authenticated or not request.user.can_login:
        return HttpResponse(status=204)
    # Render with the dashboard's normal, permission-scoped workspace context.
    return render(request, "galleries/components/gallery_account.html")
