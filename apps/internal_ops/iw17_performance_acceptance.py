"""Explicit isolated PostgreSQL mixed-domain read baseline, not a load test.

Run by dotted label only, like IW11/IW14/IW15/IW16 scale acceptance.
No live providers, workers, scheduler, network, production credentials or raw SQL logs.
"""
import json
import platform
import sys
import tracemalloc
from datetime import timedelta
from hashlib import sha256
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.ai_engine.models import AIJob
from apps.automation.models import AutomationAttempt, AutomationJob
from apps.galleries.models import Gallery
from apps.notifications.models import EmailAttempt, EmailDelivery
from .customer_command import refresh_customer_command
from .intelligence_snapshots import _current_day, sync_registry
from .iw3_fixtures import assert_test_database, seed_audits, seed_workspaces
from .iw13_models import SecurityIncident
from .iw17_performance_metrics import observe, plan_summary, summarize
from .models import (
    ApprovalRequest, Department, EmployeeProfile, InternalAuditEvent, InternalRole,
    MetricAggregationRun, MetricSnapshot, SupportTicket, SystemAlert,
)
from .navigation import MODULES
from .reporting.models import ReportRequest
from .reporting.registry import REPORTS

User = get_user_model()
SCALES = (100, 1000)
SAMPLES = 20

# Fixed server-owned GET scenarios. Budgets are inherited, not newly invented:
# the existing large-domain suites preserve their exact fixture-specific gates.
# Each tuple: label, route, kwargs, query, optional bound context, max rows,
# existing warm p95 ms budget, existing query count budget.
SCENARIOS = (
    ("command_center", "dashboard", {}, {"days": "90"}, None, None, 400, 15),
    ("priorities", "dashboard", {}, {"view": "priorities", "scope": "visible"}, None, None, 500, 30),
    ("governance", "dashboard", {}, {"view": "governance"}, None, None, 500, 15),
    ("customer_command", "customer_command", {}, {}, None, None, None, None),
    ("customer_directory", "customers", {}, {}, "customer_rows", 50, None, 15),
    ("photographer_directory", "photographer_list", {}, {}, "rows", 50, None, None),
    ("employee_command", "employee_command", {}, {}, None, None, None, None),
    ("employee_directory", "employees", {}, {}, "employees", 50, None, None),
    ("support_command", "support_command", {}, {}, None, None, None, None),
    ("support_directory", "tickets", {}, {}, "tickets", 50, None, None),
    ("ai_overview", "ai_operations", {}, {}, "workspace_rows", 50, None, None),
    ("storage_overview", "storage_operations", {}, {}, None, None, None, None),
    ("infrastructure", "infrastructure_economics", {}, {}, None, None, None, None),
    ("billing_overview", "billing_operations", {}, {}, None, None, None, None),
    ("subscription_directory", "billing_operations", {}, {"section": "subscriptions"}, "subscriptions", 50, None, None),
    ("photographer_finance", "photographer_financial_operations", {}, {}, None, None, None, None),
    ("system_health", "system", {}, {}, None, None, None, None),
    ("automation_center", "automation_center", {}, {}, None, None, None, None),
    ("email_operations", "email_operations", {}, {}, None, None, None, None),
    ("trust_safety", "iw13_overview", {}, {}, None, None, None, None),
    ("security_register", "iw13_register", {"name": "security"}, {}, "rows", 30, None, None),
    ("growth", "growth", {}, {"tab": "overview", "days": "90"}, None, None, 400, 15),
    ("reporting", "reporting", {}, {"tab": "overview", "report": "EX01"}, None, None, 500, None),
    ("report_library", "reporting", {}, {"tab": "library"}, "records", 20, 350, None),
    ("approvals", "approvals", {}, {}, "approvals", 50, None, None),
    ("audit", "audit", {}, {}, "events", 50, None, None),
)


def emit(kind, data):
    print(kind + " " + json.dumps(data, sort_keys=True, allow_nan=False), flush=True)


