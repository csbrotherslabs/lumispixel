"""Focused storage accounting and fake-provider inventory evidence."""
from datetime import timedelta
from unittest.mock import Mock, patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import PhotographerProfile
from apps.billing.models import Subscription
from apps.galleries.models import Gallery, GalleryPhoto, GalleryMultipartUpload, GalleryStorageDeletion
from apps.galleries.storage_quota import storage_quota
from .models import StorageInventoryObservation
from .resource_views import _photographer_rows
from .storage_inventory import collect_inventory, inventory_summary, scope_id, prefix
from .storage_intelligence import format_bytes, platform_capacity


class StorageAccountingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User=get_user_model()
        cls.admin=User.objects.create_superuser(email="iw10d-admin@example.invalid",password="test-password")
        cls.owner=User.objects.create_user(email="iw10d-private@example.invalid",password="test-password",primary_role=User.PrimaryRole.PHOTOGRAPHER)
        cls.studio=PhotographerProfile.objects.create(user=cls.owner,slug="iw10d-studio")
        cls.gallery=Gallery.objects.create(photographer=cls.studio,name="PRIVATE-GALLERY-IW10D",slug="iw10d-gallery",storage_used=1024,image_count=1)
        cls.name=f"galleries/{cls.studio.pk}/{cls.gallery.pk}/originals/"+("a"*32)+".jpg"
        cls.photo=GalleryPhoto.objects.create(photographer=cls.studio,gallery=cls.gallery,file=cls.name,
            original_name="PRIVATE-NAME-IW10D",file_size=1024,status="completed")
        cls.upload=GalleryMultipartUpload.objects.create(photographer=cls.studio,gallery=cls.gallery,
            object_key=f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/galleries/{cls.studio.pk}/{cls.gallery.pk}/originals/"+("b"*32)+".jpg",
            upload_id="PRIVATE-UPLOAD-IW10D",original_name="private.jpg",content_type="image/jpeg",file_size=512)
        cls.url=reverse("internal_ops:storage_operations")

    def test_shared_admission_population_and_bounded_projection(self):
        self.gallery.archived_at=timezone.now()
        self.gallery.save(update_fields=["archived_at"])
        actual=storage_quota(self.studio)
        self.assertEqual((actual.used,actual.reserved),(1024,512))
        with self.assertNumQueries(4):
            row=_photographer_rows(purpose="storage")[0]
        self.assertEqual(row["committed_bytes"],1536)
        self.assertEqual(row["storage_bytes"],1024)
        self.assertEqual(platform_capacity()["committed"],format_bytes(1536))
        self.upload.completed_at=timezone.now()
        self.upload.save(update_fields=["completed_at"])
        Gallery.objects.filter(pk=self.gallery.pk).update(storage_used=1536)
        self.assertEqual(platform_capacity()["committed"],format_bytes(1536))

    def test_reconciliation_read_only_and_no_provisioning(self):
        Subscription.objects.filter(photographer=self.studio).delete()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.url,{"section":"reconciliation","workspace":self.studio.pk}).status_code,403)
        self.client.force_login(self.admin)
        params={"section":"reconciliation","workspace":self.studio.pk}
        response=self.client.get(self.url,params)
        self.assertEqual(response.context["reconcile_rows"][0]["status"],"Matches")
        Gallery.objects.filter(pk=self.gallery.pk).update(storage_used=2048)
        response=self.client.get(self.url,params)
        self.assertContains(response,"Review mismatch")
        self.assertEqual(Gallery.objects.get(pk=self.gallery.pk).storage_used,2048)
        self.assertFalse(Subscription.objects.filter(photographer=self.studio).exists())
        self.assertNotContains(response,"PRIVATE-GALLERY-IW10D")

    def test_multipart_and_deletion_monitoring_minimizes_fields(self):
        GalleryMultipartUpload.objects.filter(pk=self.upload.pk).update(last_activity_at=timezone.now()-timedelta(seconds=settings.B2_MULTIPART_STALE_AFTER_SECONDS+10))
        GalleryStorageDeletion.objects.create(storage_backend="b2",object_key="PRIVATE-DELETION-IW10D",
            photographer_id=self.studio.pk,gallery_id=self.gallery.pk,attempts=settings.GALLERY_STORAGE_DELETION_MAX_ATTEMPTS,
            last_error="PRIVATE-ERROR-IW10D")
        self.client.force_login(self.admin)
        with patch("apps.internal_ops.storage_inventory.collect_inventory") as collect:
            for section,state,label in (("uploads","stale","Stale candidate"),("deletions","exhausted","Exhausted")):
                response=self.client.get(self.url,{"section":section,"state":state})
                self.assertContains(response,label)
                for secret in ("PRIVATE-UPLOAD-IW10D","PRIVATE-DELETION-IW10D","PRIVATE-ERROR-IW10D",self.owner.email,self.name):
                    self.assertNotContains(response,secret)
            self.assertEqual(self.client.get(self.url,{"section":"inventory"}).status_code,200)
            collect.assert_not_called()

    @override_settings(GALLERY_STORAGE_BACKEND="b2",B2_BUCKET_NAME="test-inventory",GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_version_listing_classification_and_candidates(self):
        base=prefix()+f"{self.studio.pk}/{self.gallery.pk}/"
        old=timezone.now()-timedelta(days=2)
        key=base+"originals/"+("a"*32)+".jpg"
        tracked=base+"originals/"+("b"*32)+".jpg"
        GalleryMultipartUpload.objects.filter(pk=self.upload.pk).update(object_key=tracked)
        candidate=base+"originals/"+("c"*32)+".jpg"
        thumb=base+"variants/thumbnail/"+("a"*32)+".webp"
        def item(key,size,latest=True):
            return {"Key":key,"Size":size,"IsLatest":latest,"LastModified":old}
        client=Mock()
        client.list_object_versions.return_value={"IsTruncated":False,"Versions":[item(key,1024),item(key,500,False),
            item(tracked,512),item(candidate,300),item(thumb,100)],"DeleteMarkers":[{"Key":key}]}
        self.assertEqual(collect_inventory(client,max_pages=1),"complete")
        data=inventory_summary()
        self.assertEqual((data["current_bytes"],data["retained_bytes"]),(1936,500))
        self.assertEqual(data["counts"]["original_matches"],1)
        self.assertEqual(data["counts"]["original_candidates"],1)
        self.assertEqual(data["counts"]["tracked_uploads_or_deletions"],1)
        self.assertEqual(data["counts"]["unmatched_derivatives"],0)
        payload=StorageInventoryObservation.objects.get(scope=scope_id()).payload
        self.assertNotIn(key,str(payload))
        self.assertEqual([call[0] for call in client.method_calls],["list_object_versions"])
        self.client.force_login(self.admin)
        response=self.client.get(self.url,{"section":"inventory"})
        self.assertContains(response,"Complete listing")
        self.assertNotContains(response,key)

    @override_settings(GALLERY_STORAGE_BACKEND="b2",B2_BUCKET_NAME="test-inventory",GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_partial_failed_and_stale_are_explicit(self):
        client=Mock()
        client.list_object_versions.return_value={"IsTruncated":True,"Versions":[],"NextKeyMarker":prefix()+"next","NextVersionIdMarker":"version"}
        self.assertEqual(collect_inventory(client,max_pages=1),"partial")
        self.assertEqual(inventory_summary()["status"],"Partial listing")
        past=timezone.now()-timedelta(days=2)
        StorageInventoryObservation.objects.filter(scope=scope_id()).update(started_at=past,finished_at=past)
        self.assertTrue(inventory_summary()["stale"])
        client.list_object_versions.side_effect=RuntimeError("PRIVATE-PROVIDER-ERROR")
        self.assertEqual(collect_inventory(client,max_pages=1),"unavailable")
        self.assertNotIn("observed_bytes",inventory_summary())
        self.assertNotIn("PRIVATE-PROVIDER-ERROR",str(StorageInventoryObservation.objects.get(scope=scope_id()).payload))

    @override_settings(GALLERY_STORAGE_BACKEND="b2",B2_BUCKET_NAME="test-inventory",GALLERY_STORAGE_ENVIRONMENT="dev")
    def test_paginated_listing_and_unknown_namespace(self):
        client=Mock()
        marker=prefix()+"next"
        client.list_object_versions.side_effect=[
            {"IsTruncated":True,"Versions":[{"Key":prefix()+"unrecognized","Size":12,"IsLatest":True}],"NextKeyMarker":marker,"NextVersionIdMarker":"v"},
            {"IsTruncated":False,"Versions":[]}]
        self.assertEqual(collect_inventory(client,max_pages=2),"complete")
        self.assertEqual(inventory_summary()["current_bytes"],12)
        self.assertEqual(client.list_object_versions.call_args.kwargs["KeyMarker"],marker)
        self.assertEqual(client.list_object_versions.call_args.kwargs["VersionIdMarker"],"v")
