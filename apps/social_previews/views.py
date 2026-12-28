import logging

from django.http import HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.galleries.storage import gallery_photo_storage

from .imaging import LIMIT
from .service import current

logger = logging.getLogger(__name__)


@never_cache
@require_safe
def image(request, public_id, version):
    """Public rendition only. No sign-in, invitation, user-agent or source fallback."""
    row = current(public_id, version)
    if not row:
        return HttpResponse(status=404)
    try:
        with gallery_photo_storage().open(row.key, "rb") as handle:
            data = handle.read(LIMIT)
    except FileNotFoundError:
        return HttpResponse(status=404)
    except Exception:
        logger.exception("Unable to read social rendition %s", row.pk)
        return HttpResponse(status=503)
    if (len(data) >= LIMIT or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9")
            or not current(public_id, version)):
        return HttpResponse(status=404)
    response = HttpResponse(data, content_type="image/jpeg")
    response["Content-Length"] = str(len(data))
    response["X-Content-Type-Options"] = "nosniff"
    response["X-Robots-Tag"] = "noindex, noarchive"
    return response
