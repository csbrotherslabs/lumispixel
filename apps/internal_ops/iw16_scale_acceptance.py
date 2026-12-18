"""Explicit PostgreSQL warm synthetic IW16 selector and rendered-request budgets."""
import json
import math
from datetime import timedelta
from statistics import median
from time import perf_counter

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.automation.models import OperationalException
from .intelligence_snapshots import _current_day, sync_registry
from .iw13_models import ComplianceObligation, PrivacyRequest, SecurityIncident, TrustSafetyCase
from .iw3_fixtures import assert_test_database
from .models import (ApprovalRequest, Department, EmployeeProfile, InternalRole,
                     MetricAggregationRun, MetricSnapshot, SupportTicket, SystemAlert, SystemIncident)
from .operational_priorities import LIMIT, operational_priorities


class IW16ScaleAcceptance(TestCase):
    def seed(self, previous, total):
        # Deterministic unique references avoid random short-reference collisions.
        # 20% active rows; explicitly separate owned and foreign work.
        for start in range(previous, total, 500):
            batch = range(start, min(start+500, total))
            SupportTicket.objects.bulk_create([
                SupportTicket(reference=f"F-T-{i:08}", requester=self.customer,
                    category="technical", priority="urgent" if i % 5 == 0 else "normal",
                    status="open" if i % 5 == 0 else "closed",
                    resolved_at=None if i % 5 == 0 else self.now-timedelta(days=1),
                    subject="SCALE PRIVATE SUBJECT", description="SCALE PRIVATE BODY",
                    assignee=self.employee if i % 10 == 0 else None,
                    queue=self.employee.department if i % 10 == 0 else self.other_department,
                    due_at=self.now-timedelta(days=1) if i % 10 == 0 else None)
                for i in batch], batch_size=500)
            ApprovalRequest.objects.bulk_create([
                ApprovalRequest(reference=f"F-A-{i:08}", kind="other",
                    risk_level="high" if i % 5 == 0 else "low",
                    status="pending" if i % 5 == 0 else "cancelled",
                    title="SCALE PRIVATE APPROVAL", reason="SCALE PRIVATE REASON",
                    requester_user=self.engineer if i % 10 == 0 else self.admin,
                    approver_department=self.employee.department if i % 10 == 0 else self.other_department)
                for i in batch], batch_size=500)
        for start in range(previous//5, total//5, 500):
            OperationalException.objects.bulk_create([
                OperationalException(source="platform", source_id=str(i+1000000),
                    code="execution_uncertain", status="open" if i % 5 == 0 else "resolved",
                    assigned_to=self.admin)
                for i in range(start, min(start+500,total//5))], batch_size=500)

    def plan_summary(self, captured, total, operation):
        # Review actual plans once per scale, not inside timed samples. Only
        # SELECTs with bounded domain rows; emit node summaries, never SQL or data.
        tables = [model._meta.db_table for model in (SupportTicket, ApprovalRequest, OperationalException)]
        for entry in captured:
            sql = entry["sql"]
            if not sql.lstrip().upper().startswith("SELECT") or "LIMIT 6" not in sql.upper():
                continue
            selected = next((table for table in tables if f'FROM "{table}"' in sql), None)
            if selected is None:
                continue
            with connection.cursor() as cursor:
                cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
                result = cursor.fetchone()[0]
            if isinstance(result, str):
                result = json.loads(result)
            plan = result[0]
            def nodes(node):
                yield {key: node[key] for key in ("Node Type", "Index Name", "Actual Rows",
                    "Actual Loops", "Shared Hit Blocks", "Shared Read Blocks") if key in node}
                for child in node.get("Plans", []):
                    yield from nodes(child)
            print("IW16_PLAN " + json.dumps({"rows_per_register":total,"operation":operation,
                "table":selected,"execution_ms":plan["Execution Time"],"nodes":list(nodes(plan["Plan"]))}), flush=True)

    def test_integrated_warm_budgets_and_bounded_source_selection(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql", "PostgreSQL required for IW16 scale gate")
        User = get_user_model()
        self.admin = User.objects.create_superuser(email="iw16-scale-admin@example.invalid")
        self.customer = User.objects.create_user(email="iw16-scale-customer@example.invalid")
        self.engineer = User.objects.create_user(email="iw16-scale-engineer@example.invalid",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        department = Department.objects.get(code="engineering")
        self.other_department = Department.objects.get(code="customer-support")
        role = InternalRole.objects.create(name="Scale engineering", code="iw16-scale-eng", department=department)
        self.employee = EmployeeProfile.objects.create(user=self.engineer, employee_id="IW16-SCALE",
            status="active", department=department, role=role)
        self.now = timezone.now()
        alert = SystemAlert.objects.create(key="platform.database", component="db", severity="critical",
            title="SCALE PRIVATE ALERT", message="SCALE PRIVATE MESSAGE")
        SystemIncident.objects.create(dependency="platform.database", severity="sev1", detected_at=self.now,
            first_failure_at=self.now, response_started_at=self.now, alert=alert, assignee=self.employee)
        SystemAlert.objects.create(key="support.queue", component="support", severity="warning",
            title="SCALE PRIVATE ALERT", message="SCALE PRIVATE MESSAGE")
        SecurityIncident.objects.create(kind="account", severity="high", opened_by=self.admin)
        TrustSafetyCase.objects.create(kind="fraud", severity="high", opened_by=self.admin)
        PrivacyRequest.objects.create(kind="access", subject=self.customer, opened_by=self.admin)
        ComplianceObligation.objects.create(kind="policy", opened_by=self.admin)
        definitions = sync_registry()
        start = _current_day(self.now).start
        run = MetricAggregationRun.objects.create(requested_start=start-timedelta(days=1),
            requested_end=start, status="partial", finished_at=self.now)
        MetricSnapshot.objects.create(definition=definitions["customer.registered"], run=run,
            period_start=start, period_end=start+timedelta(days=1), calculated_at=self.now,
            status="measured", value=1234)
        admin_client, engineer_client = Client(), Client()
        admin_client.force_login(self.admin)
        engineer_client.force_login(self.engineer)
        url = reverse("internal_ops:dashboard")

        def get(client, params):
            response = client.get(url, params)
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertNotContains(response, "SCALE PRIVATE")
            return response

        def groups(result, actor):
            indexed = {g["key"]: g for g in result}
            self.assertEqual(set(indexed), ({"approvals","support","incidents"} if actor == "engineer" else
                {"approvals","support","incidents","alerts","automation","security","safety","privacy","compliance"}))
            for key in ("support","approvals"):
                self.assertEqual(len(indexed[key]["rows"]), LIMIT)
                self.assertTrue(indexed[key]["more"])
                if actor == "engineer":
                    self.assertTrue(all("you" in row["ownership"].lower() for row in indexed[key]["rows"]))
            self.assertTrue(all(len(g["rows"]) <= LIMIT for g in result))
            self.assertNotIn("SCALE PRIVATE", repr(result))

        previous, baseline = 0, {}
        for total in (1000, 50000):
            self.seed(previous,total)
            self.assertEqual(SupportTicket.objects.count(),total)
            self.assertEqual(ApprovalRequest.objects.count(),total)
            self.assertEqual(OperationalException.objects.count(),total//5)
            with connection.cursor() as cursor:
                for model in (SupportTicket, ApprovalRequest, OperationalException):
                    cursor.execute("ANALYZE " + connection.ops.quote_name(model._meta.db_table))

            def overview():
                response = get(admin_client, {"days":"90"})
                cards = {c["key"]:c for s in response.context["intelligence"]["sections"] for c in s["cards"]}
                self.assertEqual(cards["customer.registered"]["values"][0]["value"],1234)

            def priorities(client, actor, scope):
                response = get(client, {"view":"priorities","scope":scope})
                groups(response.context["priority_groups"],actor)

            def selector(user, actor, scope):
                groups(operational_priorities(user,scope),actor)

            operations = (
                ("overview",overview,400,15),
                ("admin_selector",lambda:selector(self.admin,"admin","visible"),250,15),
                ("engineer_selector",lambda:selector(self.engineer,"engineer","mine"),250,15),
                ("admin_priorities",lambda:priorities(admin_client,"admin","visible"),500,30),
                ("engineer_priorities",lambda:priorities(engineer_client,"engineer","mine"),500,30),
                ("governance",lambda:get(admin_client,{"view":"governance"}),500,15),
            )
            for name,fn,budget,query_budget in operations:
                fn()
                fn()
                timings,query_counts=[],[]
                with self.subTest(rows=total,operation=name):
                    for _ in range(20):
                        began=perf_counter()
                        with CaptureQueriesContext(connection) as captured:
                            fn()
                        timings.append((perf_counter()-began)*1000)
                        query_counts.append(len(captured))
                    p95=sorted(timings)[math.ceil(.95*len(timings))-1]
                    print("IW16_SCALE "+json.dumps({"rows_per_register":total,"findings":total//5,
                        "operation":name,"samples":len(timings),"p50_ms":round(median(timings),2),
                        "p95_ms":round(p95,2),"max_queries":max(query_counts),"p95_budget_ms":budget,
                        "query_budget":query_budget}),flush=True)
                    self.assertLessEqual(p95,budget)
                    self.assertLessEqual(max(query_counts),query_budget)
                    if name in baseline:
                        self.assertLessEqual(max(query_counts),baseline[name]+2)
                    baseline[name]=max(query_counts)
                    if name.endswith("_selector"):
                        self.plan_summary(captured,total,name)
                        # Explicitly ensure private columns are not fetched by
                        # the ticket/approval projection (not actor/auth SQL).
                        for entry in captured:
                            sql=entry["sql"].lower()
                            if f'from "{SupportTicket._meta.db_table}"' in sql:
                                self.assertNotIn('"subject"',sql)
                                self.assertNotIn('"description"',sql)
                            if f'from "{ApprovalRequest._meta.db_table}"' in sql:
                                self.assertNotIn('"title"',sql)
                                self.assertNotIn('"reason"',sql)
                                self.assertNotIn('"proposed_changes"',sql)
            previous=total
