"""Request-local read optimization for audited, read-only marketing pages.

Never cache authorization or notification data across requests. The authenticated
user remains the session-validated instance; only related presentation reads
are coalesced. Workspace endpoints still perform their own authorization.
"""
from django.db.models import Count, Exists, IntegerField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce

PUBLIC_NAV_SNAPSHOT_ROUTES = frozenset({"core:index", "core:products", "core:pricing"})


def load_public_navigation(request):
    from apps.accounts.models import User
    from apps.dashboard.access import studio_account_eligible
    from apps.dashboard.professional import pending_invitations
    from apps.notifications.models import Notification
    from apps.notifications.visibility import noninternal_notifications, visible_notifications

    route = getattr(getattr(request, "resolver_match", None), "view_name", "")
    if route not in PUBLIC_NAV_SNAPSHOT_ROUTES or request.method not in ("GET", "HEAD"):
        return None
    user = request.user
    if not user.is_authenticated or not user.can_login:
        return None
    existing = getattr(request, "_public_navigation_data", None)
    if existing is not None and existing["user_id"] == user.pk:
        return existing
    unread = (noninternal_notifications(Notification.objects.filter(recipient_id=OuterRef("pk"), is_read=False))
              .order_by().values("recipient_id").annotate(total=Count("pk")).values("total"))
    eligible = studio_account_eligible(user)
    query = (User.objects.filter(pk=user.pk)
             .select_related("client_profile", "photographer_profile", "employee_profile",
                             "employee_profile__role", "employee_profile__department")
             .annotate(nav_unread=Coalesce(Subquery(unread, output_field=IntegerField()), Value(0))))
    if eligible:
        query = query.annotate(nav_invited=Exists(pending_invitations(user)))
    snapshot = query.first()
    if snapshot is None:
        return None
    # Use Django's one-to-one relation cache on the already authenticated
    # model, including negative lookups. Do not replace account/session fields.
    actual_user = getattr(request, "_cached_user", user)
    for name in ("client_profile", "photographer_profile", "employee_profile"):
        relation = User._meta.get_field(name)
        if not relation.is_cached(actual_user):
            related = relation.get_cached_value(snapshot)
            relation.set_cached_value(actual_user, related)
            if related is not None:
                relation.field.set_cached_value(related, actual_user)
    scoped_unread = (visible_notifications(user).filter(is_read=False).count()
                     if user.is_superuser or getattr(user, "employee_profile", None) is not None
                     else snapshot.nav_unread)
    result = {"user_id": user.pk, "unread": scoped_unread,
              "pending_invitation": bool(getattr(snapshot, "nav_invited", False))}
    request._public_navigation_data = result
    return result
