"""Focused processing, telemetry, privacy and worker observation acceptance."""
import os
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch, mock_open
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.ai_engine.models import AIJob, ProcessingAttempt, WorkerObservation
from apps.ai_engine.telemetry import begin_attempt, finish_attempt
from apps.ai_engine.worker_observations import summarize_replies, collect_worker_observation
from apps.galleries.models import Gallery, GalleryPhoto
from apps.visual_search.models import FaceIndexJob, SemanticIndexJob, GallerySemanticSearchPolicy
from apps.visual_search.semantic_tasks import index_semantic_photo


class WorkerEvidenceTests(SimpleTestCase):
    def test_reply_summary_is_bounded_and_minimized(self):
        data = {"private-worker": [{"name": "celery", "secret": "not retained"}],
                "second-worker": [{"name": "visual_index"}]}
        self.assertEqual(summarize_replies(data, True), {"status": "observed", "responding_workers": 2,
            "default_queue_workers": 1, "visual_queue_workers": 1})
        self.assertEqual(summarize_replies(data, False)["visual_queue_workers"], None)
        self.assertIsNone(summarize_replies(None, True)["responding_workers"])
        self.assertEqual(summarize_replies({"a": [{"name": "visual_index"}]}, True)["default_queue_workers"], 0)
        self.assertEqual(summarize_replies({str(i): [] for i in range(120)}, True)["responding_workers"], 100)


class ProcessingEvidenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(email="iw10b-admin@example.invalid", password="test-password")
        cls.owner = User.objects.create_user(email="iw10b-private@example.invalid", password="test-password",
            primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.profile = PhotographerProfile.objects.create(user=cls.owner, slug="iw10b-studio")
        cls.gallery = Gallery.objects.create(photographer=cls.profile, name="PRIVATE-GALLERY-IW10B", slug="iw10b-gallery")
        cls.photo = GalleryPhoto.objects.create(gallery=cls.gallery, photographer=cls.profile,
            file=f"galleries/{cls.profile.pk}/{cls.gallery.pk}/originals/PRIVATE-KEY-IW10B.jpg",
            status=GalleryPhoto.Status.COMPLETED)
        cls.job = AIJob.objects.create(photographer=cls.profile, gallery=cls.gallery,
            task_type=AIJob.TaskType.BLUR_DETECTION)
        cls.face = FaceIndexJob.objects.create(photo=cls.photo, source_key=cls.photo.file.name,
            status="failed", last_error="PRIVATE-ERROR-IW10B")
        cls.semantic, _ = SemanticIndexJob.objects.get_or_create(photo=cls.photo, source_key=cls.photo.file.name,
            model_version="iw10b-test")
        cls.url = reverse("internal_ops:ai_operations")

    def test_gallery_attempts_are_observed_not_backfilled(self):
        self.assertEqual(ProcessingAttempt.objects.count(), 0)
        for status in ("running", "failed", "queued", "running", "completed"):
            self.job.status = status
            self.job.save(update_fields=["status", "updated_at"])
        rows = list(ProcessingAttempt.objects.filter(gallery_job=self.job).order_by("sequence"))
        self.assertEqual([(row.sequence, row.outcome) for row in rows], [(1, "failed"), (2, "completed")])
        self.assertTrue(all(row.ended_at >= row.started_at for row in rows))
        finish_attempt("gallery", self.job.pk, 2, "failed")
        rows[1].refresh_from_db()
        self.assertEqual(rows[1].outcome, "completed")

    def test_superseded_attempt_has_no_fabricated_duration(self):
        begin_attempt("face", self.face.pk, 1)
        begin_attempt("face", self.face.pk, 2)
        finish_attempt("face", self.face.pk, 1, "completed")
        first = ProcessingAttempt.objects.get(face_job=self.face, sequence=1)
        self.assertEqual(first.outcome, "interrupted")
        self.assertIsNone(first.ended_at)
        self.face.delete()
        self.assertFalse(ProcessingAttempt.objects.filter(face_job__isnull=False).exists())

    @override_settings(VISUAL_SEARCH_SEMANTIC_ENABLED=True, VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED=True)
    def test_semantic_stale_claim_cannot_publish(self):
        GallerySemanticSearchPolicy.objects.update_or_create(gallery=self.gallery, defaults={"processing_authorized": True})
        def supersede(stream):
            SemanticIndexJob.objects.filter(pk=self.semantic.pk).update(claim_token=uuid4())
            return [0.1]
        with patch("apps.visual_search.semantic_tasks.authorized", return_value=True), \
             patch("apps.visual_search.semantic_tasks.release_inference_connection"), \
             patch.object(GalleryPhoto, "open_owned_file", mock_open(read_data=b"image")), \
             patch("apps.visual_search.semantic_tasks.embed_image", side_effect=supersede), \
             patch("apps.visual_search.semantic_tasks.replace_photo") as publish:
            self.assertEqual(index_semantic_photo.run(self.semantic.pk), "superseded")
            publish.assert_not_called()
        attempt = ProcessingAttempt.objects.get(semantic_job=self.semantic)
        self.assertEqual(attempt.outcome, "interrupted")
        self.assertIsNone(attempt.ended_at)

    @override_settings(VISUAL_SEARCH_SEMANTIC_ENABLED=True, VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED=True)
    def test_semantic_completion_and_duplicate_delivery(self):
        GallerySemanticSearchPolicy.objects.update_or_create(gallery=self.gallery, defaults={"processing_authorized": True})
        with patch("apps.visual_search.semantic_tasks.authorized", return_value=True), \
             patch("apps.visual_search.semantic_tasks.release_inference_connection"), \
             patch.object(GalleryPhoto, "open_owned_file", mock_open(read_data=b"image")), \
             patch("apps.visual_search.semantic_tasks.embed_image", return_value=[0.1]), \
             patch("apps.visual_search.semantic_tasks.replace_photo") as publish:
            self.assertEqual(index_semantic_photo.run(self.semantic.pk), "indexed")
            self.assertEqual(index_semantic_photo.run(self.semantic.pk), "already_completed")
            publish.assert_called_once()
        self.assertEqual(ProcessingAttempt.objects.get(semantic_job=self.semantic).outcome, "completed")

    def test_pages_are_scoped_bounded_and_do_not_contact_broker(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url, {"section": "workers"}).status_code, 403)
        self.client.force_login(self.admin)
        with patch("apps.ai_engine.worker_observations.current_app.control.inspect") as inspect:
            for section in ("jobs", "attempts", "exceptions", "workers"):
                response = self.client.get(self.url, {"section": section, "pipeline": "face"})
                self.assertEqual(response.status_code, 200)
                for value in ("PRIVATE-GALLERY-IW10B", "PRIVATE-KEY-IW10B", "PRIVATE-ERROR-IW10B", self.owner.email):
                    self.assertNotContains(response, value)
            inspect.assert_not_called()
        self.assertEqual(self.client.get(self.url, {"section": "jobs", "pipeline": "bogus"}).status_code, 404)
        response = self.client.get(self.url, {"section": "exceptions", "pipeline": "face"})
        self.assertContains(response, "Processing failed")
        self.assertLessEqual(len(response.context["processing_rows"]), 50)

    @override_settings(IW10_WORKER_OBSERVATION_ENABLED=True, CELERY_DEDICATED_QUEUES_ENABLED=True)
    def test_worker_observation_unavailable_and_stale(self):
        with patch("apps.ai_engine.worker_observations.current_app.control.inspect") as inspect:
            inspect.return_value.active_queues.return_value = {"private-node": [{"name": "visual_index"}]}
            self.assertEqual(collect_worker_observation(), "observed")
            self.assertEqual(WorkerObservation.objects.get(pk=1).responding_workers, 1)
            inspect.return_value.active_queues.return_value = None
            self.assertEqual(collect_worker_observation(), "unavailable")
            self.assertIsNone(WorkerObservation.objects.get(pk=1).responding_workers)
        WorkerObservation.objects.filter(pk=1).update(observed_at=timezone.now()-timedelta(minutes=10))
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.url, {"section": "workers"}), "Stale")

    @override_settings(IW10_WORKER_OBSERVATION_ENABLED=False)
    def test_premium_empty_states_and_worker_evidence(self):
        self.client.force_login(self.admin)
        WorkerObservation.objects.all().delete()
        response=self.client.get(self.url,{"section":"workers"})
        self.assertContains(response,"Worker response evidence unavailable",count=1)
        self.assertContains(response,"Scheduled collection is disabled.")
        self.assertContains(response, '<strong data-worker-metric="responders">—</strong>', html=True)
        self.assertNotContains(response, 'data-worker-coverage="default"')
        response=self.client.get(self.url,{"section":"attempts","pipeline":"gallery"})
        self.assertContains(response,"No observed attempts in this window.",count=1)
        self.assertNotContains(response,'aria-label="Attempt table scroll area"')
        response=self.client.get(self.url,{"section":"exceptions","pipeline":"face"})
        self.assertContains(response,"Processing failed")
        self.assertNotContains(response,"PRIVATE-ERROR-IW10B")
        response=self.client.get(self.url,{"section":"evidence"})
        self.assertContains(response, 'class="ae-group-header"', count=3)
        self.assertContains(response, 'class="ae-card"', count=7)
        self.assertContains(response,"Technical evidence")
        self.assertContains(response,"Open evidence")
        response=self.client.get(self.url,{"section":"history","days":"7"})
        self.assertContains(response,"No historical processing data",count=1)
        self.assertContains(response,"No historical credit data",count=1)
        self.assertNotContains(response,'class="ah-svg"')

    @override_settings(IW10_WORKER_OBSERVATION_ENABLED=False)
    def test_command_center_uses_record_totals_and_safe_recent_gallery_projection(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        AIJob.objects.filter(pk=self.job.pk).update(status="running")
        FaceIndexJob.objects.filter(pk=self.face.pk).update(status="failed")
        SemanticIndexJob.objects.filter(pk=self.semantic.pk).update(status="pending")
        WorkerObservation.objects.all().delete()
        self.client.force_login(self.admin)
        with patch("apps.ai_engine.worker_observations.current_app.control.inspect") as inspect:
            with CaptureQueriesContext(connection) as captured:
                response=self.client.get(self.url)
            inspect.assert_not_called()
        self.assertEqual(response.status_code,200)
        self.assertLessEqual(len(captured),25)
        self.assertEqual(response.context["ai_overview_totals"],{"queued":1,"running":1,"failed":1})
        self.assertEqual(len(response.context["pipeline_counts"]),3)
        self.assertContains(response,"Processing pipelines")
        self.assertContains(response,"1 failed job record")
        self.assertContains(response,"Scheduled collection is disabled.")
        self.assertContains(response,"Recent gallery processing")
        self.assertContains(response,f"Gallery {self.gallery.pk}")
        self.assertNotContains(response,"Completed and cancelled job history")
        self.assertNotContains(response,"Workspace credit balances")
        for marker in (self.owner.email,"PRIVATE-GALLERY-IW10B","PRIVATE-KEY-IW10B","PRIVATE-ERROR-IW10B"):
            self.assertNotContains(response,marker)
        self.assertEqual(len(response.context["workspace_rows"]),1)
        self.assertEqual(len(response.context["recent_jobs"]),1)
        self.assertEqual(self.client.get(self.url,{"q":"PRIVATE-GALLERY-IW10B"}).context["recent_jobs"],[])

    @override_settings(IW10_WORKER_OBSERVATION_ENABLED=True)
    def test_command_center_labels_stale_and_missing_worker_samples(self):
        self.client.force_login(self.admin)
        WorkerObservation.objects.update_or_create(pk=1,defaults={"status":"observed",
            "observed_at":timezone.now()-timedelta(minutes=10),"responding_workers":2})
        response=self.client.get(self.url)
        self.assertContains(response,"2 responding workers")
        self.assertContains(response,"Stale")
        self.assertContains(response,"Sample only, not fleet inventory.")
        WorkerObservation.objects.filter(pk=1).update(status="unavailable",responding_workers=None)
        response=self.client.get(self.url)
        self.assertContains(response,"No usable worker response has been collected.")
        self.assertContains(response,"Stale")
        self.assertNotContains(response,"2 responding workers")

    def test_command_center_empty_activity_and_no_false_health_claim(self):
        AIJob.objects.all().delete()
        FaceIndexJob.objects.all().delete()
        SemanticIndexJob.objects.all().delete()
        self.client.force_login(self.admin)
        response=self.client.get(self.url)
        self.assertEqual(response.context["ai_overview_totals"],{"queued":0,"running":0,"failed":0})
        self.assertContains(response,"No recorded failed jobs")
        self.assertContains(response,"Counts alone do not certify processing health.")
        self.assertContains(response,"No matching gallery processing records",count=1)
        self.assertNotContains(response,'class="ac-activity-row"')

    @override_settings(IW10_WORKER_OBSERVATION_ENABLED=False)
    def test_worker_dashboard_uses_existing_counts_without_live_inspection(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        AIJob.objects.filter(pk=self.job.pk).update(status="running")
        SemanticIndexJob.objects.filter(pk=self.semantic.pk).update(status="pending")
        WorkerObservation.objects.all().delete()
        self.client.force_login(self.admin)
        with patch("apps.ai_engine.worker_observations.current_app.control.inspect") as inspect:
            with CaptureQueriesContext(connection) as captured:
                response=self.client.get(self.url,{"section":"workers"})
            inspect.assert_not_called()
        self.assertEqual(response.status_code,200)
        self.assertLessEqual(len(captured),25)
        self.assertEqual(response.context["worker_workload"],{"queued":1,"running":1})
        self.assertEqual(len(response.context["pipeline_counts"]),3)
        self.assertContains(response,"Worker &amp; Queue Monitoring")
        self.assertContains(response,"Monitoring disabled")
        self.assertContains(response,'<strong data-worker-metric="responders">—</strong>',html=True)
        self.assertContains(response,"No active jobs does not establish worker health.")
        self.assertNotContains(response,"Completed and cancelled job history")
        self.assertNotContains(response,"PRIVATE-GALLERY-IW10B")
        self.assertNotContains(response,"PRIVATE-ERROR-IW10B")
        self.assertFalse(WorkerObservation.objects.exists())

    @override_settings(IW10_WORKER_OBSERVATION_ENABLED=True)
    def test_worker_dashboard_distinguishes_sample_zero_unknown_and_stale(self):
        self.client.force_login(self.admin)
        WorkerObservation.objects.update_or_create(pk=1,defaults={
            "observed_at":timezone.now(),"status":"observed","responding_workers":2,
            "default_queue_workers":0,"visual_queue_workers":2,"dedicated_queues":True})
        response=self.client.get(self.url,{"section":"workers"})
        self.assertContains(response,'<strong data-worker-metric="responders">2</strong>',html=True)
        self.assertContains(response,'<dd data-worker-coverage="default">0</dd>',html=True)
        self.assertContains(response,'<dd data-worker-coverage="visual">2</dd>',html=True)
        self.assertContains(response,"Latest sample observed")
        self.assertContains(response,"Last sampled")
        WorkerObservation.objects.filter(pk=1).update(observed_at=timezone.now()-timedelta(minutes=10),
            dedicated_queues=False,visual_queue_workers=None)
        response=self.client.get(self.url,{"section":"workers"})
        self.assertContains(response,"Stale sample")
        self.assertContains(response,'<dd data-worker-coverage="visual">Not measured</dd>',html=True)
        self.assertContains(response,'<strong data-worker-metric="responders">2</strong>',html=True)
        with self.settings(IW10_WORKER_OBSERVATION_ENABLED=False):
            response=self.client.get(self.url,{"section":"workers"})
            self.assertContains(response,"Monitoring disabled")
            self.assertContains(response,"Stale observation")
        WorkerObservation.objects.filter(pk=1).update(status="unavailable",
            responding_workers=None,default_queue_workers=None)
        response=self.client.get(self.url,{"section":"workers"})
        self.assertContains(response,"No usable worker response has been collected.")
        self.assertContains(response,"Stale sample")
        self.assertContains(response,'<strong data-worker-metric="responders">—</strong>',html=True)
        self.assertNotContains(response,'data-worker-coverage="default"')


class BrowserFixtureSafetyTests(SimpleTestCase):
    """A settings override must not bypass the isolated database boundary."""

    def _check(self, vendor="postgresql", host="127.0.0.1",
               name="test_lumispixel_e2e", allowed=True):
        from .iw3_fixtures import assert_test_database

        connection = SimpleNamespace(vendor=vendor, settings_dict={"HOST": host, "NAME": name})
        with patch("apps.internal_ops.iw3_fixtures.connection", connection):
            if allowed:
                assert_test_database()
            else:
                with self.assertRaisesRegex(RuntimeError, "isolated local Django test database"):
                    assert_test_database()

    @override_settings(ALLOWED_HOSTS=["localhost"])
    def test_fixture_guard_accepts_live_server_and_nested_overrides(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_test"}):
            self._check()
            with self.settings(IW10_WORKER_OBSERVATION_ENABLED=False):
                self._check()
                self._check(vendor="sqlite", host="", name="file:memorydb_default?mode=memory&cache=shared")
                self._check(vendor="sqlite", host="", name=":memory:")

    @override_settings(ALLOWED_HOSTS=["localhost"])
    def test_fixture_guard_rejects_unsafe_targets(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings_test"}):
            self._check(host="remote.example.invalid", allowed=False)
            self._check(name="lumispixel_e2e", allowed=False)
            self._check(vendor="sqlite", host="", name="db.sqlite3", allowed=False)
            with self.settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False):
                self._check(allowed=False)
            with self.settings(SETTINGS_MODULE="config.settings"):
                self._check(allowed=False)
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings"}):
            self._check(allowed=False)
