"""Explicit local PostgreSQL scoped and concurrent customer baseline."""
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from statistics import mean, median
from threading import Barrier
from time import perf_counter

from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.galleries.models import Gallery
from .models import Department, EmployeeProfile, InternalRole, InternalAuditEvent, SupportTicket
from .iw3_fixtures import assert_test_database, seed_clients, seed_workspaces, seed_audits
from .iw6_baseline_acceptance import CustomerSQL, emit, percentile


def seed_population():
    assert_test_database()
    if connection.vendor != "postgresql":
        raise RuntimeError("IW6 concurrency requires local PostgreSQL")
    mode = os.getenv("IW6_SCALE", "moderate")
    if mode not in ("moderate", "enterprise"):
        raise ValueError("IW6_SCALE must be moderate or enterprise")
    customers, studios, audits = (100000, 10000, 1000000) if mode == "enterprise" else (10000, 1000, 100000)
    seed_workspaces(0, studios)
    seed_clients(customers - studios)
    seed_audits(audits)
    owner = User.objects.get(email="iw3-studio-0@example.invalid")
    target = User.objects.get(email="iw3-client-0@example.invalid")
    Gallery.objects.bulk_create([
        Gallery(photographer=owner.photographer_profile, name="Synthetic heavy gallery",
                slug=f"iw6b-heavy-{i}", storage_used=4096)
        for i in range(5000)], batch_size=500)
    InternalAuditEvent.objects.bulk_create([
        InternalAuditEvent(category="customer", action="internal.customer.view",
                           target_type="accounts.User", target_id=str(owner.pk), summary="Synthetic event")
        for _ in range(5000)], batch_size=1000)
    staff = {}
    for label, code in (("support", "customer-support"), ("executive", "executive"),
                        ("finance", "finance"), ("engineering", "engineering"),
                        ("ai", "ai-operations"), ("marketing", "marketing"),
                        ("suspended", "customer-support")):
        dept, _ = Department.objects.get_or_create(code=code, defaults={"name": code})
        role = InternalRole.objects.create(name=f"IW6B {label}", code=f"iw6b-{label}", department=dept)
        user = User.objects.create_user(email=f"iw6b-{label}@example.invalid", password="test",
                                       account_status=User.AccountStatus.ACTIVE, email_verified=True)
        staff[label] = EmployeeProfile.objects.create(
            user=user, employee_id=f"IW6B-{label}", department=dept, role=role,
            status=EmployeeProfile.Status.SUSPENDED if label == "suspended" else EmployeeProfile.Status.ACTIVE)
    SupportTicket.objects.bulk_create([
        SupportTicket(requester=owner, category="other", subject="Synthetic assigned case",
                      description="Synthetic", queue=staff["executive"].department,
                      assignee=staff["executive"] if i < 5 else None)
        for i in range(500)], batch_size=500)
    emit("SCALE", suite="scoped_concurrent", mode=mode, customers=customers, workspaces=studios,
         global_audits=audits, extra_owner_audits=5000, extra_owner_galleries=5000, tickets=500)
    return owner, target, staff


def detail(user):
    return reverse("internal_ops:customer_detail", args=[user.pk])


def audit_rows():
    return InternalAuditEvent.objects.filter(category="customer", action="internal.customer.view",
                                             target_type="accounts.User")


def timed_get(client, url, params):
    probe = CustomerSQL()
    started = perf_counter()
    with connection.execute_wrapper(probe):
        response = client.get(url, params)
    return response, (perf_counter()-started)*1000, len(probe.rows)


