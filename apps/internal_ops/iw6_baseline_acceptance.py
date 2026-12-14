"""Explicit, synthetic local PostgreSQL baseline; not a production benchmark."""
import json
import math
import os
from statistics import mean, median
from time import perf_counter

from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, ClientProfile, PhotographerProfile
from apps.galleries.models import Gallery
from apps.dashboard.models import StudioMembership
from .models import InternalAuditEvent, SupportTicket
from .iw3_fixtures import assert_test_database, seed_clients, seed_workspaces, seed_audits
from .iw5_scale_acceptance import RequestSQL


def emit(kind, **record):
    print("IW6_" + kind + " " + json.dumps(record, sort_keys=True), flush=True)


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


class CustomerSQL(RequestSQL):
    def group(self, sql):
        s = sql.lower()
        if "internal_ops_internalauditevent" in s:
            return super().group(sql)
        if "internal_ops_supportticket" in s:
            return "support"
        if "galleries_gallery" in s:
            return "gallery"
        if "billing_aiusage" in s:
            return "ai_usage"
        if "accounts_user" in s:
            return "customer_counts" if "count(" in s else "identity"
        return "other"

    def safe_plans(self, *, candidate_only=False):
        assert_test_database()
        seen = set()
        for sql, params, many, _ in self.rows:
            if many or not sql.lstrip().upper().startswith(("SELECT", "WITH")) or sql in seen:
                continue
            if candidate_only and not ("directory_branch_" in sql or "directory_probe" in sql):
                continue
            seen.add(sql)
            group = self.group(sql)
            with connection.cursor() as cursor:
                cursor.execute("EXPLAIN (ANALYZE, BUFFERS, SETTINGS, FORMAT JSON) " + sql, params)
                raw = cursor.fetchone()[0]
            root = (json.loads(raw) if isinstance(raw, str) else raw)[0]
            nodes = []
            def walk(node):
                nodes.append({k: node[k] for k in (
                    "Node Type", "Relation Name", "Index Name", "Actual Rows",
                    "Actual Loops", "Rows Removed by Filter", "Shared Hit Blocks",
                    "Shared Read Blocks", "Startup Cost", "Total Cost", "Plan Rows",
                    "Actual Startup Time", "Actual Total Time", "Workers Planned",
                    "Workers Launched", "Temp Read Blocks", "Temp Written Blocks",
                    "Sort Method", "Sort Space Used", "Sort Space Type",
                    "Hash Batches", "Peak Memory Usage", "Heap Fetches") if k in node})
                for child in node.get("Plans", []):
                    walk(child)
            walk(root["Plan"])
            jit = root.get("JIT", {})
            timing = jit.get("Timing", {})
            yield dict(group=group, nodes=nodes, execution_ms=root.get("Execution Time"),
                       planning_ms=root.get("Planning Time"),
                       jit_functions=jit.get("Functions", 0),
                       jit_timing_ms={key: timing[key] for key in
                                      ("Generation", "Inlining", "Optimization", "Emission", "Total")
                                      if key in timing},
                       planner_settings={key: value for key, value in root.get("Settings", {}).items()
                                         if key in ("jit", "jit_above_cost", "jit_inline_above_cost",
                                                    "jit_optimize_above_cost", "max_parallel_workers_per_gather",
                                                    "parallel_setup_cost", "parallel_tuple_cost", "work_mem")})


