from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def internal_employee_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        # Combine the existing employee relation read with the presentation
        # count on GET/HEAD. Keep the authenticated instance and permission checks.
        user = request.user
        if request.method in ("GET", "HEAD"):
            from django.db.models import Count, IntegerField, OuterRef, Subquery, Value
            from django.db.models.functions import Coalesce
            from apps.accounts.models import User
            from apps.notifications.models import Notification
            actual = getattr(request, "_cached_user", user)
            relation = User._meta.get_field("employee_profile")
            if not relation.is_cached(actual):
                unread = Notification.objects.filter(recipient_id=OuterRef("pk"), is_read=False).order_by().values("recipient_id").annotate(total=Count("pk")).values("total")
                snapshot = User.objects.filter(pk=user.pk).select_related("employee_profile").annotate(
                    nav_unread=Coalesce(Subquery(unread, output_field=IntegerField()), Value(0))
                ).first()
                if snapshot is not None:
                    profile = relation.get_cached_value(snapshot)
                    relation.set_cached_value(actual, profile)
                    if profile is not None:
                        relation.field.set_cached_value(profile, actual)
                    request._notification_unread = (user.pk, snapshot.nav_unread)
        profile = getattr(user, "employee_profile", None)
        if request.user.is_superuser:
            request.employee_profile = profile
            return view_func(request, *args, **kwargs)

        if profile is None or not profile.can_access_internal:
            raise PermissionDenied("Active LumisPixel employee access is required.")

        request.employee_profile = profile
        return view_func(request, *args, **kwargs)

    return wrapped