class ScopedEmployeeAcceptance(TestCase):
    def test_current_role_boundaries(self):
        owner, target, staff = seed_population()
        admin = User.objects.create_superuser(email="iw6b-admin@example.invalid", password="test")
        actors = {"superuser": admin, "ordinary": target, **{k: p.user for k,p in staff.items()}}
        allowed = {"superuser", "executive", "support"}
        directory = reverse("internal_ops:customers")
        samples = int(os.getenv("IW6_SCOPED_SAMPLES", "10"))
        self.assertTrue(5 <= samples <= 30)
        for label, user in actors.items():
            self.client.force_login(user)
            expected = 200 if label in allowed else 403
            before = audit_rows().count()
            for route, url, params in (
                ("directory", directory, {}),
                ("email_search", directory, {"q": target.email}),
                ("type_filter", directory, {"type": "photographer"}),
                ("client_detail", detail(target), {}),
                ("photographer_detail", detail(owner), {}),
            ):
                times, counts = [], []
                for _ in range(samples if expected == 200 else 1):
                    response, elapsed, queries = timed_get(self.client, url, params)
                    self.assertEqual(response.status_code, expected, (label, route))
                    self.assertGreater(queries, 0)
                    if expected == 200 and route.endswith("detail"):
                        self.assertEqual(response.context["show_customer_private"], label != "support")
                        self.assertContains(response, owner.email if route == "photographer_detail" else target.email)
                        if route == "photographer_detail":
                            self.assertEqual(response.context["open_ticket_count"], 5 if label == "executive" else 500)
                            self.assertEqual(len(response.context["support_tickets"]), 5 if label == "executive" else 8)
                        self.assertLessEqual(len(response.context["recent_customer_activity"]), 10)
                    elif expected == 200:
                        self.assertLessEqual(len(response.context["customer_rows"]), 50)
                        if route == "email_search":
                            self.assertEqual([row["user"].pk for row in response.context["customer_rows"]], [target.pk])
                    times.append(elapsed)
                    counts.append(queries)
                budget = 15 if route.endswith("detail") else 10
                emit("SCOPED", actor=label, route=route, status=expected, samples=len(times),
                     mean_ms=round(mean(times),3), p95_ms=round(percentile(times,.95),3),
                     queries_max=max(counts), target_met=(mean(times)<=250 and percentile(times,.95)<=400 and max(counts)<=budget) if expected==200 else None)
            self.assertEqual(audit_rows().count()-before, 2*samples if label in allowed else 0, label)
            self.client.logout()
        for label, modules in {
            "finance": ("billing_operations", "ai_operations"),
            "engineering": ("storage_operations",),
            "ai": ("ai_operations", "storage_operations"),
        }.items():
            self.client.force_login(actors[label])
            for module in modules:
                response = self.client.get(reverse("internal_ops:"+module))
                self.assertEqual(response.status_code, 200, (label,module))
                self.assertNotContains(response, owner.email)
            self.client.logout()


class ConcurrentCustomerAcceptance(TransactionTestCase):
    def test_committed_mixed_requests(self):
        owner, target, staff = seed_population()
        levels = (1, 5, 10, 20)
        rounds = int(os.getenv("IW6_CONCURRENT_ROUNDS", "5"))
        self.assertTrue(2 <= rounds <= 20)
        directory = reverse("internal_ops:customers")
        workload = (
            ("directory", directory, {}),
            ("email_search", directory, {"q": target.email}),
            ("photographer_filter", directory, {"type": "photographer"}),
            ("client_detail", detail(target), {}),
            ("photographer_detail", detail(owner), {}),
        )
        # Sessions are created before measuring; never share a Client between threads.
        for workers in levels:
            barrier = Barrier(workers+1, timeout=120)
            clients = []
            expected = Counter()
            for i in range(workers):
                profile = staff["support" if i%2==0 else "executive"]
                client = Client(raise_request_exception=False)
                client.force_login(profile.user)
                clients.append((client, profile.pk))
                for _ in range(rounds):
                    expected[(profile.pk, str(target.pk))] += 1
                    expected[(profile.pk, str(owner.pk))] += 1
            def counts():
                from django.db.models import Count
                return Counter({(row["actor_id"], row["target_id"]): row["n"]
                                for row in audit_rows().filter(target_id__in=(str(target.pk),str(owner.pk)))
                                .order_by().values("actor_id","target_id").annotate(n=Count("pk"))})
            before = counts()
            def run_worker(client):
                try:
                    assert_test_database()
                    barrier.wait()
                    records = []
                    for _ in range(rounds):
                        for route,url,params in workload:
                            response, elapsed, queries = timed_get(client,url,params)
                            records.append((route,response.status_code,elapsed,queries))
                    return records
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(run_worker, client) for client,_ in clients]
                started = perf_counter()
                barrier.wait()
                records = [record for future in futures for record in future.result() ]
                duration = perf_counter()-started
            actual = counts()
            delta = {key: actual[key]-before[key] for key in actual.keys() | before.keys()
                     if actual[key]!=before[key]}
            errors = sum(status!=200 for _,status,_,_ in records)
            all_times = [ms for _,_,ms,_ in records]
            emit("CONCURRENCY", workers=workers, rounds=rounds, requests=len(records),
                 errors=errors, error_rate=errors/len(records), throughput_rps=round(len(records)/duration,3),
                 mean_ms=round(mean(all_times),3), median_ms=round(median(all_times),3),
                 p95_ms=round(percentile(all_times,.95),3), max_ms=round(max(all_times),3),
                 queries_max=max(q for _,_,_,q in records), expected_audits=sum(expected.values()),
                 actual_audits=sum(delta.values()), audit_integrity=delta==dict(expected))
            for route,_,_ in workload:
                selected = [(ms,q,status) for name,status,ms,q in records if name==route]
                times = [ms for ms,_,_ in selected]
                emit("CONCURRENT_ROUTE", workers=workers, route=route, samples=len(times),
                     mean_ms=round(mean(times),3), p95_ms=round(percentile(times,.95),3),
                     max_ms=round(max(times),3), queries_max=max(q for _,q,_ in selected),
                     errors=sum(status!=200 for _,_,status in selected))
            self.assertEqual(len(records),workers*rounds*len(workload))
            self.assertEqual(errors,0)
            self.assertTrue(all(q>0 for _,_,_,q in records))
            self.assertEqual(delta,dict(expected))
