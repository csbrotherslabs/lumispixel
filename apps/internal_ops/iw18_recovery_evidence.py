"""Offline recovery objective arithmetic and conservative rollback decisions."""
from datetime import datetime, timezone


def recovery_objectives(*, incident, latest_recovered_commit, reopened, pitr_verified):
    """Use verified timestamps, never dump duration as achieved RPO or RTO.

    The provisional 24h logical-backup target is not a production PITR waiver.
    Reopening must include application checks and reconciled durable work.
    """
    times = (incident, latest_recovered_commit, reopened)
    if (type(pitr_verified) is not bool or
        any(not isinstance(t, datetime) or t.utcoffset() is None for t in times)):
        raise ValueError("Verified timezone-aware recovery timeline required.")
    incident, latest_recovered_commit, reopened = (t.astimezone(timezone.utc) for t in times)
    if not latest_recovered_commit <= incident <= reopened:
        raise ValueError("Verified recovery timeline required in chronological order.")
    rpo = (incident - latest_recovered_commit).total_seconds()
    rto = (reopened - incident).total_seconds()
    target = 3600 if pitr_verified else 86400
    return {"rpo_seconds": rpo, "rto_seconds": rto,
            "rpo_target_seconds": target, "rto_target_seconds": 14400,
            "within_observed_objectives": rpo <= target and rto <= 14400,
            "pitr_verified": pitr_verified}


def rollback_disposition(*, prior_artifact_verified, schema_compatible,
                         migration_state_verified, destructive_change):
    """Advisory only. Never authorize or execute a rollback."""
    values = (prior_artifact_verified, schema_compatible, migration_state_verified,
              destructive_change)
    if any(type(v) is not bool and v is not None for v in values):
        raise ValueError("Explicit verification state required.")
    if destructive_change is True:
        return "contain_restore_reconcile"
    if (prior_artifact_verified is True and schema_compatible is True and
        migration_state_verified is True and destructive_change is False):
        return "eligible_for_operator_rehearsal"
    return "hold_and_verify"
