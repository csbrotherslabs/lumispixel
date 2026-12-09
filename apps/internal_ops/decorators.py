from functools import partial, wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.http import Http404

from .access import can_enter_internal, has_capability, module_access


def internal_employee_required(view_func=None, *, conceal_ineligible_assignment=False):
    """Enforce entry before view work, optionally conceal scoped detail records.

    Preserve existing authentication and workspace-level 403 responses. Scoped
    ticket detail may conceal an active employee's revoked organizational
    assignment with a 404, before any lookup of the requested record.
    """
    if view_func is None:
        return partial(internal_employee_required,
                       conceal_ineligible_assignment=conceal_ineligible_assignment)

    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        if not request.user.is_active:
            raise PermissionDenied("Active LumisPixel employee access is required.")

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
                snapshot = User.objects.filter(pk=user.pk).select_related("employee_profile", "employee_profile__role", "employee_profile__department").annotate(
                    nav_unread=Coalesce(Subquery(unread, output_field=IntegerField()), Value(0))
                ).first()
                if snapshot is not None:
                    profile = relation.get_cached_value(snapshot)
                    relation.set_cached_value(actual, profile)
                    if profile is not None:
                        relation.field.set_cached_value(profile, actual)
                    request._notification_unread = (user.pk, snapshot.nav_unread)
        profile = getattr(user, "employee_profile", None)
        if not can_enter_internal(user, profile):
            if (conceal_ineligible_assignment and profile is not None
                    and profile.user_id == user.pk and profile.can_access_internal):
                raise Http404("Record not found.")
            raise PermissionDenied("Active LumisPixel employee access is required.")

        request.employee_profile = profile
        request.internal_module_access = module_access(user, profile)
        return view_func(request, *args, **kwargs)

    return wrapped



def internal_capability_required(capability):
    """Authenticate first and enforce the named capability before view work."""
    def decorate(view_func):
        @internal_employee_required
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not has_capability(request.user, capability, request.employee_profile):
                raise PermissionDenied("Internal operation access is required.")
            return view_func(request, *args, **kwargs)

        return wrapped
    return decorate
