"""Explicit PostgreSQL-only concurrency acceptance for Batch B."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.middleware import SessionMiddleware
from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase, RequestFactory
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.galleries.models import (AccessToken, Gallery, GalleryAnalyticsEvent, GalleryInvitation,
                                    GalleryPermission, GalleryPhoto, GallerySettings)
from apps.galleries.download_views import client_gallery_download_all
from .iw13_models import SecurityIncident, SecurityObservation
from .iw13_security import promote_observation
from .models import Department, EmployeeProfile, InternalRole

User = get_user_model()


class SecurityConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql", "Use PostgreSQL for this acceptance gate.")
        # TransactionTestCase flushes migration seed data between tests.
        from apps.billing.models import Plan
        Plan.objects.get_or_create(code="free", defaults={"name": "Free"})

    def compete(self, operation):
        def invoke():
            close_old_connections()
            try:
                return operation()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(invoke) for _ in range(2)]
            return [f.result(timeout=30) for f in futures]

    def test_concurrent_observation_promotion_creates_one_incident(self):
        Department.objects.get_or_create(code="executive", defaults={"name": "Executive"})
        dept, _ = Department.objects.get_or_create(code="trust-safety", defaults={"name": "Trust & Safety"})
        role = InternalRole.objects.create(name="Investigator", code="iw13b-concurrent", department=dept)
        user = User.objects.create_user(email="iw13b-concurrent@example.test", email_verified=True,
                                        account_status=User.AccountStatus.ACTIVE)
        EmployeeProfile.objects.create(user=user, department=dept, role=role, status=EmployeeProfile.Status.ACTIVE,
                                       employee_id="IW13B-CONCURRENT")
        observation = SecurityObservation.objects.create(kind="login_throttled",
            minute=timezone.now().replace(second=0, microsecond=0))
        barrier = Barrier(2, timeout=15)
        def promote():
            actor = User.objects.get(pk=user.pk)
            barrier.wait()
            return promote_observation(actor, observation.pk).pk
        ids = self.compete(promote)
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(SecurityIncident.objects.count(), 1)

    def test_concurrent_zip_downloads_cannot_exceed_quota(self):
        user = User.objects.create_user(email="iw13b-gallery-race@example.test")
        studio = PhotographerProfile.objects.create(user=user, slug="iw13b-race")
        gallery = Gallery.objects.create(photographer=studio, name="Race", slug="iw13b-race",
                                         status="published", visibility="public")
        invitation = GalleryInvitation.objects.create(gallery=gallery, client_name="Guest", email="guest@example.test")
        _, raw = AccessToken.issue(invitation)
        GalleryPermission.objects.create(gallery=gallery, download_images=True)
        GallerySettings.objects.create(gallery=gallery, download_limit=1)
        GalleryPhoto.objects.create(gallery=gallery, photographer=studio, original_name="test.jpg", status="completed")
        barrier = Barrier(2, timeout=15)
        def download():
            request = RequestFactory().get("/")
            request.user = AnonymousUser()
            SessionMiddleware(lambda r: None).process_request(request)
            response = client_gallery_download_all(request, raw)
            try:
                return response.status_code
            finally:
                response.close()
        with patch("apps.galleries.download_views._copy_photo_to_zip", side_effect=lambda photo, bundle, archive_name, *, mark: barrier.wait()):
            self.assertEqual(sorted(self.compete(download)), [200, 403])
        self.assertEqual(GalleryAnalyticsEvent.objects.filter(event_type="download").count(), 1)
