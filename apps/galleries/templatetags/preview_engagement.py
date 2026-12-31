"""Support private preview renders that supply no engagement context."""
from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def recover_preview_toolbar(context):
    request = context.get("request")
    gallery = context.get("gallery")
    access = getattr(request, "studio_access", None)
    if not (context.get("is_photographer_preview") and access and gallery
            and request.user.is_authenticated and request.method == "GET"):
        return None

    from apps.dashboard.route_permissions import require_route
    from apps.dashboard.views import _accessible_galleries
    from apps.galleries.models import GalleryPermission, GallerySettings
    from apps.galleries.preview import preview_toolbar
    from apps.galleries.sharing_policy import pending_access

    require_route(access, "gallery_preview", request.method)
    scoped = _accessible_galleries(request).active().filter(pk=gallery.pk).first()
    if scoped is None:
        return None
    policy = GalleryPermission.objects.filter(gallery=scoped).first() or pending_access(scoped)
    config = GallerySettings.objects.filter(gallery=scoped).first() or GallerySettings(gallery=scoped)
    toolbar, _ = preview_toolbar(request, scoped, policy, config)
    return toolbar
