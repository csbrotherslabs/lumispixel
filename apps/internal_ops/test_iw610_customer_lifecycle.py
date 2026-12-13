"""Dedicated lifecycle workflow, stale evidence and session invalidation."""
from unittest import skipUnless
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from apps.accounts.models import User, ClientProfile
from .customer_lifecycle import request_lifecycle,execute_lifecycle
from .governance import decide_approval
from .models import Department,InternalRole,EmployeeProfile,ApprovalRequest,InternalAuditEvent

@skipUnless(connection.vendor=="postgresql","Lifecycle mutations require PostgreSQL")
@override_settings(IW610_LIFECYCLE_ENABLED=True)
class LifecycleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw610-admin@example.invalid",password="test")
        for name,code in (("support","customer-support"),("reviewer","executive")):
            dept,_=Department.objects.get_or_create(code=code,defaults={"name":code})
            role=InternalRole.objects.create(code="iw610-"+name,name="IW610 "+name,department=dept)
            user=User.objects.create_user(email=f"iw610-{name}@example.invalid",password="test",account_status="active",email_verified=True)
            EmployeeProfile.objects.create(user=user,department=dept,role=role,employee_id="IW610-"+name,status="active")
            setattr(cls,name,user)
        cls.target=User.objects.create_user(email="iw610-target@example.invalid",password="test",account_status="active",email_verified=True)
        ClientProfile.objects.create(user=cls.target)
    def request(self,desired="suspended",target=None):
        target=target or User.objects.get(pk=self.target.pk)
        return request_lifecycle(self.support,target.pk,expected_status=target.account_status,desired_status=desired,
            expected_is_active=target.is_active,reason="Synthetic lifecycle review")
    def reviewed(self,desired="suspended"):
        a=self.request(desired)
        return decide_approval(approval=a,reviewer_user=self.reviewer,reviewer_employee=self.reviewer.employee_profile,decision="approved",note="Reviewed")
    def test_three_actor_execution_and_replay(self):
        a=self.reviewed()
        self.target.refresh_from_db()
        self.assertEqual(self.target.account_status,"active")
        for actor in (self.support,self.reviewer):
            with self.assertRaises(PermissionDenied):
                execute_lifecycle(actor,a.pk,note="Denied")
        execute_lifecycle(self.admin,a.pk,note="Approved suspension")
        self.target.refresh_from_db()
        a.refresh_from_db()
        self.assertEqual((self.target.account_status,self.target.is_active,self.target.session_generation),("suspended",False,1))
        self.assertEqual(a.status,"executed")
        with self.assertRaises(PermissionDenied):
            execute_lifecycle(self.admin,a.pk,note="Replay")
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.customer.lifecycle.execute",target_id=str(self.target.pk)).count(),1)
    def test_old_sessions_remain_invalid_after_restore(self):
        from django.contrib.auth import get_user
        from django.test import RequestFactory
        old=Client()
        old.force_login(self.target)
        old_session=old.session
        original_hash=self.target.get_session_auth_hash()
        a=self.reviewed()
        execute_lifecycle(self.admin,a.pk,note="Suspend")
        restored=self.reviewed("active")
        execute_lifecycle(self.admin,restored.pk,note="Restore")
        self.target.refresh_from_db()
        self.assertTrue(self.target.is_active)
        self.assertEqual(self.target.session_generation,2)
        self.assertNotEqual(self.target.get_session_auth_hash(),original_hash)
        request=RequestFactory().get("/")
        request.session=old_session
        self.assertFalse(get_user(request).is_authenticated)
        fresh=Client()
        fresh.force_login(self.target)
        request.session=fresh.session
        self.assertTrue(get_user(request).is_authenticated)
    def test_pending_duplicate_and_stale(self):
        a=self.reviewed()
        with self.assertRaises(ValueError):
            self.request()
        User.objects.filter(pk=self.target.pk).update(session_generation=1)
        with self.assertRaises(ValueError):
            execute_lifecycle(self.admin,a.pk,note="Stale")
        self.target.refresh_from_db()
        self.assertEqual(self.target.account_status,"active")

    def test_tampered_approval(self):
        a=self.reviewed()
        ApprovalRequest.objects.filter(pk=a.pk).update(reason="Tampered")
        with self.assertRaises(PermissionDenied):
            execute_lifecycle(self.admin,a.pk,note="Tampered")
        self.target.refresh_from_db()
        self.assertEqual(self.target.account_status,"active")
    def test_legacy_approval_cannot_execute(self):
        a=self.reviewed()
        InternalAuditEvent.objects.filter(action="internal.customer.lifecycle.request",target_id=a.reference).delete()
        with self.assertRaises(ValueError):
            execute_lifecycle(self.admin,a.pk,note="Missing creation evidence")
    def test_reviewer_revocation(self):
        a=self.reviewed()
        EmployeeProfile.objects.filter(user=self.reviewer).update(status="suspended")
        with self.assertRaises(PermissionDenied):
            execute_lifecycle(self.admin,a.pk,note="Revoked")
    def test_feature_gate_protected_targets_and_post_only(self):
        with override_settings(IW610_LIFECYCLE_ENABLED=False):
            with self.assertRaises(PermissionDenied):
                self.request()
        ClientProfile.objects.create(user=self.support)
        with self.assertRaises(PermissionDenied):
            self.request(target=self.support)
        self.client.force_login(self.support)
        url=reverse("internal_ops:customer_lifecycle_request",args=[self.target.pk])
        self.assertEqual(self.client.get(url).status_code,405)
        self.assertEqual(self.client.post(url,{"expected_is_active":"invalid"}).status_code,400)
    def test_restriction_preserves_login_policy(self):
        a=self.reviewed("restricted")
        execute_lifecycle(self.admin,a.pk,note="Restrict")
        self.target.refresh_from_db()
        self.assertTrue(self.target.can_login)
        self.assertEqual(self.target.session_generation,1)

    def test_request_review_execution_http_and_csrf(self):
        from unittest.mock import patch
        request_url=reverse("internal_ops:customer_lifecycle_request",args=[self.target.pk])
        payload={"expected_status":"active","desired_status":"suspended","expected_is_active":"true","reason":"Synthetic test"}
        strict=Client(enforce_csrf_checks=True)
        strict.force_login(self.support)
        self.assertEqual(strict.post(request_url,payload).status_code,403)
        self.client.force_login(self.support)
        result=self.client.post(request_url,payload)
        self.assertEqual(result.status_code,302)
        approval=ApprovalRequest.objects.get(target_id=str(self.target.pk),kind="account_restriction")
        self.assertEqual(approval.status,"pending")
        review_url=reverse("internal_ops:approval_detail",args=[approval.reference])
        self.client.force_login(self.reviewer)
        self.assertEqual(self.client.post(review_url,{"action":"approved","note":"Independent review"}).status_code,302)
        self.client.force_login(self.admin)
        execute_url=reverse("internal_ops:customer_lifecycle_execute",args=[approval.reference])
        self.assertEqual(self.client.get(execute_url).status_code,405)
        self.assertEqual(self.client.post(execute_url,{"note":"No confirmation"}).status_code,400)
        # Domain state and audit writes roll back together on a finalizer failure.
        with patch("apps.internal_ops.resource_operations._complete_execution",side_effect=RuntimeError("synthetic rollback")):
            with self.assertRaises(RuntimeError):
                execute_lifecycle(self.admin,approval.pk,note="Rollback")
        self.target.refresh_from_db()
        approval.refresh_from_db()
        self.assertEqual((self.target.account_status,approval.status),("active","approved"))
        self.assertFalse(InternalAuditEvent.objects.filter(action="internal.customer.lifecycle.execute",target_id=str(self.target.pk)).exists())
        self.assertEqual(self.client.post(execute_url,{"note":"Execute","confirm":"execute"}).status_code,302)
        self.target.refresh_from_db()
        self.assertEqual(self.target.account_status,"suspended")

    def test_stale_full_save_cannot_reverse_generation(self):
        from django.db import IntegrityError,transaction
        stale=User.objects.get(pk=self.target.pk)
        a=self.reviewed()
        execute_lifecycle(self.admin,a.pk,note="Suspend")
        with self.assertRaises(IntegrityError),transaction.atomic():
            stale.first_name="Stale edit"
            stale.save()
        with self.assertRaises(IntegrityError),transaction.atomic():
            User.objects.filter(pk=stale.pk).update(session_generation=0)
        self.target.refresh_from_db()
        self.assertEqual((self.target.account_status,self.target.is_active,self.target.session_generation),("suspended",False,1))
