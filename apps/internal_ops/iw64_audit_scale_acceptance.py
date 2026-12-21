"""Opt-in local PostgreSQL targeted customer audit acceptance."""
import os
from statistics import mean
from time import perf_counter
from django.db import connection
from django.test import TestCase
from apps.accounts.models import User
from .models import InternalAuditEvent, ApprovalRequest
from .audit_permissions import customer_view_events, visible_audit_events
from .customer_privacy import customer_audit_history
from .iw6_concurrency_acceptance import seed_population
from .iw3_fixtures import assert_test_database
from .iw6_baseline_acceptance import CustomerSQL, emit, percentile


class CustomerAuditScaleAcceptance(TestCase):
    def test_targeted_audit_scale(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        mode=os.getenv("IW6_SCALE","moderate")
        self.assertIn(mode,("moderate","enterprise"))
        samples=int(os.getenv("IW64_SAMPLES","30"))
        self.assertTrue(10<=samples<=100)
        owner,target,staff=seed_population()
        admin=User.objects.create_superuser(email="iw64-scale-admin@example.invalid",password="test")
        support=staff["support"].user
        executive=staff["executive"].user
        hidden=ApprovalRequest.objects.create(requester_user=executive,requester=staff["executive"],
            approver_department=staff["executive"].department,kind=ApprovalRequest.Kind.OTHER,
            title="Synthetic",reason="Synthetic")
        linked=InternalAuditEvent.objects.create(category="customer",action="internal.customer.view",
            target_type="accounts.User",target_id=str(owner.pk),summary="Synthetic",
            metadata={"approval_reference":hidden.reference})
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE "+connection.ops.quote_name(InternalAuditEvent._meta.db_table))
        for actor,label in ((support,"support"),(executive,"executive"),(admin,"superuser")):
            legacy=visible_audit_events(actor,InternalAuditEvent.objects.all()).filter(
                category="customer",action="internal.customer.view",target_type="accounts.User",
                target_id=str(owner.pk)).order_by("-created_at","-pk")
            expected=list(legacy.values_list("pk",flat=True)[:10])
            self.assertEqual(len(expected),10)
            self.assertEqual(linked.pk in expected,label!="support")
            self.assertEqual(list(customer_view_events(actor,owner.pk).values_list("pk",flat=True)[:10]),expected)
            timings,queries=[],[]
            for _ in range(samples):
                probe=CustomerSQL()
                started=perf_counter()
                with connection.execute_wrapper(probe):
                    rows=customer_audit_history(actor,owner.pk)
                timings.append((perf_counter()-started)*1000)
                queries.append(len(probe.rows))
                self.assertEqual([row["event_id"] for row in rows],expected)
            self.assertLessEqual(max(queries),3)
            p95=percentile(timings,.95)
            met=mean(timings)<=250 and p95<=400
            emit("AUDIT_BENCH",mode=mode,actor=label,samples=samples,
                 mean_ms=round(mean(timings),3),p95_ms=round(p95,3),
                 queries_max=max(queries),target_met=met)
            if os.getenv("IW64_EXPLAIN")=="1":
                for plan in probe.safe_plans():
                    emit("AUDIT_PLAN",mode=mode,actor=label,**plan)
            if os.getenv("IW64_STRICT_LATENCY")=="1":
                self.assertTrue(met,label)
        # Reads must not create any audit events. Legacy HTTP view remains the
        # audited surface; future customer 360 must record its own view audit.
        self.assertEqual(InternalAuditEvent.objects.filter(category="customer",
            action="internal.customer.view",target_type="accounts.User",target_id=str(owner.pk)).count(),5001)
