"""IW12 small-population HTTP baseline, compatible with the pinned IW11 commit."""
import hashlib
import json
import math
from statistics import median
from time import perf_counter

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PhotographerProfile
from apps.automation.models import AutomationJob, AutomationAttempt
from apps.notifications.models import EmailDelivery, EmailAttempt, BrevoEmailEvent
from .iw3_fixtures import assert_test_database


def key(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


class AutomationBaselineAcceptance(TestCase):
    def test_authenticated_operations_get(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        User = get_user_model()
        admin = User.objects.create_superuser(email="iw12-baseline@example.invalid", password="test-pass",
            account_status=User.AccountStatus.ACTIVE, email_verified=True)
        user = User.objects.create_user(email="iw12-benchmark-owner@example.invalid", password="test-pass",
            primary_role=User.PrimaryRole.PHOTOGRAPHER, account_status=User.AccountStatus.ACTIVE, email_verified=True)
        owner = PhotographerProfile.objects.create(user=user, slug="iw12-benchmark-owner")
        self.client.force_login(admin)
        for size in (0, 1000):
            if size:
                now = timezone.now()
                jobs = AutomationJob.objects.bulk_create([AutomationJob(photographer=owner, kind="synthetic",
                    event_key=f"synthetic:{i}", target_id=i+1, status="succeeded", attempts=1, finished_at=now)
                    for i in range(size)], batch_size=250)
                AutomationAttempt.objects.bulk_create([AutomationAttempt(job=j, number=1, started_at=now,
                    finished_at=now, outcome="succeeded") for j in jobs], batch_size=250)
                deliveries = EmailDelivery.objects.bulk_create([EmailDelivery(idempotency_key=key(i), event_key=f"synthetic:{i}",
                    subject="Synthetic", plain_body="", recipients=["synthetic@example.invalid"], status="sent",
                    attempt_count=1, sent_at=now) for i in range(size)], batch_size=250)
                EmailAttempt.objects.bulk_create([EmailAttempt(delivery=d, number=1, transport="brevo",
                    started_at=now, finished_at=now, outcome="sent", provider_message_id=f"synthetic-{d.pk}")
                    for d in deliveries], batch_size=250)
                BrevoEmailEvent.objects.bulk_create([BrevoEmailEvent(delivery=d, fingerprint=key(f"event-{d.pk}"),
                    event="delivered", provider_message_id=f"synthetic-{d.pk}", recipient_hash=key("synthetic@example.invalid"),
                    occurred_at=int(now.timestamp()*1000)) for d in deliveries], batch_size=250)
            for route in ("automation_center", "email_operations", "email_exceptions"):
                url = reverse("internal_ops:"+route)
                for _ in range(3):
                    self.assertEqual(self.client.get(url).status_code, 200)
                times, counts = [], []
                for _ in range(20):
                    start = perf_counter()
                    with CaptureQueriesContext(connection) as queries:
                        response = self.client.get(url)
                    times.append((perf_counter()-start)*1000)
                    counts.append(len(queries))
                    self.assertEqual(response.status_code, 200)
                print("IW12_BASELINE "+json.dumps({"route":route, "population_per_domain":size,
                    "samples":len(times), "p50_ms":round(median(times),2),
                    "p95_ms":round(sorted(times)[math.ceil(len(times)*.95)-1],2),
                    "min_queries":min(counts), "max_queries":max(counts), "database":connection.vendor}), flush=True)
