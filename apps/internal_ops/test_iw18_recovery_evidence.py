import unittest
from datetime import datetime, timedelta, timezone
from .iw18_recovery_evidence import recovery_objectives, rollback_disposition

INCIDENT = datetime(2026,12,19,12,tzinfo=timezone.utc)


class RecoveryEvidenceTests(unittest.TestCase):
    def measure(self,rpo,rto,pitr=True):
        return recovery_objectives(incident=INCIDENT,
               latest_recovered_commit=INCIDENT-timedelta(seconds=rpo),
               reopened=INCIDENT+timedelta(seconds=rto), pitr_verified=pitr)

    def test_exact_targets(self):
        result=self.measure(3600,14400)
        self.assertTrue(result["within_observed_objectives"])
        self.assertEqual((result["rpo_seconds"],result["rto_seconds"]),(3600,14400))

    def test_exceeding_either_objective_fails(self):
        self.assertFalse(self.measure(3601,100)["within_observed_objectives"])
        self.assertFalse(self.measure(30,14401)["within_observed_objectives"])

    def test_provisional_logical_objective_not_pitr_evidence(self):
        result=self.measure(86400,14400,False)
        self.assertTrue(result["within_observed_objectives"])
        self.assertFalse(result["pitr_verified"])
        self.assertFalse(self.measure(86401,14400,False)["within_observed_objectives"])

    def test_invalid_timeline_and_unknown_pitr_rejected(self):
        for rpo,rto,pitr in ((-1,1,True),(1,-1,True),(1,1,None)):
            with self.subTest(rpo=rpo,rto=rto,pitr=pitr),self.assertRaises(ValueError):
                self.measure(rpo,rto,pitr)
        with self.assertRaises(ValueError):
            recovery_objectives(incident=INCIDENT.replace(tzinfo=None),
                latest_recovered_commit=INCIDENT,reopened=INCIDENT,pitr_verified=True)

    def test_rollback_needs_all_evidence_and_never_auto_executes(self):
        base=dict(prior_artifact_verified=True,schema_compatible=True,
                  migration_state_verified=True,destructive_change=False)
        self.assertEqual(rollback_disposition(**base),"eligible_for_operator_rehearsal")
        for key in base:
            with self.subTest(key=key):
                self.assertEqual(rollback_disposition(**{**base,key:None}),"hold_and_verify")
        self.assertEqual(rollback_disposition(**{**base,"destructive_change":True}),
                         "contain_restore_reconcile")
