"""Owner-only role provisioning; no implicit privilege expansion."""
from django.db import transaction
from django.core.exceptions import PermissionDenied
from apps.dashboard.access import access_for
from apps.dashboard.models import StudioRole, StudioRolePermission
from apps.dashboard.permission_catalog import TEMPLATES


@transaction.atomic
def ensure_default_roles(user, studio):
    access = access_for(user, studio=studio)
    if access.membership is not None:
        raise PermissionDenied
    roles = {}
    for code, (name, permissions, scope) in TEMPLATES.items():
        role, created = StudioRole.objects.get_or_create(studio=studio, code=code,
            defaults={"name": name, "protected": code == "owner"})
        if created:
            StudioRolePermission.objects.bulk_create([
                StudioRolePermission(role=role, permission=p, scope=scope) for p in sorted(permissions)
            ])
        roles[code] = role
    return roles
