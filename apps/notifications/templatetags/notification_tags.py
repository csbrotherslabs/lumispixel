from django import template
from apps.core.public_performance import public_phase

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
        return request.user.notifications.filter(is_read=False).count()
