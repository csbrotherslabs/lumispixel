"""One explicit isolated local PostgreSQL moderate/enterprise exercise.

Synthetic fixtures only, no external provider or production access. Query budgets
and reconciliation identities are hard gates; timing is reported with a separate
optional strict gate because local hardware differs.
"""
import json
import os
from datetime import timedelta
from decimal import Decimal
from statistics import mean
from time import perf_counter
from unittest.mock import patch

from django.conf import settings
from django.db import connection, transaction
from django.test import TestCase
from django.utils import timezone
from django.contrib.auth import get_user_model
from apps.accounts.models import PhotographerProfile
from apps.billing.models import Subscription, SubscriptionLifecycleEvent
from apps.clients.models import Client, ClientSession, ClientInvoice, InvoicePayment, PaymentRefund, InvoiceCredit, CreditApplication
from .iw3_fixtures import assert_test_database, seed_workspaces
from .iw5_scale_acceptance import RequestSQL, percentile95
from .financial_operations import financial_report, reconciliation_projection
from .financial_history import history_report, PLATFORM_STOCK, PLATFORM_FLOW, PHOTO_STOCK, PHOTO_FLOW, RECONCILIATION
from .intelligence_contracts import REGISTRY, Period
from .intelligence_snapshots import capture, sync_registry, _current_day
from .intelligence_finance import _financial_readings
from .intelligence_subscriptions import _subscription_intelligence, _subscription_stock
from .models import MetricSnapshot, MetricAggregationRun


def seed_finances(start, end):
    assert_test_database()
    seed_workspaces(start, end-start)
    now = timezone.now()
    for offset in range(start, end, 200):
        profiles = list(PhotographerProfile.objects.filter(user__email__in=[
            f"iw3-studio-{i}@example.invalid" for i in range(offset, min(end, offset+200))]).order_by("pk"))
        clients = Client.objects.bulk_create([Client(photographer=p, first_name="Synthetic") for p in profiles])
        invoices = ClientInvoice.objects.bulk_create([ClientInvoice(photographer=c.photographer, client=c,
            currency="USD" if i%2==0 else "EUR", total=Decimal("100"), amount_paid=Decimal("30"),
            status="partially_paid", due_date=timezone.localdate()+timedelta(days=i-2))
            for c in clients for i in range(5)], batch_size=1000)
        payments = InvoicePayment.objects.bulk_create([InvoicePayment(photographer_id=v.photographer_id,
            invoice=v, amount=Decimal("50"), paid_at=now-timedelta(hours=2)) for v in invoices], batch_size=1000)
        PaymentRefund.objects.bulk_create([PaymentRefund(photographer_id=v.photographer_id,
            payment=p, amount=Decimal("20"), refunded_at=now-timedelta(hours=1)) for v,p in zip(invoices,payments)], batch_size=1000)
        credits = InvoiceCredit.objects.bulk_create([InvoiceCredit(photographer_id=v.photographer_id, invoice=v,
            amount=20, original_amount=20, remaining_amount=10, status="draft") for v in invoices], batch_size=1000)
        CreditApplication.objects.bulk_create([CreditApplication(credit=c, amount=10, currency=v.currency)
            for v,c in zip(invoices,credits)], batch_size=1000)
        state = {"plan":"free","status":"active","interval":"free","provider":"none",
                 "cancel_at_period_end":False,"period_start":None,"period_end":None,"ended_at":None}
        SubscriptionLifecycleEvent.objects.bulk_create([SubscriptionLifecycleEvent(subscription_id=pk,
            source="provision", previous_state={}, current_state=state) for pk in
            Subscription.objects.filter(photographer__in=profiles).values_list("pk",flat=True)])


def seed_history(day, now, depth):
    defs = sync_registry()
    keys = set(PLATFORM_STOCK+PLATFORM_FLOW+PHOTO_STOCK+PHOTO_FLOW+RECONCILIATION)
    unavailable = {"subscription.mrr","subscription.arr","subscription.collections","subscription.paid_retention",
        "subscription.paid_churn","subscription.provider_health","finance_reconciliation.missing_invoice_email"}
    for offset in range(depth, 0, -1):
        start = day.start-timedelta(days=offset)
        end = start+timedelta(days=1)
        run = MetricAggregationRun.objects.create(requested_start=start, requested_end=end, status="partial", finished_at=now)
        rows = []
        for key in sorted(keys):
            missing = key in unavailable
            dims = ("USD","EUR") if REGISTRY[key].unit=="currency" and not missing else ("",)
            for dim in dims:
                rows.append(MetricSnapshot(definition=defs[key],run=run,dimension=dim,
                    period_start=start,period_end=end,calculated_at=end-timedelta(minutes=5),
                    value=None if missing else 10,status="unavailable" if missing else "measured"))
        MetricSnapshot.objects.bulk_create(rows,batch_size=500)


