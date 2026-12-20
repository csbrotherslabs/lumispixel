"""Fast reliability gate for CI.

This module deliberately aggregates the targeted reliability contracts so CI
can fail early before the full Django suite. The underlying tests remain in
their domain modules and still run in the complete suite.
"""

from config.test_celery_reliability import CeleryReliabilityContractTests
from config.test_external_retry_strategy import ExternalRetryContractTests
from config.test_reliability_failure_isolation import SupportFailureIsolationTests
from apps.galleries.test_idempotency import MultipartCompletionIdempotencyTests
from apps.galleries.test_recovery_degraded import RecoveryAndDegradedBehaviorTests
from apps.galleries.test_storage_cleanup import GalleryStorageDeletionTests
from apps.internal_ops.test_iw17_reliability import DependencyRecoveryTests, LocalMediaRecoveryTests
from apps.internal_ops.test_iw17_restore_tools import RestoreToolTests
from apps.internal_ops.test_iw18_restore_guard import RestoreGuardTests
from apps.internal_ops.test_iw18_recovery_evidence import RecoveryEvidenceTests
from apps.internal_ops.test_iw17_collector import CollectorCycleTests
from apps.internal_ops.test_iw18_monitor_alerts import DurableAlertTests


# Imports are intentionally the gate: Django's test discovery executes these
# TestCase classes when CI targets config.test_reliability_gate.
__all__ = [
    "CeleryReliabilityContractTests",
    "ExternalRetryContractTests",
    "SupportFailureIsolationTests",
    "MultipartCompletionIdempotencyTests",
    "RecoveryAndDegradedBehaviorTests",
    "GalleryStorageDeletionTests",
    "DependencyRecoveryTests",
    "LocalMediaRecoveryTests",
    "RestoreToolTests",
    "RestoreGuardTests",
    "RecoveryEvidenceTests",
    "CollectorCycleTests",
    "DurableAlertTests",
]
