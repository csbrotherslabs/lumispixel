"""Read-only assets for the authenticated Client Access editor."""
from base64 import b64encode
from io import BytesIO

from django.http import Http404, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from PIL import Image

from apps.galleries.photo_downloads import _stamp
from .imaging import SIZE
from .preferences import studio_image
from .service import resolve
from .watermarks import SIZES, SocialMark, logo_name, mark_layer, studio_label


def png(image):
    out = BytesIO()
    image.save(out, "PNG")
    return "data:image/png;base64," + b64encode(out.getvalue()).decode("ascii")


@never_cache
@require_GET
def editor_assets(request, gallery):
    access = request.studio_access
    if gallery.photographer_id != request.studio.pk or (
            access.membership is not None and not access.allows_action("galleries.update")):
        raise Http404
    source = resolve(gallery)
    if not source:
        raise Http404
    cover = source.photo.delivery_url if source.photo else studio_image(gallery)
    if not cover:
        raise Http404
    studio = gallery.photographer
    label = studio_label(studio)
    layers = {}
    for size, _ in SIZES:
        mark = SocialMark(" ".join(label.split())[:100], 1, "text", "bl", size, 100, "")
        layers[size] = png(mark_layer(SIZE, mark))
    logo = logo_name(studio)
    if logo:
        layer = mark_layer(SIZE, mark._replace(style="logo", size="large", logo=logo), fallback=False)
        if layer is not None:
            layers["logo"] = png(layer)
    for density in range(1, 6):
        frame = Image.new("RGBA", SIZE)
        _stamp(frame, label[:100], density)
        layers[str(density)] = png(frame)
    response = JsonResponse(dict(cover=cover, layers=layers,
                                 crop={k: source.options[k] for k in ("x", "y", "zoom", "fit")}))
    response["Referrer-Policy"] = "no-referrer"
    return response