class CustomerBaselineAcceptance(TestCase):
    def test_customer_baseline(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        mode = os.getenv("IW6_SCALE", "moderate")
        self.assertIn(mode, ("moderate", "enterprise", "extended"))
        customers, workspaces, audits = {
            "moderate": (10000, 1000, 100000),
            "enterprise": (100000, 10000, 1000000),
            "extended": (1000000, 100000, 10000000),
        }[mode]
        samples = int(os.getenv("IW6_SAMPLES", "30"))
        self.assertTrue(10 <= samples <= 100)
        admin = User.objects.create_superuser(email="iw6-baseline@example.invalid", password="test")
        self.client.force_login(admin)
        seed_workspaces(0, 10)
        seed_clients(100)
        owner = User.objects.get(email="iw3-studio-0@example.invalid")
        dual = User.objects.get(email="iw3-studio-1@example.invalid")
        client = User.objects.get(email="iw3-client-0@example.invalid")
        ClientProfile.objects.create(user=dual)
        User.objects.filter(pk=client.pk).update(first_name="BaselineNeedle")
        User.objects.filter(email="iw3-client-1@example.invalid").update(account_status=User.AccountStatus.RESTRICTED)
        member = User.objects.create(email="iw6-member@example.invalid", password="!",
                                     account_status=User.AccountStatus.ACTIVE, email_verified=True)
        studio = PhotographerProfile.objects.get(user=owner)
        StudioMembership.objects.create(studio=studio, user=member, status=StudioMembership.Status.ACTIVE)
        seed_audits(100)
        directory = reverse("internal_ops:customers")
        detail = lambda user: reverse("internal_ops:customer_detail", args=[user.pk])

        def check_response(response, kind):
            self.assertEqual(response.status_code, 200)
            if kind == "list":
                self.assertLessEqual(len(response.context["customer_rows"]), 50)
            else:
                self.assertLessEqual(len(response.context["support_tickets"]), 8)
                self.assertLessEqual(len(response.context["recent_customer_activity"]), 10)

        def measure(stage):
            first = self.client.get(directory)
            check_response(first, "list")
            next_url = first.context["navigation"]["next_url"]
            self.assertTrue(next_url)
            seen = {r["user"].pk for r in first.context["customer_rows"]}
            depth = 1
            while next_url and depth < (20 if stage == "large" else 2):
                page = self.client.get(directory + next_url)
                check_response(page, "list")
                ids = {r["user"].pk for r in page.context["customer_rows"]}
                self.assertFalse(ids & seen)
                seen.update(ids)
                depth += 1
                if depth == (20 if stage == "large" else 2):
                    break
                next_url = page.context["navigation"]["next_url"]
            scenarios = [
                ("directory", directory, {}, "list"),
                ("email_search", directory, {"q": client.email}, "list"),
                ("name_search", directory, {"q": "BaselineNeedle"}, "list"),
                ("business_search", directory, {"q": "Synthetic studio"}, "list"),
                ("type_filter", directory, {"type": "photographer"}, "list"),
                ("status_filter", directory, {"status": "restricted"}, "list"),
                ("cursor_page", directory + next_url, {}, "list"),
                ("client_detail", detail(client), {}, "detail"),
                ("photographer_detail", detail(owner), {}, "detail"),
                ("dual_detail", detail(dual), {}, "detail"),
            ]
            for label, url, params, kind in scenarios:
                def request():
                    probe = CustomerSQL()
                    start = perf_counter()
                    with connection.execute_wrapper(probe):
                        response = self.client.get(url, params) if params else self.client.get(url)
                    elapsed = (perf_counter() - start) * 1000
                    check_response(response, kind)
                    self.assertGreater(len(probe.rows), 0)
                    return response, probe, elapsed
                response, probe, first_ms = request()
                emit("PROFILE", stage=stage, route=label, first_ms=round(first_ms, 3),
                     groups=probe.report(), cursor_depth=depth if label == "cursor_page" else None)
                times, counts = [], []
                for _ in range(samples):
                    response, measured, elapsed = request()
                    times.append(elapsed)
                    counts.append(len(measured.rows))
                query_budget = 10 if kind == "list" else 15
                emit("BENCH", stage=stage, route=label, samples=samples,
                     mean_ms=round(mean(times), 3), median_ms=round(median(times), 3),
                     p95_ms=round(percentile(times, .95), 3), p99_ms=round(percentile(times, .99), 3),
                     queries_min=min(counts), queries_max=max(counts), response_bytes=len(response.content),
                     target_mean_ms=250, target_p95_ms=400, target_queries=query_budget,
                     target_met=mean(times)<=250 and percentile(times,.95)<=400 and max(counts)<=query_budget)
                if stage == "large" and os.getenv("IW6_EXPLAIN") == "1":
                    for plan in probe.safe_plans():
                        emit("PLAN", stage=stage, route=label, **plan)

        emit("BASELINE", mode=mode, backend=connection.vendor, samples=samples,
             timing="Django test client, warmed connection; first measured request is not cold database",
             actor="superuser", concurrency="not measured")
        from .customer_command import refresh_customer_command
        refresh_customer_command()  # Current directory reads snapshot totals.
        measure("small")
        seed_workspaces(10, workspaces - 10)
        # Existing customer definition excludes the member-only account.
        # seed_clients uses deterministic keys, so extend with separate prefix.
        for start in range(0, customers - workspaces - 100, 1000):
            users = User.objects.bulk_create([
                User(email=f"iw6-extra-{i}@example.invalid", password="!",
                     account_status=User.AccountStatus.ACTIVE, email_verified=True)
                for i in range(start, min(start+1000, customers-workspaces-100))
            ], batch_size=1000)
            ClientProfile.objects.bulk_create([ClientProfile(user=u) for u in users], batch_size=1000)
        seed_audits(audits - 100, start=100)
        Gallery.objects.bulk_create([
            Gallery(photographer=studio, name="Synthetic heavy gallery", slug=f"iw6-heavy-{i}", storage_used=4096)
            for i in range(5000)], batch_size=500)
        SupportTicket.objects.bulk_create([
            SupportTicket(requester=owner, category=SupportTicket.Category.OTHER, subject="Synthetic case",
                          description="Synthetic baseline", status=SupportTicket.Status.OPEN)
            for _ in range(500)], batch_size=500)
        InternalAuditEvent.objects.bulk_create([
            InternalAuditEvent(category=InternalAuditEvent.Category.CUSTOMER, action="internal.customer.view",
                               target_type="accounts.User", target_id=str(owner.pk), summary="Synthetic event")
            for _ in range(5000)], batch_size=500)
        refresh_customer_command()
        self.assertEqual(self.client.get(directory).context["customer_count"], customers)
        self.assertEqual(self.client.get(detail(member)).status_code, 404)
        emit("SCALE", mode=mode, customers=customers, workspaces=workspaces,
             seeded_global_audits=audits, extra_owner_audits=5000, extra_owner_galleries=5000,
             owner_tickets=500, dual_profiles=1, membership_only=1)
        measure("large")
