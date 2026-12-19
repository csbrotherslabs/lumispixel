"""Discoverable isolated recovery checks; no actual dependency is disabled."""
from hashlib import sha256
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.db import OperationalError
from django.test import RequestFactory, TestCase
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.core import health
from apps.galleries.models import Gallery, GalleryPhoto
from .iw3_fixtures import assert_test_database, seed_workspaces


class DependencyRecoveryTests(TestCase):
    def setUp(self):
        assert_test_database()
        self.request = RequestFactory().get("/health/ready/")

    def check_response(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertJSONEqual(response.content, {"status": "ok" if status == 200 else "unavailable"})
        self.assertIn("no-store", response["Cache-Control"])

    def test_database_failure_short_circuits_broker_and_recovers(self):
        with patch.object(health, "_database_ready", side_effect=OperationalError("synthetic private")):
            with patch.object(health.Redis, "from_url") as broker, self.assertLogs(health.logger, "ERROR"):
                self.check_response(health.ready(self.request), 503)
                broker.assert_not_called()
        # Real isolated DB check; only the external broker is simulated.
        with patch.object(health.Redis, "from_url") as broker:
            self.check_response(health.ready(self.request), 200)
            broker.return_value.ping.assert_called_once()
            broker.return_value.close.assert_called_once()

    def test_broker_timeout_and_recovery_preserve_live_and_minimum_scope(self):
        with patch.object(health.Redis, "from_url") as broker:
            client = broker.return_value
            client.ping.side_effect = [RedisConnectionError("synthetic private"), True]
            with self.assertLogs(health.logger, "ERROR"):
                self.check_response(health.ready(self.request), 503)
            self.check_response(health.live(self.request), 200)
            self.check_response(health.ready(self.request), 200)
            self.assertEqual(client.ping.call_count, 2)
            self.assertEqual(client.close.call_count, 2)
            self.assertEqual(broker.call_args.kwargs["socket_timeout"], 2)
            self.assertEqual(broker.call_args.kwargs["socket_connect_timeout"], 2)

    def test_liveness_ignores_all_dependencies(self):
        with patch.object(health, "_database_ready", side_effect=AssertionError) as db, \
             patch.object(health, "_broker_ready", side_effect=AssertionError) as broker, \
             patch.object(health, "_storage_ready", side_effect=AssertionError) as storage:
            self.check_response(health.live(self.request), 200)
            db.assert_not_called()
            broker.assert_not_called()
            storage.assert_not_called()
        with patch.object(health, "_storage_ready", side_effect=AssertionError) as storage, \
             patch.object(health.Redis, "from_url"):
            self.check_response(health.ready(self.request), 200)
            storage.assert_not_called()


class LocalMediaRecoveryTests(TestCase):
    def test_synthetic_local_copy_restore_checks_bytes_and_owner(self):
        assert_test_database()
        seed_workspaces(0, 2)
        first, other = list(Gallery.objects.filter(
            photographer__slug__in=("iw3-studio-0", "iw3-studio-1")).order_by("pk"))
        name = f"galleries/{first.photographer_id}/{first.pk}/originals/recovery.jpg"
        payload = b"synthetic recovery object: no customer data"
        photo = GalleryPhoto(gallery=first, photographer_id=first.photographer_id,
                             file=name, original_name="recovery.jpg", file_size=len(payload))
        GalleryPhoto.objects.bulk_create([photo])
        with TemporaryDirectory() as hot_dir, TemporaryDirectory() as archive_dir:
            hot = FileSystemStorage(location=hot_dir)
            archive = FileSystemStorage(location=archive_dir)
            photo.file.storage = hot
            self.assertEqual(hot.save(name, ContentFile(payload)), name)
            with photo.open_owned_file() as source:
                digest = sha256(source.read()).hexdigest()
            self.assertEqual(archive.save(name, ContentFile(payload)), name)
            hot.delete(name)
            self.assertFalse(hot.exists(name))
            with archive.open(name, "rb") as recovered:
                self.assertEqual(hot.save(name, ContentFile(recovered.read())), name)
            with photo.open_owned_file() as restored:
                data = restored.read()
            self.assertEqual(len(data), photo.file_size)
            self.assertEqual(sha256(data).hexdigest(), digest)
            photo.photographer_id = other.photographer_id
            with self.assertRaises(SuspiciousFileOperation):
                photo.open_owned_file()
