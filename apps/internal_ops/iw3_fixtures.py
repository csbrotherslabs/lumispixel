"""Synthetic rows for local test databases only; never seed a running service."""
import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.conf import settings
from django.db import connection
from django.utils import timezone
from apps.accounts.models import ClientProfile, PhotographerProfile
from apps.billing.models import AIUsageAccount, AIUsagePeriod, Plan, Subscription
from apps.galleries.models import Gallery
from .models import InternalAuditEvent

User = get_user_model()


def assert_test_database():
    db = connection.settings_dict
    local_pg = (connection.vendor == "postgresql" and db.get("HOST") in ("127.0.0.1", "localhost", "::1")
                and str(db["NAME"]).startswith("test_"))
    local_sqlite = connection.vendor == "sqlite" and ("mode=memory" in str(db["NAME"]) or str(db["NAME"]) == ":memory:")
    # LiveServerTestCase wraps settings to modify ALLOWED_HOSTS. Django's
    # UserSettingsHolder exposes SETTINGS_MODULE=None in that context.
    # The dedicated settings marker and actual connection checks remain mandatory.
    module = settings.SETTINGS_MODULE or os.environ.get("DJANGO_SETTINGS_MODULE")
    if (module != "config.settings_test"
            or getattr(settings, "LUMISPIXEL_ISOLATED_TEST_SETTINGS", False) is not True
            or not (local_pg or local_sqlite)):
        raise RuntimeError("IW3 fixtures require an isolated local Django test database.")


def seed_workspaces(start, count):
    assert_test_database()
    plan = Plan.objects.get(code="free")
    now = timezone.now()
    for offset in range(start, start + count, 500):
        end = min(start + count, offset + 500)
        users = User.objects.bulk_create([
            User(email=f"iw3-studio-{i}@example.invalid", password="!", email_verified=True,
                 account_status=User.AccountStatus.ACTIVE, primary_role=User.PrimaryRole.PHOTOGRAPHER)
            for i in range(offset, end)], batch_size=500)
        profiles = PhotographerProfile.objects.bulk_create([
            PhotographerProfile(user=user, slug=f"iw3-studio-{i}", business_name=f"Synthetic studio {i}")
            for i, user in zip(range(offset, end), users)], batch_size=500)
        Subscription.objects.bulk_create([Subscription(photographer=p, plan=plan) for p in profiles], batch_size=500)
        accounts = AIUsageAccount.objects.bulk_create([
            AIUsageAccount(photographer=p, purchased_balance=100) for p in profiles], batch_size=500)
        AIUsagePeriod.objects.bulk_create([AIUsagePeriod(account=account, starts_at=now-timedelta(days=1),
            ends_at=now+timedelta(days=29), included_allowance=500, included_consumed=20,
            included_reserved=5, purchased_reserved=10, plan_code_snapshot=plan.code)
            for account in accounts], batch_size=500)
        Gallery.objects.bulk_create([Gallery(photographer=p, name="Synthetic gallery",
            slug="synthetic-gallery", storage_used=2048) for p in profiles], batch_size=500)


def seed_clients(count):
    assert_test_database()
    for start in range(0, count, 1000):
        users = User.objects.bulk_create([User(email=f"iw3-client-{i}@example.invalid",
            password="!", account_status=User.AccountStatus.ACTIVE, email_verified=True)
            for i in range(start, min(start+1000, count))], batch_size=1000)
        ClientProfile.objects.bulk_create([ClientProfile(user=user) for user in users], batch_size=1000)


def seed_audits(count, start=0):
    assert_test_database()
    for offset in range(start, start+count, 2000):
        InternalAuditEvent.objects.bulk_create([InternalAuditEvent(
            category=InternalAuditEvent.Category.CUSTOMER, action="internal.customer.view",
            target_type="accounts.User", target_id=f"iw3-synthetic-{i}", summary="Synthetic event")
            for i in range(offset, min(start+count, offset+2000))], batch_size=2000)
