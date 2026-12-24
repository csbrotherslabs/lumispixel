"""Cross-product continuity: distinct internal, client and artifact authority."""
from datetime import timedelta, timezone as utc
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.galleries.models import (AccessToken, Gallery, GalleryAnalyticsEvent,
    GalleryInvitation, GalleryPermission, GalleryPhoto, GalleryPhotoComment, GallerySettings)
from apps.notifications.models import EmailDelivery, EmailIntent, NotificationEventReceipt
from .intelligence_contracts import Period
from .iw3_fixtures import assert_test_database
from .models import Department, EmployeeProfile, InternalAuditEvent, InternalRole
from .reporting.execution import due_ids, execute
from .reporting.models import ReportArtifact, ReportRequest
from .reporting.services import request_report

User = get_user_model()


@override_settings(GALLERY_STORAGE_BACKEND="local", USER_UPLOAD_STORAGE_BACKEND="local",
                   MEDIA_DELIVERY_BASE_URL="https://media-test.lumispixel.test",
                   MEDIA_SIGNING_SECRET="iw18-synthetic-signing-key", MEDIA_SIGNED_URL_TTL=900)
class CrossProductContinuityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        assert_test_database()
        cls.admin = User.objects.create_superuser(email="iw18f-admin@example.invalid")
        cls.photographer = User.objects.create_user(email="iw18f-owner@example.invalid",
            email_verified=True, account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.studio = PhotographerProfile.objects.create(user=cls.photographer, slug="iw18f-studio")
        # A customer can also hold a separately governed employee role.
        cls.recipient = User.objects.create_user(email="iw18f-recipient@example.invalid",
            email_verified=True, account_status=User.AccountStatus.ACTIVE,
            primary_role=User.PrimaryRole.CLIENT)
        department = Department.objects.get(code="executive")
        cls.role = InternalRole.objects.create(name="IW18F executive",code="iw18f-exec",
                                                department=department)
        EmployeeProfile.objects.create(user=cls.recipient, department=department,
            role=cls.role, employee_id="IW18F-EXEC", status=EmployeeProfile.Status.ACTIVE)
        cls.gallery = Gallery.objects.create(photographer=cls.studio, name="IW18F Private Delivery",
            slug="iw18f-private", status=Gallery.Status.PUBLISHED,
            visibility=Gallery.Visibility.PRIVATE, published_at=timezone.now())
        cls.permissions = GalleryPermission.objects.create(gallery=cls.gallery,
            view_gallery=True, favorite_photos=True, comment=True, download_images=True)
        GallerySettings.objects.create(gallery=cls.gallery,gallery_url=cls.gallery.slug)
        cls.invite = GalleryInvitation.objects.create(gallery=cls.gallery,
            client_name="Synthetic recipient", email=cls.recipient.email)

    def setUp(self):
        assert_test_database()
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.enterContext(override_settings(MEDIA_ROOT=root/"media",PRIVATE_MEDIA_ROOT=root/"private"))
        from apps.galleries.photo_test_storage import isolate_photo_storage
        isolate_photo_storage(self)
        _, self.token = AccessToken.issue(self.invite)
        self.photo = GalleryPhoto.objects.create(gallery=self.gallery,photographer=self.studio,
            file=SimpleUploadedFile("synthetic.jpg",b"synthetic-image",content_type="image/jpeg"),
            original_name="synthetic.jpg",file_size=15,status=GalleryPhoto.Status.COMPLETED,is_visible=True)
        self.recipient_session = Client()
        self.recipient_session.force_login(self.recipient)
        self.admin_session = Client()
        self.admin_session.force_login(self.admin)
        self.photographer_session = Client()
        self.photographer_session.force_login(self.photographer)
        self.gallery_url = reverse("galleries:client_gallery_access",args=[self.token])
        self.favorite_url = reverse("galleries:client_gallery_favorite",args=[self.token,self.photo.pk])
        self.comment_url = reverse("galleries:client_gallery_comment",args=[self.token,self.photo.pk])
        end = timezone.now().astimezone(utc.utc).replace(hour=0,minute=0,second=0,microsecond=0)
        self.period = Period(end-timedelta(days=1),end)

    def test_revoked_employee_privileges_leave_independent_client_access_intact(self):
        session = self.recipient_session
        dashboard = reverse("internal_ops:dashboard")
        reporting = reverse("internal_ops:reporting")
        self.assertEqual(session.get(dashboard).status_code,200)
        self.assertEqual(session.get(reporting).status_code,200)
        self.assertContains(session.get(self.gallery_url),"IW18F Private Delivery")
        self.assertEqual(session.post(self.favorite_url).status_code,200)
        self.assertTrue(GalleryAnalyticsEvent.objects.filter(gallery=self.gallery,
            related_photo=self.photo,event_type=GalleryAnalyticsEvent.EventType.FAVORITE).exists())
        # Keep the same session and revoke only the employee role, not account
        # eligibility or the customer's independent gallery invitation.
        pending=request_report(self.recipient,"GR01",self.period,token=uuid4(),format="csv")
        self.assertIn(pending.pk,due_ids())
        InternalRole.objects.filter(pk=self.role.pk).update(is_active=False)
        for route in (dashboard, reporting, reverse("internal_ops:growth"),
                      reverse("internal_ops:billing_operations")):
            self.assertEqual(session.get(route).status_code,403)
        self.assertEqual(self.admin_session.get(dashboard).status_code,200)
        self.assertFalse(execute(pending.pk))
        self.assertEqual(pending.runs.get().error_code,"access_denied")
        self.assertFalse(ReportArtifact.objects.filter(request=pending).exists())
        self.assertNotIn(pending.pk,due_ids())
        self.assertContains(session.get(self.gallery_url),"IW18F Private Delivery")
        self.assertIn(session.post(self.comment_url,{"comment":"Allowed after role revocation"}).status_code,(200,302))
        self.assertTrue(GalleryPhotoComment.objects.filter(gallery=self.gallery,photo=self.photo,
            invitation=self.invite,body="Allowed after role revocation").exists())
        # A gallery permission change must still be honored by that same
        # existing session, regardless of historic employee privileges.
        GalleryPermission.objects.filter(pk=self.permissions.pk).update(comment=False)
        self.assertEqual(session.post(self.comment_url,{"comment":"Denied after permission revocation"}).status_code,403)
        self.assertFalse(GalleryPhotoComment.objects.filter(gallery=self.gallery,
            body="Denied after permission revocation").exists())

    def test_internal_report_and_private_gallery_authority_never_cross(self):
        deliveries=EmailDelivery.objects.count()
        intents=EmailIntent.objects.count()
        token=uuid4()
        report=request_report(self.admin,"GR01",self.period,token=token,format="csv",notify_owner=True)
        duplicate=request_report(self.admin,"GR01",self.period,token=token,format="csv",notify_owner=True)
        self.assertEqual(report.pk,duplicate.pk)
        self.assertEqual(ReportRequest.objects.filter(owner=self.admin,token=token).count(),1)
        self.assertTrue(execute(report.pk))
        self.assertFalse(execute(report.pk))
        self.assertEqual(report.runs.count(),1)
        artifact=ReportArtifact.objects.get(request=report)
        self.assertGreater(artifact.byte_count,0)
        self.assertEqual(NotificationEventReceipt.objects.filter(recipient=self.admin,
            notification__title="Internal report available").count(),1)
        self.assertEqual(EmailDelivery.objects.count(),deliveries)
        self.assertEqual(EmailIntent.objects.count(),intents)
        url=reverse("internal_ops:report_download",args=[report.pk])
        success=self.admin_session.get(url)
        self.assertEqual(success.status_code,200)
        self.assertIn("no-store",success["Cache-Control"])
        self.assertEqual(success["X-Content-Type-Options"],"nosniff")
        self.assertEqual(bytes(artifact.payload),success.content)
        downloads=InternalAuditEvent.objects.filter(action="iw15.report.download",target_id=str(report.pk))
        self.assertEqual(downloads.count(),1)
        for session in (self.recipient_session,self.photographer_session,Client()):
            self.assertEqual(session.get(url).status_code,404)
        self.assertEqual(downloads.count(),1)
        # Knowing a private gallery token is not authority to view it, even
        # for an internal superuser who owns an authorized report.
        before=GalleryAnalyticsEvent.objects.filter(gallery=self.gallery).count()
        self.assertEqual(self.admin_session.get(self.gallery_url).status_code,403)
        self.assertEqual(self.admin_session.post(self.favorite_url).status_code,403)
        self.assertEqual(GalleryAnalyticsEvent.objects.filter(gallery=self.gallery).count(),before)
        self.assertContains(self.recipient_session.get(self.gallery_url),"IW18F Private Delivery")
