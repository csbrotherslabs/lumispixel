"""Local PostgreSQL transaction-level lifecycle replay and competing-request tests."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.core.exceptions import PermissionDenied
from django.db import connection,connections
from django.test import TransactionTestCase,override_settings
from apps.accounts.models import User,ClientProfile
from .customer_lifecycle import request_lifecycle,execute_lifecycle
from .governance import decide_approval
from .iw3_fixtures import assert_test_database
from .models import ApprovalRequest,Department,InternalRole,EmployeeProfile,InternalAuditEvent

@skipUnless(connection.vendor=="postgresql","Requires PostgreSQL row locks")
class LifecycleConcurrencyAcceptance(TransactionTestCase):
    def test_competing_requests_and_single_execution(self):
        # UserSettingsHolder exposes SETTINGS_MODULE=None while override_settings
        # is active. Validate the original configuration before enabling the
        # test-only mutation flag; keep the shared isolation guard unchanged.
        assert_test_database()
        self._exercise_lifecycle_race()

    @override_settings(IW610_LIFECYCLE_ENABLED=True)
    def _exercise_lifecycle_race(self):
        admin=User.objects.create_superuser(email="iw610-race-admin@example.invalid",password="test")
        staff={}
        for label,code in (("support","customer-support"),("reviewer","executive")):
            d,_=Department.objects.get_or_create(code=code,defaults={"name":code})
            role=InternalRole.objects.create(code="iw610-race-"+label,name="Race "+label,department=d)
            u=User.objects.create_user(email=f"iw610-race-{label}@example.invalid",password="test",account_status="active",email_verified=True)
            EmployeeProfile.objects.create(user=u,department=d,role=role,employee_id="IW610-RACE-"+label,status="active")
            staff[label]=u
        target=User.objects.create_user(email="iw610-race-target@example.invalid",password="test",account_status="active",email_verified=True)
        ClientProfile.objects.create(user=target)
        def race(action):
            barrier=Barrier(2)
            def worker():
                try:
                    barrier.wait(timeout=10)
                    with connection.cursor() as cursor:
                        cursor.execute("SET statement_timeout = '10000ms'")
                    action()
                    return "success"
                except (ValueError,PermissionDenied):
                    return "denied"
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(f.result(timeout=20) for f in [pool.submit(worker),pool.submit(worker)])
        self.assertEqual(race(lambda:request_lifecycle(staff["support"],target.pk,expected_status="active",
            desired_status="suspended",expected_is_active=True,reason="Synthetic race")),["denied","success"])
        a=ApprovalRequest.objects.get(target_id=str(target.pk),kind="account_restriction")
        decide_approval(approval=a,reviewer_user=staff["reviewer"],reviewer_employee=staff["reviewer"].employee_profile,decision="approved",note="Reviewed")
        self.assertEqual(race(lambda:execute_lifecycle(admin,a.pk,note="Synthetic race")),["denied","success"])
        target.refresh_from_db();a.refresh_from_db()
        self.assertEqual((target.account_status,target.is_active,target.session_generation,a.status),("suspended",False,1,"executed"))
        self.assertEqual(InternalAuditEvent.objects.filter(action="internal.customer.lifecycle.execute",target_id=str(target.pk)).count(),1)
