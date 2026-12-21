"""Private isolated-test download endpoint; no navigation activation."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponse
from django.views.decorators.http import require_GET

from .library import download
from .rendering import MIME


@require_GET
def report_download(request, request_id):
    try:
        format,data=download(request.user,request_id)
    except (PermissionDenied,ValidationError):
        raise Http404("Report unavailable.") from None
    response=HttpResponse(data,content_type=MIME[format])
    response["Content-Disposition"]=f'attachment; filename="lumispixel-report-{request_id}.{format}"'
    response["Cache-Control"]="private, no-store, max-age=0"
    response["X-Content-Type-Options"]="nosniff"
    response["Referrer-Policy"]="no-referrer"
    return response