def connection_snapshot():
    """Observe only aggregate local test DB connections, never session identities/SQL."""
    assert_test_database()
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT name, setting::integer FROM pg_settings
            WHERE name IN ('max_connections', 'superuser_reserved_connections',
                           'reserved_connections', 'server_version_num')
        """)
        limits = dict(cursor.fetchall())
        cursor.execute("""
            SELECT count(*), count(*) FILTER (WHERE state = 'active')
            FROM pg_stat_activity
            WHERE datname = current_database() AND backend_type = 'client backend'
        """)
        total, active = cursor.fetchone()
    return {"server_version_num": limits["server_version_num"],
            "cluster_max_connections": limits["max_connections"],
            "superuser_reserved_connections": limits["superuser_reserved_connections"],
            "reserved_connections": limits.get("reserved_connections", 0),
            "test_database_client_backends": total, "test_database_active_backends": active}


def allocation_diagnostic(operation):
    # Deliberately not part of latency/CPU samples. Python allocations only,
    # not RSS, native libraries, PostgreSQL, or total host memory.
    if tracemalloc.is_tracing():
        raise RuntimeError("Run benchmark without an existing allocation tracer.")
    tracemalloc.start()
    try:
        operation()
        _, peak = tracemalloc.get_traced_memory()
        return peak
    finally:
        tracemalloc.stop()


def key(value):
    return sha256(str(value).encode()).hexdigest()


class EnterpriseReadFixture:
    """Shared synthetic data and actors for serial and concurrent acceptance."""
    def setup_actors(self):
        self.admin = User.objects.create_superuser(email="iw17-perf-admin@example.invalid")
        self.department = Department.objects.get(code="customer-support")
        self.role = InternalRole.objects.create(
            code="iw17-perf-support", name="Synthetic support", department=self.department)
        self.support = User.objects.create_user(email="iw17-perf-support@example.invalid",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        self.employee = EmployeeProfile.objects.create(
            user=self.support, employee_id="IW17-PERF-SUPPORT", status="active",
            department=self.department, role=self.role)
        self.admin_client, self.support_client = Client(), Client()
        self.admin_client.force_login(self.admin)
        self.support_client.force_login(self.support)
        self.now = timezone.now()
        self.end = _current_day(self.now).start
        self.definitions = sync_registry()

    def seed(self, start, stop):
        assert_test_database()
        count = stop - start
        seed_workspaces(start, count)
        seed_audits(count, start=start)
        self.assertEqual(Gallery.objects.filter(photographer__slug__startswith="iw3-studio-").count(), stop)
        # Every seeded job is owner-consistent and queued/free. No worker or
        # billing handler runs. Historic domain scale tests cover deeper data.
        new_workspaces = list(
            Gallery.objects.filter(photographer__slug__in=[
                f"iw3-studio-{i}" for i in range(start, stop)])
            .values_list("photographer_id", "id").order_by("photographer_id"))
        self.assertEqual(len(new_workspaces), count)
        customers = list(User.objects.filter(email__startswith="iw3-studio-")
            .values_list("pk", flat=True).order_by("pk"))
        self.assertEqual(len(customers), stop)
        employees = User.objects.bulk_create([
            User(email=f"iw17-perf-employee-{i}@example.invalid", password="!",
                 account_status=User.AccountStatus.ACTIVE, email_verified=True)
            for i in range(start//10, stop//10)], batch_size=100)
        EmployeeProfile.objects.bulk_create([
            EmployeeProfile(user=u, employee_id=f"IW17-PERF-{i}", status="active",
                            department=self.department, role=self.role)
            for i, u in zip(range(start//10, stop//10), employees)], batch_size=100)
        SupportTicket.objects.bulk_create([
            SupportTicket(reference=f"B-T-{i:08}", requester_id=customers[i % len(customers)],
                category="technical", subject="Synthetic ticket", description="Synthetic",
                status="open" if i % 5 == 0 else "closed",
                resolved_at=None if i % 5 == 0 else self.now,
                queue=self.department, assignee=self.employee if i % 5 == 0 else None)
            for i in range(start, stop)], batch_size=500)
        ApprovalRequest.objects.bulk_create([
            ApprovalRequest(reference=f"B-A-{i:08}", requester_user=self.admin,
                approver_department=self.department, kind="other", title="Synthetic approval",
                reason="Synthetic", status="pending")
            for i in range(start, stop)], batch_size=500)
        SystemAlert.objects.bulk_create([
            SystemAlert(key=f"platform.iw17.synthetic.{i}", component="Synthetic",
                title="Synthetic alert", message="Synthetic",
                status="open" if i % 5 == 0 else "resolved",
                resolved_at=None if i % 5 == 0 else self.now)
            for i in range(start, stop)], batch_size=500)
        SecurityIncident.objects.bulk_create([
            SecurityIncident(kind="account", severity="high", opened_by=self.admin)
            for _ in range(count)], batch_size=500)
        AIJob.objects.bulk_create([
            AIJob(photographer_id=owner, gallery_id=gallery, task_type="blur_detection")
            for owner, gallery in new_workspaces], batch_size=500)
        jobs = AutomationJob.objects.bulk_create([
            AutomationJob(photographer_id=owner, kind="synthetic", event_key=f"iw17:{i}",
                target_id=gallery, status="succeeded", attempts=1, finished_at=self.now)
            for i, (owner, gallery) in zip(range(start, stop), new_workspaces)], batch_size=500)
        AutomationAttempt.objects.bulk_create([
            AutomationAttempt(job=job, number=1, started_at=self.now,
                finished_at=self.now, outcome="succeeded") for job in jobs], batch_size=500)
        deliveries = EmailDelivery.objects.bulk_create([
            EmailDelivery(idempotency_key=key(f"iw17-{i}"), event_key=f"iw17:{i}",
                subject="Synthetic", plain_body="", recipients=["synthetic@example.invalid"],
                status="sent", attempt_count=1, sent_at=self.now)
            for i in range(start, stop)], batch_size=500)
        EmailAttempt.objects.bulk_create([
            EmailAttempt(delivery=d, number=1, transport="brevo", started_at=self.now,
                finished_at=self.now, outcome="sent", provider_message_id=f"iw17-{d.pk}")
            for d in deliveries], batch_size=500)
        definition = REPORTS["GR01"]
        ReportRequest.objects.bulk_create([
            ReportRequest(owner=self.admin, token=uuid4(), report_key=definition.key,
                definition_version=definition.version, format="csv",
                period_start=self.end-timedelta(days=30), period_end=self.end)
            for _ in range(count)], batch_size=500)

        # Update one actual synthetic stock observation (not fabricated
        # production analytics). Detailed snapshot/currency/ledger tests remain separate.
        run = MetricAggregationRun.objects.create(
            requested_start=self.end-timedelta(days=1), requested_end=self.end,
            status="partial", finished_at=timezone.now())
        MetricSnapshot.objects.update_or_create(
            definition=self.definitions["customer.registered"], dimension="",
            period_start=self.end, period_end=self.end+timedelta(days=1),
            defaults={"run": run, "status": "measured", "value": stop, "calculated_at": timezone.now()})
        refresh_customer_command()
        populations = (
            SupportTicket.objects.filter(reference__startswith="B-T-"),
            ApprovalRequest.objects.filter(reference__startswith="B-A-"),
            SystemAlert.objects.filter(key__startswith="platform.iw17.synthetic."),
            SecurityIncident.objects.filter(opened_by=self.admin),
            AIJob.objects.filter(photographer__slug__startswith="iw3-studio-"),
            AutomationJob.objects.filter(event_key__startswith="iw17:"),
            EmailDelivery.objects.filter(event_key__startswith="iw17:"),
            ReportRequest.objects.filter(owner=self.admin),
        )
        for population in populations:
            self.assertEqual(population.count(), stop, population.model.__name__)
        with connection.cursor() as cursor:
            for model in (User, Gallery, EmployeeProfile, InternalAuditEvent, SupportTicket,
                          ApprovalRequest, SystemAlert, SecurityIncident, AIJob, AutomationJob,
                          EmailDelivery, ReportRequest):
                cursor.execute("ANALYZE " + connection.ops.quote_name(model._meta.db_table))

class EnterpriseReadPerformanceAcceptance(EnterpriseReadFixture, TestCase):
    def request(self, client, scenario):
        name, route, kwargs, params, context_key, bound, _, _ = scenario
        response = client.get(reverse(f"internal_ops:{route}", kwargs=kwargs), params)
        self.assertEqual(response.status_code, 200, name)
        self.assertIn("no-store", response.get("Cache-Control", ""), name)
        if context_key:
            rows = response.context[context_key]
            self.assertGreater(len(rows), 0, name)
            self.assertLessEqual(len(rows), bound, name)
        if name == "command_center":
            cards = {c["key"]: c for group in response.context["intelligence"]["sections"]
                     for c in group["cards"]}
            self.assertEqual(cards["customer.registered"]["values"][0]["value"], self.population)
        return response

    def measure(self, client, scenario, role, baseline):
        name, _, _, _, _, _, time_budget, query_budget = scenario
        # The historical absolute customer-directory budget was established
        # for the admin fixture; scoped support is observed separately.
        if role != "admin":
            time_budget = query_budget = None
        operation = lambda: self.request(client, scenario)
        result, first = observe(connection, operation)
        del result
        operation()  # two observations before the timed warm population
        samples = []
        for _ in range(SAMPLES):
            result, measurement = observe(connection, operation)
            del result
            samples.append(measurement)
        summary = summarize(samples)
        peak = allocation_diagnostic(operation)
        key_id = (role, name)
        query_growth = (summary["queries_max"] - baseline[key_id]) if key_id in baseline else None
        emit("IW17_READ", {"population": self.population, "role": role, "scenario": name,
            "first_observed_ms": first["wall_ms"], "python_allocation_peak_bytes": peak,
            "query_growth": query_growth, **summary,
            "existing_p95_budget_ms": time_budget, "existing_query_budget": query_budget})
        if time_budget is not None:
            self.assertLessEqual(summary["wall_ms_p95"], time_budget, name)
        if query_budget is not None:
            self.assertLessEqual(summary["queries_max"], query_budget, name)
        # Inherit explicit +2 growth only for previously established fixed
        # integrated/growth/report read contracts. Other growth is diagnostic.
        if name in ("command_center", "priorities", "governance", "growth", "reporting", "report_library") and query_growth is not None:
            self.assertLessEqual(query_growth, 2, name)
        baseline.setdefault(key_id, summary["queries_max"])

    def pagination(self):
        # Signed cursor is exercised by real HTTP navigation. No raw cursor,
        # record identity or query text is persisted in benchmark evidence.
        paths = (
            ("customers", {}, "rows", "navigation"),
            ("employees", {}, "employees", "navigation"),
            ("tickets", {}, "tickets", "nav"),
            ("approvals", {}, "approvals", "navigation"),
            ("billing_operations", {"section": "subscriptions"}, "subscriptions", "navigation"),
        )
        def ids(response, key):
            return {row["pk"] if isinstance(row, dict) else row.pk for row in response.context[key]}
        for route, params, rows_key, nav_key in paths:
            url = reverse(f"internal_ops:{route}")
            first, first_measure = observe(connection, lambda: self.admin_client.get(url, params))
            self.assertEqual(first.status_code, 200, route)
            next_url = first.context[nav_key]["next_url"]
            self.assertTrue(next_url.startswith("?"), route)
            second, second_measure = observe(connection, lambda: self.admin_client.get(url + next_url))
            self.assertEqual(second.status_code, 200, route)
            first_ids, second_ids = ids(first, rows_key), ids(second, rows_key)
            self.assertEqual(len(first_ids), 50, route)
            self.assertTrue(0 < len(second_ids) <= 50, route)
            self.assertFalse(first_ids & second_ids, route)
            emit("IW17_PAGE", {"population": self.population, "route": route,
                "first_rows": len(first_ids), "second_rows": len(second_ids),
                "first": first_measure, "second": second_measure})

    def plans(self):
        # Representative bounded SELECT shapes, not a claim of exact full-view
        # plans: existing IW16 selector EXPLAIN and domain gates remain required.
        shapes = {
            "open_support": SupportTicket.objects.filter(queue=self.department, status="open")
                .order_by("-created_at", "-pk").values("pk", "status", "priority")[:51],
            "pending_approvals": ApprovalRequest.objects.filter(status="pending")
                .order_by("-created_at", "-pk").values("pk", "status")[:51],
            "recent_audit": InternalAuditEvent.objects.order_by("-created_at", "-pk")
                .values("pk", "category", "action")[:51],
        }
        for label, query in shapes.items():
            plan = json.loads(query.explain(analyze=True, buffers=True, format="json"))
            emit("IW17_PLAN", {"population": self.population, "shape": label, **plan_summary(plan)})

    def test_two_scale_internal_workspace_reads(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql", "IW17 measurements require isolated PostgreSQL")
        self.setup_actors()
        emit("IW17_ENV", {"python": platform.python_version(), "platform": sys.platform,
            "cache_backend": caches["default"].__class__.__name__, "samples_per_scenario": SAMPLES,
            "measurement": "single_threaded_in_process_warm", "database": connection.vendor})
        self.assertTrue({module.route for module in MODULES} <= {item[1] for item in SCENARIOS})
        previous, baseline = 0, {}
        for population in SCALES:
            self.population = population
            self.seed(previous, population)
            emit("IW17_CONNECTIONS", {"population": population, "phase": "before", **connection_snapshot()})
            for scenario in SCENARIOS:
                with self.subTest(population=population, scenario=scenario[0], role="admin"):
                    self.measure(self.admin_client, scenario, "admin", baseline)
            for name in ("customer_directory", "support_directory"):
                scenario = next(s for s in SCENARIOS if s[0] == name)
                with self.subTest(population=population, scenario=name, role="support"):
                    self.measure(self.support_client, scenario, "support", baseline)
            # Do not optimize by bypassing the independent capability gate.
            for route in ("automation_center", "billing_operations", "growth"):
                self.assertEqual(self.support_client.get(reverse(f"internal_ops:{route}")).status_code, 403)
            if population == SCALES[-1]:
                self.pagination()
            self.plans()
            emit("IW17_CONNECTIONS", {"population": population, "phase": "after", **connection_snapshot()})
            previous = population

