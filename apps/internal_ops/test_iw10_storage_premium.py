"""Focused storage redesign contracts; existing accounting services remain authoritative."""
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import PhotographerProfile
from apps.galleries.models import Gallery, GalleryPhoto, GalleryMultipartUpload, GalleryStorageDeletion
from apps.internal_ops.models import Department, InternalRole, EmployeeProfile
from apps.internal_ops.storage_intelligence import capacity_presentation, storage_health


class StoragePresentationTests(SimpleTestCase):
    def test_capacity_bar_does_not_hide_overage_or_invent_allowance(self):
        for percent,status,bar,tone in ((135,"Over quota",100,"danger"),(92,"Near limit",92,"warning"),(0,"Within quota",0,"normal"),(None,"Unknown",None,"neutral")):
            result=capacity_presentation({"capacity_percent":percent,"capacity_status":status})
            self.assertEqual(result["bar_percent"],bar)
            self.assertEqual(result["capacity_percent"],percent)
            self.assertEqual(result["tone"],tone)


class StoragePremiumTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_superuser(email="iw10-premium-admin@example.invalid",password="test-password")
        cls.owner=User.objects.create_user(email="iw10-premium-owner@example.invalid",password="test-password",primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.studio=PhotographerProfile.objects.create(user=cls.owner,slug="iw10-premium-studio")
        cls.gallery=Gallery.objects.create(photographer=cls.studio,name="PRIVATE-PREMIUM-GALLERY",slug="iw10-premium-gallery",storage_used=2048,image_count=1)
        cls.photo=GalleryPhoto.objects.create(photographer=cls.studio,gallery=cls.gallery,
            file=f"galleries/{cls.studio.pk}/{cls.gallery.pk}/originals/"+("a"*32)+".jpg",
            original_name="PRIVATE-PREMIUM-PHOTO",file_size=1024,status="completed")
        upload=GalleryMultipartUpload.objects.create(photographer=cls.studio,gallery=cls.gallery,
            object_key=f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/galleries/{cls.studio.pk}/{cls.gallery.pk}/originals/"+("b"*32)+".jpg",
            upload_id="PRIVATE-PREMIUM-UPLOAD",original_name="private.jpg",content_type="image/jpeg",file_size=512)
        GalleryMultipartUpload.objects.filter(pk=upload.pk).update(last_activity_at=timezone.now()-timedelta(seconds=settings.B2_MULTIPART_STALE_AFTER_SECONDS+10))
        GalleryStorageDeletion.objects.create(storage_backend="b2",object_key="PRIVATE-PREMIUM-DELETE",
            photographer_id=cls.studio.pk,gallery_id=cls.gallery.pk,attempts=settings.GALLERY_STORAGE_DELETION_MAX_ATTEMPTS,
            last_error="PRIVATE-PREMIUM-ERROR")
        cls.url=reverse("internal_ops:storage_operations")

    def test_overview_uses_retained_exception_counts_and_bounded_queries(self):
        self.client.force_login(self.admin)
        with CaptureQueriesContext(connection) as captured:
            response=self.client.get(self.url)
        self.assertEqual(response.status_code,200)
        self.assertLessEqual(len(captured),25)
        self.assertEqual(response.context["storage_health"]["stale"],1)
        self.assertEqual(response.context["storage_health"]["exhausted"],1)
        self.assertEqual(response.context["capacity"]["active_uploads"],1)
        self.assertEqual(response.context["capacity"]["billed_percent"]+response.context["capacity"]["reserved_percent"],100)
        self.assertContains(response,"state=stale")
        self.assertContains(response,"state=exhausted")
        self.assertNotContains(response,"PRIVATE-PREMIUM-GALLERY")
        self.assertNotContains(response,self.owner.email)
        with self.assertNumQueries(2):
            self.assertEqual(storage_health()["exhausted"],1)

    def test_workspace_inspection_is_exact_bounded_and_read_only(self):
        Gallery.objects.bulk_create([Gallery(photographer=self.studio,name="Private other gallery",slug=f"iw10-premium-{i}",storage_used=i) for i in range(8)])
        self.client.force_login(self.admin)
        with patch("apps.internal_ops.resource_views.reconciliation") as reconcile:
            self.assertEqual(self.client.get(self.url,{"section":"workspaces"}).status_code,200)
            reconcile.assert_not_called()
        response=self.client.get(self.url,{"section":"workspaces","inspect":self.studio.pk})
        inspect=response.context["storage_inspect"]
        self.assertEqual(inspect["row"]["workspace_id"],self.studio.pk)
        self.assertEqual(len(inspect["reconcile_rows"]),5)
        self.assertEqual(inspect["reconcile_rows"][0]["id"],self.gallery.pk)
        self.assertEqual(inspect["reconcile_rows"][0]["status"],"Review mismatch")
        self.assertContains(response,"Full reconciliation")
        for secret in ("PRIVATE-PREMIUM-GALLERY","PRIVATE-PREMIUM-PHOTO","PRIVATE-PREMIUM-UPLOAD",self.owner.email):
            self.assertNotContains(response,secret)
        self.gallery.refresh_from_db()
        self.assertEqual(self.gallery.storage_used,2048)
        for raw in ("bad","-1","999999999999999999"):
            self.assertEqual(self.client.get(self.url,{"section":"workspaces","inspect":raw}).status_code,404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url,{"section":"workspaces","inspect":self.studio.pk}).status_code,403)

    def test_storage_only_employee_cannot_open_customer_profile(self):
        User=get_user_model()
        dept=Department.objects.get(code="engineering")
        role=InternalRole.objects.create(code="iw10-premium-engineering",name="Engineering",department=dept)
        staff=User.objects.create_user(email="iw10-premium-engineering@example.invalid",password="test-password",
            account_status=User.AccountStatus.ACTIVE,email_verified=True)
        EmployeeProfile.objects.create(user=staff,department=dept,role=role,employee_id="IW10-PREMIUM-ENG",status=EmployeeProfile.Status.ACTIVE)
        self.client.force_login(staff)
        response=self.client.get(self.url,{"section":"workspaces","inspect":self.studio.pk})
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,reverse("internal_ops:photographer_detail",args=[self.studio.pk]))
        self.assertContains(response,"Full reconciliation")

    def test_unavailable_inventory_and_history_have_honest_empty_states(self):
        self.client.force_login(self.admin)
        with patch("apps.internal_ops.storage_inventory.collect_inventory") as collect:
            self.assertContains(self.client.get(self.url,{"section":"inventory"}),"Physical inventory unavailable")
            response=self.client.get(self.url,{"section":"history","days":"7"})
            self.assertContains(response,"No measured days in this window",count=1)
            self.assertNotContains(response,'class="iw10-history-chart"')
            self.assertEqual(len(response.context["history_series"]),4)
            collect.assert_not_called()

    def test_lifecycle_default_attention_and_explicit_history(self):
        now=timezone.now()
        GalleryMultipartUpload.objects.create(photographer=self.studio,gallery=self.gallery,
            object_key=f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/galleries/{self.studio.pk}/{self.gallery.pk}/originals/"+("c"*32)+".jpg",
            upload_id="PRIVATE-PREMIUM-COMPLETED",original_name="private.jpg",content_type="image/jpeg",
            file_size=128,completed_at=now)
        GalleryStorageDeletion.objects.create(storage_backend="b2",object_key="PRIVATE-PREMIUM-CLEANED",
            photographer_id=self.studio.pk,gallery_id=self.gallery.pk,attempts=1,completed_at=now)
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"section":"uploads"})
        self.assertEqual(response.context["upload_tab"],"multipart")
        self.assertEqual(response.context["storage_state"],"attention")
        self.assertEqual(response.context["upload_counts"]["completed"],1)
        self.assertEqual([row["status"] for row in response.context["upload_rows"]],["Stale candidate"])
        self.assertNotIn("photo_upload_rows",response.context)
        self.assertNotContains(response,"Photo upload records")
        completed=self.client.get(self.url,{"section":"uploads","state":"completed"})
        self.assertEqual([row["status"] for row in completed.context["upload_rows"]],["Completed"])
        self.assertEqual(len(self.client.get(self.url,{"section":"uploads","state":""}).context["upload_rows"]),2)
        response=self.client.get(self.url,{"section":"deletions"})
        self.assertEqual(response.context["storage_state"],"attention")
        self.assertEqual([row["status"] for row in response.context["deletion_rows"]],["Exhausted"])
        self.assertEqual(response.context["deletion_counts"]["completed"],1)
        self.assertEqual([row["status"] for row in self.client.get(self.url,{"section":"deletions","state":"completed"}).context["deletion_rows"]],["Completed"])
        self.assertNotContains(completed,"PRIVATE-PREMIUM-COMPLETED")
        self.assertEqual(GalleryMultipartUpload.objects.count(),2)
        self.assertEqual(GalleryStorageDeletion.objects.count(),2)

    def test_photo_tab_and_legacy_filter_bookmarks(self):
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"section":"uploads","tab":"photos"})
        self.assertEqual(response.context["upload_tab"],"photos")
        self.assertEqual(response.context["photo_upload_rows"],[])
        self.assertNotIn("upload_rows",response.context)
        self.assertContains(response,"No matching photo records.")
        self.assertNotContains(response,"Multipart upload monitoring")
        for filters in ({"tab":"photos","photo_state":"completed"},{"photo_state":"completed"},{"tab":"photos","photo_state":"all"}):
            response=self.client.get(self.url,{"section":"uploads",**filters})
            self.assertEqual(response.status_code,200)
            self.assertEqual(len(response.context["photo_upload_rows"]),1)
            self.assertNotContains(response,"PRIVATE-PREMIUM-PHOTO")
        for filters in ({"tab":"bad"},{"state":"bad"},{"tab":"photos","photo_state":"bad"}):
            self.assertEqual(self.client.get(self.url,{"section":"uploads",**filters}).status_code,404)

    def test_business_overview_uses_one_capacity_summary_and_actionable_exceptions(self):
        self.client.force_login(self.admin)
        response=self.client.get(self.url)
        self.assertContains(response,"<span>Committed storage</span>",count=1,html=True)
        self.assertContains(response,"opx-hero lp-internal-header lp-internal-header--hero")
        self.assertNotContains(response,"Completed multipart sessions")
        self.assertNotContains(response,"Conflicting upload states")
        self.assertContains(response,"Stale upload candidates")
        self.assertContains(response,"Exhausted deletions")
        self.assertContains(response,"Physical inventory")
        self.assertEqual(response.context["storage_review_count"],2)
        self.assertContains(response,"Accounting breakdown")
        self.assertNotContains(response,'class="st-capacity-composition"')
        for section in ("uploads","deletions"):
            response=self.client.get(self.url,{"section":section})
            self.assertContains(response,"Completed records")
            self.assertNotContains(response,'class="st-state-strip"')
            self.assertContains(response,'class="st-control-actions"')