def refresh_fixture_statistics(stage):
    """Make newly inserted synthetic rows visible to the planner, test DB only."""
    assert_test_database()
    models = (Client, ClientSession, ClientInvoice, InvoicePayment, PaymentRefund,
              InvoiceCredit, CreditApplication, Subscription, SubscriptionLifecycleEvent,
              MetricSnapshot, MetricAggregationRun)
    tables = ", ".join(connection.ops.quote_name(m._meta.db_table) for m in models)
    started = perf_counter()
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE " + tables)
    print("IW9_STATS "+json.dumps({"stage":stage,"analyze_ms":round((perf_counter()-started)*1000,2),
        "tables":len(models)},sort_keys=True),flush=True)


def profile_summary(stage, scenario, probe, *, explain=False):
    """Actual execution timings; structural plan metrics only, no SQL or binds."""
    ranked = sorted((r for r in probe.rows if not r[2]), key=lambda r: r[3], reverse=True)
    def category(sql):
        lower = sql.lower()
        if "iw9_ledger_projection" in lower:
            return "set_based_finance"
        if "iw9_subscription_stock" in lower:
            return "set_based_subscription"
        if "clients_" in lower:
            return "financial_orm"
        if "billing_subscription" in lower:
            return "subscription_orm"
        if "internal_ops_metricsnapshot" in lower:
            return "snapshot_publication_or_read"
        return "other"
    groups = {}
    for sql, _, _, ms in probe.rows:
        entry = groups.setdefault(category(sql), {"queries": 0, "ms": 0})
        entry["queries"] += 1
        entry["ms"] += ms
    print("IW9_PROFILE "+json.dumps({"stage":stage,"scenario":scenario,
        "groups":{k:{"queries":v["queries"],"ms":round(v["ms"],2)} for k,v in groups.items()},
        "slowest":[{"category":category(sql),"ms":round(ms,2)} for sql,_,_,ms in ranked[:5]]},
        sort_keys=True),flush=True)
    if not explain:
        return
    # Normal acceptance captures only the ledger plan at its effective memory.
    # The expensive engine comparisons remain explicitly opt-in.
    # Savepoint rollback restores all diagnostic settings.
    compare_memory = os.getenv("IW9_PROFILE_MEMORY", "0") == "1"
    compare_jit = os.getenv("IW9_PROFILE_JIT", "0") == "1"
    full_diagnostics = compare_memory or compare_jit
    assert_test_database()
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('jit'), current_setting('work_mem'), "
                       "current_setting('jit_above_cost'), pg_jit_available(), "
                       "pg_size_bytes(current_setting('work_mem'))")
        jit, work_mem, jit_cost, jit_available, work_mem_bytes = cursor.fetchone()
    ledger_mb = getattr(settings, "IW9_LEDGER_WORK_MEM_MB", 16)
    effective_memory = f"{ledger_mb}MB" if work_mem_bytes < ledger_mb * 1024 * 1024 else work_mem
    print("IW9_ENGINE "+json.dumps({"jit":jit,"work_mem":work_mem,
        "jit_above_cost":jit_cost,"jit_available":jit_available,
        "ledger_work_mem_mb":getattr(settings,"IW9_LEDGER_WORK_MEM_MB",16)},sort_keys=True),flush=True)
    candidates = [(sql, params, ms) for sql, params, _, ms in ranked
                  if category(sql) in ("set_based_finance", "financial_orm", "set_based_subscription")
                  and sql.lstrip().upper().startswith(("SELECT", "WITH", "/* IW9_"))]
    if not full_diagnostics:
        candidates = ([row for row in candidates if category(row[0]) == "set_based_finance"]
                      or candidates)[:1]
    else:
        candidates = candidates[:3]
    for index, (sql, params, ms) in enumerate(candidates):
        if category(sql) == "set_based_finance":
            memory_modes = ("4MB", "16MB", "32MB", "64MB") if compare_memory else (effective_memory,)
            modes = [(jit, memory) for memory in memory_modes]
        else:
            modes = [(jit, work_mem)]
        if jit_available and compare_jit:
            modes += [("off" if jit == "on" else "on", memory) for _, memory in modes]
        outputs = {}
        for mode, memory in modes:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT set_config('jit', %s, true)", [mode])
                    cursor.execute("SELECT set_config('work_mem', %s, true)", [memory])
                    cursor.execute("EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON) "+sql, params)
                    plan = cursor.fetchone()[0]
                    elapsed = None
                    if full_diagnostics:
                        started = perf_counter()
                        cursor.execute(sql, params)
                        outputs[(mode, memory)] = sorted(cursor.fetchall(), key=repr)
                        elapsed = (perf_counter()-started)*1000
                transaction.set_rollback(True)
            if isinstance(plan, str):
                plan = json.loads(plan)
            root = plan[0]
            nodes = []
            def walk(node, path="0"):
                fields = ("Node Type","Relation Name","Index Name","Actual Rows","Actual Loops",
                    "Actual Startup Time","Actual Total Time","Plan Rows","Total Cost",
                    "Rows Removed by Filter","Shared Hit Blocks","Shared Read Blocks",
                    "Temp Read Blocks","Temp Written Blocks","Sort Method","Sort Space Used",
                    "Sort Space Type","Hash Batches","Original Hash Batches","Peak Memory Usage",
                    "Disk Usage","HashAgg Batches")
                nodes.append({"path":path, **{k:node[k] for k in fields if k in node}})
                for i, child in enumerate(node.get("Plans", [])):
                    walk(child, f"{path}.{i}")
            walk(root["Plan"])
            index_probes = [{"relation":node.get("Relation Name"),"index":node.get("Index Name"),
                "loops":node.get("Actual Loops",0),"shared_hits":node.get("Shared Hit Blocks",0)}
                for node in nodes if node.get("Relation Name") in ("clients_clientinvoice","clients_invoicepayment")
                and node.get("Index Name") and node.get("Actual Loops",0)>1]
            print("IW9_PLAN "+json.dumps({"stage":stage,"scenario":scenario,"category":category(sql),
                "query_rank":index+1,"jit_mode":mode,"work_mem":memory,"original_ms":round(ms,2),
                "execution_ms":root.get("Execution Time"),"planning_ms":root.get("Planning Time"),
                "direct_ms":round(elapsed,2) if elapsed is not None else None,"jit":root.get("JIT"),"settings":root.get("Settings",{}),
                "temp_read_blocks":root["Plan"].get("Temp Read Blocks",0),
                "temp_written_blocks":root["Plan"].get("Temp Written Blocks",0),
                "repeated_parent_index_probes":index_probes,"nodes":nodes},sort_keys=True),flush=True)
        if len(outputs)>1:
            baseline = next(iter(outputs.values()))
            if any(rows != baseline for rows in outputs.values()):
                raise AssertionError("Execution setting comparison changed financial query results")
            print("IW9_ENGINE_PARITY "+json.dumps({"query_rank":index+1,"equal":True,
                "settings_compared":len(outputs)},sort_keys=True),flush=True)


