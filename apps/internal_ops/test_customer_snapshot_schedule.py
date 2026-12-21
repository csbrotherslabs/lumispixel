from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from .tasks import refresh_customer_snapshot, refresh_customer_segment_snapshot


class CustomerSnapshotScheduleTests(SimpleTestCase):
    @override_settings(IW6_CUSTOMER_SNAPSHOT_ENABLED=False)
    @patch("apps.internal_ops.customer_command.refresh_customer_command")
    @patch("apps.internal_ops.customer_segments.refresh_customer_segments")
    def test_disabled_tasks_never_collect(self, segments, population):
        self.assertEqual(refresh_customer_snapshot.run(), {"status": "disabled"})
        self.assertEqual(refresh_customer_segment_snapshot.run(), {"status": "disabled"})
        population.assert_not_called()
        segments.assert_not_called()

    @override_settings(IW6_CUSTOMER_SNAPSHOT_ENABLED=True)
    @patch("apps.internal_ops.customer_command.refresh_customer_command")
    @patch("apps.internal_ops.customer_segments.refresh_customer_segments")
    def test_enabled_tasks_use_existing_collectors(self, segments, population):
        observed = timezone.now()
        population.return_value = segments.return_value = observed
        expected = {"status": "measured", "calculated_at": observed.isoformat()}
        self.assertEqual(refresh_customer_snapshot.run(), expected)
        self.assertEqual(refresh_customer_segment_snapshot.run(), expected)
        population.assert_called_once_with()
        segments.assert_called_once_with()

@override_settings(IW6_CUSTOMER_SNAPSHOT_ENABLED=True)
class CustomerSnapshotPublicationTests(TestCase):
    def test_collectors_publish_valid_populations(self):
        from apps.accounts.models import PhotographerProfile, User
        from .customer_command import VERSION as population_version
        from .customer_segments import VERSION as segment_version
        from .models import CustomerCommandSnapshot, CustomerSegmentSnapshot

        user = User.objects.create_user(email="snapshot-refresh@example.com", password="test-pass-123")
        PhotographerProfile.objects.create(user=user, onboarding_completed=True)

        self.assertEqual(refresh_customer_snapshot.run()["status"], "measured")
        self.assertEqual(refresh_customer_segment_snapshot.run()["status"], "measured")
        population = CustomerCommandSnapshot.objects.get(version=population_version)
        segments = CustomerSegmentSnapshot.objects.get(version=segment_version)
        self.assertIsNotNone(population.calculated_at)
        self.assertIsNotNone(segments.calculated_at)
        self.assertIsNone(population.refresh_failed_at)
        self.assertIsNone(segments.refresh_failed_at)
        self.assertGreaterEqual(population.payload["counts"]["photographer_profiles"], 1)
        self.assertGreaterEqual(segments.payload["population"], 1)
