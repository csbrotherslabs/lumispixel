"""Read-only, minimum-disclosure view of selected process configuration.
No configuration discovery, credentials, live checks or activation decisions.
"""
from django.conf import settings
from django.core.exceptions import PermissionDenied

from .iw13_access import active_identity


# These are explicit, existing settings, not inferred from environment variable
# names. Equal-looking strings/integers are not accepted as booleans.
CONTROL_GROUPS = (
    ("Operational collection and monitoring", (
        ("Command Center aggregation", "IW5_AGGREGATION_ENABLED"),
        ("Worker observation", "IW10_WORKER_OBSERVATION_ENABLED"),
        ("Periodic service monitoring", "IW11_MONITORING_ENABLED"),
        ("External CDN observation", "IW11_EXTERNAL_CDN_ENABLED"),
        ("Queue observation", "IW11_QUEUE_OBSERVATION_ENABLED"),
        ("Redis capacity observation", "IW11_REDIS_CAPACITY_ENABLED"),
        ("Reliability workflows", "IW11_RELIABILITY_ENABLED"),
    )),
    ("Governed operations", (
        ("Customer lifecycle changes", "IW610_LIFECYCLE_ENABLED"),
        ("Customer notes write", "IW612_NOTES_WRITE_ENABLED"),
        ("Assignment reconciliation", "ASSIGNMENT_RECONCILIATION_ENABLED"),
        ("Security observation capture", "IW13_SECURITY_OBSERVATIONS_ENABLED"),
        ("Growth event capture", "IW14_EVENT_CAPTURE_ENABLED"),
        ("Growth event processing", "IW14_EVENT_PROCESSING_ENABLED"),
        ("Brevo production transport permission", "EMAIL_BREVO_PRODUCTION_ENABLED"),
        ("Development live email permission", "EMAIL_DEV_LIVE_ENABLED"),
    )),
    ("Sensitive operation safeguards", (
        ("Signed support mutations", "SUPPORT_REQUIRE_SIGNED_MUTATIONS"),
        ("Isolated validation settings", "LUMISPIXEL_ISOLATED_TEST_SETTINGS"),
    )),
)


def can_view_controls(current):
    """Presentation predicate only; the projection independently reloads identity."""
    return bool(current and current.is_authenticated and current.is_active
                and current.is_superuser and current.can_login
                and current.account_status == current.AccountStatus.ACTIVE
                and current.email_verified and not current.required_password_reset)


def configured_state(value):
    if value is True:
        return "Configured on"
    if value is False:
        return "Configured off"
    return "Not established"


def enterprise_controls(actor):
    if not can_view_controls(active_identity(actor)):
        raise PermissionDenied("Enterprise controls are restricted.")
    return tuple({
        "title": title,
        "rows": tuple({"label": label, "state": configured_state(getattr(settings, key, None))}
                      for label, key in entries),
    } for title, entries in CONTROL_GROUPS)
