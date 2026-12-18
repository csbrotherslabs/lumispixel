"""Reporting gates are strictly additive to source authorization."""
from django.core.exceptions import PermissionDenied
from ..access import Capability, has_capability, can_view_system_key
from ..intelligence_contracts import fresh_actor, authorize_actor
from .registry import REPORTS

def _identity(actor, capability):
    current = fresh_actor(actor)
    if (not current.can_login or current.account_status != current.AccountStatus.ACTIVE
            or not current.email_verified or current.required_password_reset
            or not has_capability(current, capability)):
        raise PermissionDenied
    return current

def _definition(current, key):
    if not isinstance(key, str):
        raise PermissionDenied
    definition = REPORTS.get(key)
    if definition is None or not definition.available:
        raise PermissionDenied
    if not all(has_capability(current, cap) for cap in definition.capabilities):
        raise PermissionDenied
    if definition.any_capabilities and not any(has_capability(current, cap) for cap in definition.any_capabilities):
        raise PermissionDenied
    if definition.adapter == "worker_evidence" and not all(
            can_view_system_key(current, key) for key in ("platform.worker_responses",
                "platform.queue_backlog", "platform.scheduler", "platform.queue_age")):
        raise PermissionDenied
    for metric in definition.dependencies:
        authorize_actor(current, metric)
    return definition

def authorize_report(actor, key, capability=Capability.REPORTING_READ):
    if capability not in (Capability.REPORTING_READ, Capability.REPORTING_GENERATE,
                         Capability.REPORTING_EXPORT):
        raise PermissionDenied
    current = _identity(actor, Capability.REPORTING_READ)
    if not has_capability(current, capability):
        raise PermissionDenied
    definition = _definition(current, key)
    # Restricted mutable case scope is preview-only, even for superusers.
    if not definition.formats and capability != Capability.REPORTING_READ:
        raise PermissionDenied
    return current, definition

def catalog(actor):
    current = _identity(actor, Capability.REPORTING_READ)
    result = []
    for key in REPORTS:
        try:
            result.append(_definition(current, key))
        except PermissionDenied:
            continue
    return tuple(result)
