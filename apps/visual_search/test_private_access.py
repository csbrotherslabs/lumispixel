"""Privacy contract for invitation-only access requests."""
import json
from unittest.mock import patch
from django.core.cache import cache
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.billing.models import Plan
from apps.galleries.models import Gallery
from apps.visual_search.access_requests import PrivateGalleryAccessRequest


class PrivateAccessRequestTests(TestCase):
    def setUp(self):
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        self.owner = get_user_model().objects.create_user(email=f"owner-{uuid4().hex}@example.test", password="test-only")
        self.owner.mark_email_verified()
        self.visitor = get_user_model().objects.create_user(email=f"visitor-{uuid4().hex}@example.test", password="test-only")
        photographer = PhotographerProfile.objects.create(user=self.owner, slug=f"studio-{uuid4().hex}", onboarding_completed=True)
        self.gallery = Gallery.objects.create(
            photographer=photographer, name="Private test", slug=f"private-{uuid4().hex}",
            status=Gallery.Status.PUBLISHED, visibility=Gallery.Visibility.PRIVATE,
            published_at=timezone.now(),
        )
        self.visitor.mark_email_verified()
        cache.clear()
        self.invite_url = reverse("visual_search:private-access-invite", args=[self.gallery.pk])
        self.submit_url = reverse("visual_search:private-access-request")

    def tearDown(self):
        cache.clear()

    def _post(self, url, data):
        return self.client.post(url, data=json.dumps(data), content_type="application/json")

    def test_feature_disabled_by_default(self):
        self.client.force_login(self.owner)
        self.assertEqual(self._post(self.invite_url, {}).status_code, 503)

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_only_owner_can_issue_and_request_never_grants_access(self):
        self.client.force_login(self.visitor)
        self.assertEqual(self._post(self.invite_url, {}).status_code, 404)
        self.client.force_login(self.owner)
        issued = self._post(self.invite_url, {})
        self.assertEqual(issued.status_code, 201)
        token = issued.json()["token"]
        self.assertNotIn(token, str(self.gallery.pk))
        self.client.force_login(self.visitor)
        response = self._post(self.submit_url, {"invitation_token": token})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(PrivateGalleryAccessRequest.objects.count(), 1)
        self.assertNotIn("gallery", response.json())
        # Repeat requests do not create duplicate pending records.
        self._post(self.submit_url, {"invitation_token": token})
        self.assertEqual(PrivateGalleryAccessRequest.objects.count(), 1)
        item = PrivateGalleryAccessRequest.objects.get()
        self.assertEqual(item.status, "pending")
        self.client.force_login(self.owner)
        with patch("apps.visual_search.private_access_api.send_gallery_invitation_email"):
            reviewed = self._post(
                reverse("visual_search:private-access-review", args=[item.pk]),
                {"decision": "approved"},
            )
        self.assertEqual(reviewed.status_code, 200)
        self.assertTrue(reviewed.json()["access_granted"])

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_invalid_invitation_is_indistinguishable(self):
        self.client.force_login(self.visitor)
        valid_format = "X" * 50
        invalid = self._post(self.submit_url, {"invitation_token": valid_format})
        missing = self._post(self.submit_url, {})
        self.assertEqual(invalid.status_code, 202)
        self.assertEqual(invalid.json(), missing.json())
        self.assertEqual(PrivateGalleryAccessRequest.objects.count(), 0)

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=False)
    def test_no_shared_cache_fails_closed(self):
        self.client.force_login(self.owner)
        self.assertEqual(self._post(self.invite_url, {}).status_code, 503)

    @override_settings(
        VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True,
        VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True,
        VISUAL_SEARCH_PRIVATE_ACCESS_RATE_LIMIT=1,
    )
    def test_rate_limit_blocks_second_invite(self):
        self.client.force_login(self.owner)
        self.assertEqual(self._post(self.invite_url, {}).status_code, 201)
        self.assertEqual(self._post(self.invite_url, {}).status_code, 429)

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_revocation_prevents_request_and_owner_inbox_isolated(self):
        self.client.force_login(self.owner)
        issued = self._post(self.invite_url, {}).json()
        self.client.force_login(self.visitor)
        self.assertEqual(
            self.client.get(reverse("visual_search:private-access-inbox")).json(),
            {"results": []},
        )
        self.client.force_login(self.owner)
        revoke = self._post(
            reverse("visual_search:private-access-revoke", args=[issued["invitation_id"]]), {}
        )
        self.assertEqual(revoke.status_code, 200)
        self.client.force_login(self.visitor)
        response = self._post(self.submit_url, {"invitation_token": issued["token"]})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(PrivateGalleryAccessRequest.objects.count(), 0)


    def _make_pending(self):
        self.client.force_login(self.owner)
        issued = self._post(self.invite_url, {}).json()
        self.client.force_login(self.visitor)
        self._post(self.submit_url, {"invitation_token": issued["token"]})
        item = PrivateGalleryAccessRequest.objects.get()
        self.client.force_login(self.owner)
        return issued, item

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_email_delivery_failure_rolls_back_and_can_retry(self):
        from apps.galleries.models import AccessToken, GalleryInvitation
        from apps.galleries.services import GalleryInvitationDeliveryError
        _, item = self._make_pending()
        url = reverse("visual_search:private-access-review", args=[item.pk])
        with patch("apps.visual_search.private_access_api.send_gallery_invitation_email", side_effect=GalleryInvitationDeliveryError("offline")):
            response = self._post(url, {"decision": "approved"})
        self.assertEqual(response.status_code, 503)
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")
        self.assertEqual(AccessToken.objects.count(), 0)
        self.assertEqual(GalleryInvitation.objects.count(), 0)
        with patch("apps.visual_search.private_access_api.send_gallery_invitation_email"):
            response = self._post(url, {"decision": "approved"})
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.status, "approved")
        self.assertEqual(AccessToken.objects.count(), 1)

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_revocation_blocks_approval_after_request_submitted(self):
        issued, item = self._make_pending()
        self.assertEqual(self._post(
            reverse("visual_search:private-access-revoke", args=[issued["invitation_id"]]), {}
        ).status_code, 200)
        with patch("apps.visual_search.private_access_api.send_gallery_invitation_email") as mail:
            response = self._post(
                reverse("visual_search:private-access-review", args=[item.pk]),
                {"decision": "approved"},
            )
        self.assertEqual(response.status_code, 400)
        mail.assert_not_called()
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_duplicate_approval_does_not_issue_second_token(self):
        from apps.galleries.models import AccessToken
        _, item = self._make_pending()
        url = reverse("visual_search:private-access-review", args=[item.pk])
        with patch("apps.visual_search.private_access_api.send_gallery_invitation_email") as mail:
            first = self._post(url, {"decision": "approved"})
            second = self._post(url, {"decision": "approved"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(AccessToken.objects.count(), 1)
        mail.assert_called_once()

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_inbox_page_owner_can_view_and_review(self):
        from django.urls import reverse
        self.client.force_login(self.owner)
        issued = self._post(self.invite_url, {}).json()
        self.client.force_login(self.visitor)
        self._post(self.submit_url, {"invitation_token": issued["token"]})
        self.client.force_login(self.owner)
        url = reverse("photographer_workspace:private_gallery_requests")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.visitor.email)
        self.assertContains(response, "Approve &amp; email access")
        self.assertContains(response, 'data-review-url')
        self.assertContains(response, 'Access requests')
        self.assertEqual(len(response.context["requests"]), 1)

    @override_settings(VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED=True, VISUAL_SEARCH_PRIVATE_ACCESS_SHARED_CACHE=True)
    def test_inbox_page_hides_other_photographer_requests(self):
        from django.urls import reverse
        self.client.force_login(self.owner)
        issued = self._post(self.invite_url, {}).json()
        self.client.force_login(self.visitor)
        self._post(self.submit_url, {"invitation_token": issued["token"]})
        self.client.force_login(self.owner)
        owner_response = self.client.get(reverse("photographer_workspace:private_gallery_requests"))
        self.assertEqual(owner_response.status_code, 200)
        self.assertEqual(len(owner_response.context["requests"]), 1)
        self.client.force_login(self.visitor)
        self.assertEqual(self.client.get(reverse("photographer_workspace:private_gallery_requests")).status_code, 302)

    def test_inbox_page_disabled_by_default(self):
        from django.urls import reverse
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("photographer_workspace:private_gallery_requests")).status_code, 404)
