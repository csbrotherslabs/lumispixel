"""Focused Batch B contracts, including real auth and media boundaries."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.test import TestCase, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.clients.models import Client
from apps.galleries.models import AccessToken, Gallery, GalleryInvitation, GalleryPermission, GalleryPhoto
from apps.galleries.views import _client_gallery_access, client_gallery_download_original
from .governance import decide_approval
from .iw13_models import SecurityIncident, SecurityObservation
from .iw13_security import advance_incident, incident_observations, observe, promote_observation, visible_observations
from .iw13_services import open_case, request_remediation
from .models import Department, EmployeeProfile, InternalRole, InternalAuditEvent

User = get_user_model()


@override_settings(IW13_SECURITY_OBSERVATIONS_ENABLED=True)
class SecurityOperationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(email="iw13b-admin@example.test")
        for name, code in (("owner", "trust-safety"), ("peer", "trust-safety"), ("exec", "executive")):
            dept = Department.objects.get(code=code)
            role = InternalRole.objects.create(name=name, code="iw13b-"+name, department=dept)
            user = User.objects.create_user(email=name+"@iw13b.example.test", email_verified=True,
                account_status=User.AccountStatus.ACTIVE)
            EmployeeProfile.objects.create(user=user, employee_id="iw13b-"+name, role=role,
                department=dept, status=EmployeeProfile.Status.ACTIVE)
            setattr(cls, name, user)

    def setUp(self):
        cache.clear()

    def signal(self, kind="login_throttled"):
        observe(kind)
        return SecurityObservation.objects.get(kind=kind)

    def advance(self, case, operation, actor=None, **kwargs):
        return advance_incident(actor or self.owner, case.pk, expected_revision=case.revision,
                                operation=operation, **kwargs)

    def test_observation_coalescing_fields_and_disabled_capture(self):
        for _ in range(30):
            observe("login_rejected")
        observe("arbitrary-private-string")
        self.assertEqual(SecurityObservation.objects.count(), 1)
        record = SecurityObservation.objects.get()
        self.assertEqual(record.minute.second, 0)
        self.assertEqual({f.name for f in record._meta.fields}, {"id", "kind", "minute", "observed_at", "incident"})
        self.assertFalse(SecurityIncident.objects.exists())
        with override_settings(IW13_SECURITY_OBSERVATIONS_ENABLED=False):
            observe("media_denied")
        self.assertEqual(SecurityObservation.objects.count(), 1)
        with patch("apps.internal_ops.iw13_security.cache.add", side_effect=RuntimeError("test")):
            observe("media_denied")
        self.assertEqual(SecurityObservation.objects.count(), 1)

    def test_actual_login_rejection_and_throttle_preserve_response(self):
        url = reverse("accounts:login")
        for _ in range(10):
            self.assertEqual(self.client.post(url, {"email": "unknown@example.test", "password": "not-valid"}).status_code, 200)
        self.assertEqual(self.client.post(url, {"email": "unknown@example.test", "password": "not-valid"}).status_code, 429)
        self.assertEqual(set(SecurityObservation.objects.values_list("kind", flat=True)), {"login_rejected", "login_throttled"})

    def test_recovery_throttle_is_non_enumerating_and_observed(self):
        with patch("apps.accounts.recovery._consume_reset_attempt", return_value=False):
            response = self.client.post(reverse("accounts:password-reset"), {"email": "missing@example.test"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(SecurityObservation.objects.get().kind, "recovery_throttled")

    def test_promotion_deduplicates_and_scopes_observation(self):
        obs = self.signal()
        self.assertFalse(visible_observations(self.exec).exists())
        case = promote_observation(self.owner, obs.pk)
        self.assertEqual(case.kind, "account")
        self.assertEqual(case.severity, "unassessed")
        self.assertEqual(promote_observation(self.owner, obs.pk).pk, case.pk)
        self.assertFalse(visible_observations(self.peer).exists())
        self.assertFalse(incident_observations(self.peer, case.pk).exists())
        self.assertEqual(incident_observations(self.owner, case.pk).count(), 1)
        with self.assertRaises(PermissionDenied):
            promote_observation(self.peer, obs.pk)
        self.assertEqual(SecurityIncident.objects.count(), 1)

    def test_investigation_transition_and_independent_close(self):
        obs = self.signal("media_denied")
        case = promote_observation(self.owner, obs.pk)
        with self.assertRaises(PermissionDenied):
            self.advance(case, "acknowledge", actor=self.peer, severity="critical")
        with self.assertRaises(ValueError):
            self.advance(case, "resolve", disposition="not_substantiated")
        case = self.advance(case, "acknowledge", severity="medium")
        with self.assertRaises(ValueError):
            advance_incident(self.owner, case.pk, operation="escalate", severity="high", expected_revision=0)
        case = self.advance(case, "escalate", severity="high")
        with self.assertRaises(PermissionDenied):
            self.advance(case, "resolve", disposition="referred")
        case = self.advance(case, "resolve", disposition="not_substantiated")
        with self.assertRaises(PermissionDenied):
            self.advance(case, "close")
        case = self.advance(case, "close", actor=self.admin)
        self.assertEqual(case.status, "closed")
        self.assertIsNotNone(case.closed_at)
        self.assertEqual(InternalAuditEvent.objects.filter(action="iw13.security.transition").count(), 4)

    def test_approved_review_is_not_execution(self):
        case = open_case(self.owner, "security", "account")
        case = self.advance(case, "acknowledge", severity="high")
        with self.assertRaises(PermissionDenied):
            self.advance(case, "record_review")
        proposal = request_remediation(self.owner, "security", case.pk, kind="account_review", expected_revision=case.revision)
        decide_approval(approval=proposal.approval, reviewer_user=self.exec, reviewer_employee=self.exec.employee_profile,
                        decision="approved", note="Scope reviewed.")
        case = self.advance(case, "record_review")
        self.assertEqual(case.reviewed_remediation_id, proposal.pk)
        case = self.advance(case, "resolve", disposition="referred")
        proposal.approval.refresh_from_db()
        self.assertEqual(proposal.approval.status, "approved")
        self.assertEqual(case.disposition, "referred")

    def test_revocation_and_audit_failure_fail_closed(self):
        case = promote_observation(self.owner, self.signal().pk)
        with patch("apps.internal_ops.governance.record_audit", side_effect=RuntimeError("audit")):
            with self.assertRaises(RuntimeError):
                self.advance(case, "acknowledge", severity="low")
        case.refresh_from_db()
        self.assertEqual(case.status, "open")
        EmployeeProfile.objects.filter(user=self.owner).update(status=EmployeeProfile.Status.SUSPENDED)
        with self.assertRaises(PermissionDenied):
            self.advance(case, "acknowledge", severity="low")


@override_settings(IW13_SECURITY_OBSERVATIONS_ENABLED=True)
class MediaBoundaryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.u1 = User.objects.create_user(email="iw13b-photo1@example.test", email_verified=True)
        self.u2 = User.objects.create_user(email="iw13b-photo2@example.test", email_verified=True)
        self.p1 = PhotographerProfile.objects.create(user=self.u1, slug="iw13b-one")
        self.p2 = PhotographerProfile.objects.create(user=self.u2, slug="iw13b-two")
        self.gallery = Gallery.objects.create(photographer=self.p1, name="Gallery", slug="iw13b-gallery",
            status="published", visibility="public")
        self.inv = GalleryInvitation.objects.create(gallery=self.gallery, email="guest@example.test", client_name="Guest")
        self.token, self.raw = AccessToken.issue(self.inv)
        self.request = RequestFactory().get("/")
        from django.contrib.auth.models import AnonymousUser
        self.request.user = AnonymousUser()

    def test_token_valid_then_revoked_then_cross_tenant(self):
        self.assertEqual(_client_gallery_access(self.raw, self.request)[2].pk, self.gallery.pk)
        self.token.revoked_at = timezone.now()
        self.token.save(update_fields=["revoked_at"])
        with self.assertRaises(Http404):
            _client_gallery_access(self.raw, self.request)
        self.token.revoked_at = None
        self.token.save(update_fields=["revoked_at"])
        foreign = Client.objects.create(photographer=self.p2, first_name="Foreign", last_name="Client")
        Gallery.objects.filter(pk=self.gallery.pk).update(client=foreign)
        with self.assertRaises(Http404):
            _client_gallery_access(self.raw, self.request)
        self.assertEqual(SecurityObservation.objects.filter(kind="media_denied").count(), 1)

    def test_mismatched_photo_blocked_before_storage_access(self):
        GalleryPermission.objects.create(gallery=self.gallery, download_images=True, download_originals=True)
        photo = GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.p2, status="completed",
                                            original_name="private.jpg")
        with patch.object(GalleryPhoto, "open_owned_file") as storage:
            with self.assertRaises(Http404):
                client_gallery_download_original(self.request, self.raw, photo.pk)
            storage.assert_not_called()


    def test_zip_rechecks_quota_and_revocation_after_build(self):
        from apps.galleries.download_views import client_gallery_download_all
        from apps.galleries.models import GalleryAnalyticsEvent, GallerySettings
        from django.contrib.sessions.middleware import SessionMiddleware
        SessionMiddleware(lambda request: None).process_request(self.request)
        GalleryPermission.objects.create(gallery=self.gallery, download_images=True)
        GallerySettings.objects.create(gallery=self.gallery, download_limit=1)
        photo = GalleryPhoto.objects.create(gallery=self.gallery, photographer=self.p1, status="completed",
                                            original_name="allowed.jpg")
        def consume_quota(photo, bundle, archive_name, *, mark):
            GalleryAnalyticsEvent.objects.create(photographer=self.p1, gallery=self.gallery,
                event_type=GalleryAnalyticsEvent.EventType.DOWNLOAD, visitor_identifier=self.token.token_hash,
                related_photo=photo)
        with patch("apps.galleries.download_views._copy_photo_to_zip", side_effect=consume_quota):
            response = client_gallery_download_all(self.request, self.raw)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(GalleryAnalyticsEvent.objects.filter(event_type="download").count(), 1)
        GalleryAnalyticsEvent.objects.all().delete()
        def revoke(photo, bundle, archive_name, *, mark):
            AccessToken.objects.filter(pk=self.token.pk).update(revoked_at=timezone.now())
        with patch("apps.galleries.download_views._copy_photo_to_zip", side_effect=revoke):
            with self.assertRaises(Http404):
                client_gallery_download_all(self.request, self.raw)
        self.assertFalse(GalleryAnalyticsEvent.objects.exists())
