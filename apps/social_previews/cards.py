"""Studio card composition uses only the current social derivative."""
from base64 import b64encode

from django.http import HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.galleries.sharing_policy import preference
from .service import current, digest, resolve
from .views import image
from .watermarks import studio_label


def snapshot(request, scoped, pk):
    access = request.studio_access
    if access.membership is not None and not access.allows_action("galleries.update"):
        return None
    gallery = scoped(request).filter(pk=pk, photographer_id=request.studio.pk).first()
    if not gallery:
        return None
    row = current(gallery.public_id)
    if not row:
        return None
    source = resolve(gallery)
    if not source or row.revision != source.revision:
        return None
    meta = dict(title=gallery.name if preference(gallery, "show_title") else "LumisPixel Gallery",
                brand=studio_label(gallery.photographer)[:100], marked=bool(source.options["mark"]))
    meta["version"] = digest([row.pk, row.revision, meta])
    return gallery.public_id, row.pk, meta


@never_cache
@require_GET
def card_assets(request, scoped, pk):
    state = snapshot(request, scoped, pk)
    if not state:
        return HttpResponse(status=404)
    public_id, key, meta = state
    if "version" in request.GET:
        return HttpResponse(status=204 if request.GET["version"] == meta["version"] else 409)
    result = image(request, public_id, key)
    if result.status_code != 200:
        return result
    if snapshot(request, scoped, pk) != state:
        return HttpResponse(status=409)
    response = JsonResponse(dict(meta, jpeg=b64encode(result.content).decode("ascii")))
    response["X-Content-Type-Options"] = "nosniff"
    return response
