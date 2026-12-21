from django.db.models import Q
from .access import Capability, has_capability, system_alert_prefixes
from .models import SystemIncident, MaintenanceWindow
from .incident_policies import POLICIES


def scope(rows, user, actor):
    if not has_capability(user, Capability.SYSTEM_INCIDENT_READ, actor):
        return rows.none()
    rows = rows.filter(dependency__in=POLICIES)
    prefixes = system_alert_prefixes(user, actor)
    if prefixes is None:
        return rows
    condition = Q(pk__in=[])
    for prefix in prefixes:
        condition |= Q(dependency__startswith=prefix)
    return rows.filter(condition)


def visible_incidents(user, actor=None):
    return scope(SystemIncident.objects.all(), user, actor)


def visible_maintenance(user, actor=None):
    return scope(MaintenanceWindow.objects.all(), user, actor)