class FinancialScaleAcceptance(TestCase):
    def test_moderate_and_enterprise_financial_operations(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        admin = get_user_model().objects.create_superuser(email="iw9d-scale@example.invalid",password="test")
        now = timezone.now()
        day = _current_day(now)
        period = Period(day.start-timedelta(days=1), day.start)
        strict = os.getenv("IW9_STRICT_LATENCY")=="1"
        previous=0
        for stage, workspaces, history_depth in (("moderate",1000,90),("enterprise",10000,400)):
            with self.subTest(stage=stage):
                seed_finances(previous,workspaces)
                previous=workspaces
                MetricSnapshot.objects.all().delete()
                seed_history(day, now, history_depth)
                if stage == "enterprise" and os.getenv("IW9_PROFILE_STATS", "0") == "1":
                    # One direct pre/post statistics comparison; identical time
                    # bounds and financial output. Neither run is a strict sample.
                    frozen = timezone.now()
                    with patch("apps.internal_ops.financial_operations.timezone.now",return_value=frozen):
                        started = perf_counter()
                        before = financial_report(admin,"30")
                        before_ms = (perf_counter()-started)*1000
                        refresh_fixture_statistics(stage)
                        started = perf_counter()
                        after = financial_report(admin,"30")
                        after_ms = (perf_counter()-started)*1000
                    self.assertEqual(before,after)
                    print("IW9_STATS "+json.dumps({"stage":stage,"before_ms":round(before_ms,2),
                        "after_ms":round(after_ms,2),"equal":True},sort_keys=True),flush=True)
                else:
                    refresh_fixture_statistics(stage)
                # The expensive IW9.13.1 reference profile is already recorded.
                # Opt in only when re-establishing a baseline on a new environment.
                if stage == "enterprise" and os.getenv("IW9_PROFILE_REFERENCE","0") == "1":
                    reference_probe = RequestSQL()
                    with connection.execute_wrapper(reference_probe), patch(
                            "apps.internal_ops.financial_operations.reconciliation_projection",
                            side_effect=lambda *a, **kw: reconciliation_projection(*a, **kw, reference=True)):
                        reference = financial_report(admin,"30")
                    profile_summary(stage,"reference_live_report",reference_probe,
                        explain=os.getenv("IW9_EXPLAIN_ANALYZE","1")=="1")
                    optimized = financial_report(admin,"30")
                    for key in ("valid","currencies","exceptions","overdue_count","upcoming_count","undated_count",
                                "failed_payments","pending_payments","failed_refunds","pending_refunds"):
                        self.assertEqual(reference[key],optimized[key],key)
                    subscription_probe = RequestSQL()
                    with connection.execute_wrapper(subscription_probe):
                        reference_subscription = _subscription_stock(reference=True)
                    profile_summary(stage,"reference_subscription_stock",subscription_probe,
                        explain=os.getenv("IW9_EXPLAIN_ANALYZE","1")=="1")
                    self.assertEqual(reference_subscription,_subscription_stock())
                capture_probe = RequestSQL()
                started=perf_counter()
                with connection.execute_wrapper(capture_probe):
                    run=capture(admin,period)
                capture_ms=(perf_counter()-started)*1000
                profile_summary(stage,"snapshot_capture",capture_probe)
                latency_failures = []
                if strict and stage == "enterprise" and capture_ms >= 15000:
                    latency_failures.append(f"snapshot capture {capture_ms:.2f} ms >= 15000 ms")
                self.assertEqual(run.status,"partial")
                print("IW9_SCALE "+json.dumps({"stage":stage,"workspaces":workspaces,
                    "invoices":ClientInvoice.objects.count(),"payments":InvoicePayment.objects.count(),
                    "refunds":PaymentRefund.objects.count(),"applications":CreditApplication.objects.count(),
                    "snapshot_rows":MetricSnapshot.objects.count(),"capture_ms":round(capture_ms,2)},sort_keys=True),flush=True)
                scenarios=(
                    ("platform_history", lambda:history_report(admin,"platform","90"),5,1500),
                    ("photographer_history",lambda:history_report(admin,"photographer","90","USD"),5,1500),
                    ("live_financial_report",lambda:financial_report(admin,"30"),12,2000),
                )
                for name, call, budget, latency in scenarios:
                    probe=RequestSQL()
                    with connection.execute_wrapper(probe):
                        result=call()
                    self.assertLessEqual(len(probe.rows),budget)
                    if name=="live_financial_report":
                        profile_summary(stage,name,probe,explain=stage=="enterprise" and os.getenv("IW9_EXPLAIN_ANALYZE","1")=="1")
                    if name=="live_financial_report":
                        self.assertTrue(result["valid"],result["exceptions"])
                        self.assertEqual(sum(r["issued"] for r in result["currencies"]),workspaces*5)
                        by_code = {r["currency"]: r for r in result["currencies"]}
                        self.assertEqual(by_code["USD"]["outstanding"], Decimal(workspaces*3*60))
                        self.assertEqual(by_code["EUR"]["outstanding"], Decimal(workspaces*2*60))
                        for code, per_workspace in (("USD",3),("EUR",2)):
                            row = by_code[code]
                            count = workspaces * per_workspace
                            self.assertEqual(row["received"], Decimal(count*50))
                            self.assertEqual(row["refunded"], Decimal(count*20))
                            self.assertEqual(row["applied"], Decimal(count*10))
                            self.assertEqual(row["net_cash"], Decimal(count*30))
                            for field in ("payment_count","refund_count","application_count"):
                                self.assertEqual(row[field],count,field)
                            self.assertEqual(row["outstanding"],row["overdue"]+row["upcoming"]+row["undated"])
                    else:
                        self.assertTrue(result["has_observations"])
                        self.assertEqual(len(result["daily"]),90)
                        self.assertEqual(sum("internal_ops_metricsnapshot" in row[0].lower() for row in probe.rows),1)
                    samples=[]
                    for _ in range(5):
                        started=perf_counter()
                        call()
                        samples.append((perf_counter()-started)*1000)
                    record={"stage":stage,"scenario":name,"queries":len(probe.rows),"samples":len(samples),
                        "mean_ms":round(mean(samples),2),"p95_ms":round(percentile95(samples),2),"target_ms":latency}
                    print("IW9_BENCH "+json.dumps(record,sort_keys=True),flush=True)
                    if strict and record["p95_ms"] >= latency:
                        latency_failures.append(f"{name}: {record['p95_ms']} ms >= {latency} ms")
                self.assertFalse(latency_failures, latency_failures)
