from django import template
from apps.core.public_performance import public_phase
from apps.notifications.visibility import visible_notifications, _visible_notifications_for_current

register = template.Library()


@register.simple_tag(takes_context=True)
def unread_notifications(context):
    request = context.get("request")
    if not request or not request.user.is_authenticated:
        return 0
    with public_phase(request, "notifications"):
        snapshot = getattr(request, "_public_navigation_data", None)
        if snapshot is not None and snapshot["user_id"] == request.user.pk:
            return snapshot["unread"]
        cached = getattr(request, "_notification_unread", None)
        if request.method in ("GET", "HEAD") and cached is not None and cached[0] == request.user.pk:
            return cached[1]
        current = getattr(request, "_internal_read_actor", None)
        if (request.method in ("GET", "HEAD") and getattr(request, "_internal_shell", False)
                and current is not None and current.pk == request.user.pk):
            unread = _visible_notifications_for_current(current).filter(is_read=False).count()
        else:
            unread = visible_notifications(request.user).filter(is_read=False).count()
        if request.method in ("GET", "HEAD"):
            request._notification_unread = (request.user.pk, unread)
        return unread
