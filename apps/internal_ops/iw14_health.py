"""Explainable review reasons, not a predictive score or automated action."""
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from .customer_command import live_cohort, utc_day
from .customer_segments import predicate, segment_scope
from .intelligence_contracts import authorize
from .iw14_events import _enabled

RULE_VERSION = 1


def onboarding_review(actor, workspace_id):
    """One authorized retained owner-account record, using IW6's age rule.

    No contact details, private notes or account security fields returned.
    No route or new authority; callers must preserve existing detail scope.
    """
    authorize(actor, "growth.observed_owner_onboarding_attention")
    if not _enabled("IW14_EVENT_PROCESSING_ENABLED"):
        return ()
    if type(workspace_id) is not int or not 0 < workspace_id <= 2**63-1:
        raise PermissionDenied
    observed = timezone.now()
    scope = live_cohort(actor, "photographer_profiles").filter(photographer_profile__pk=workspace_id)
    if not scope.exists():
        raise PermissionDenied
    _, _, _, _, condition = segment_scope(actor, "onboarding_7d", utc_day(observed).isoformat())
    if not scope.filter(condition).exists():
        return ()
    return ({"code": "owner_account_onboarding_7d", "rule_version": RULE_VERSION,
             "observed_at": observed, "recommendation": "Review onboarding in the existing customer record."},)


def onboarding_attention_count(now):
    """Worker-only owner subset of the existing IW6 account segment."""
    from .customer_identity import _facts
    return _facts().filter(photographer_profile__isnull=False).filter(
        predicate("onboarding_7d", utc_day(now))).count()
