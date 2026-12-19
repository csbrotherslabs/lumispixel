"""Explicit real logical dump/restore of a disposable synthetic PostgreSQL test DB.

Requires pg_dump and pg_restore compatible with the local server on PATH.
Never accepts an arbitrary source/target/URL or uses --clean / --create.
"""
import json
import shutil
import subprocess
import sys
from contextlib import closing
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from django.conf import settings
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from apps.accounts.models import PhotographerProfile, User
from apps.automation import services
from apps.automation.models import AutomationAttempt, AutomationJob
from apps.billing.models import Plan
from apps.clients.models import Client, ClientInvoice, InvoicePayment
from apps.galleries.models import Gallery, GalleryInvitation, GalleryPhoto
from apps.notifications.models import EmailAttempt, EmailDelivery
from .intelligence_contracts import Period
from .intelligence_snapshots import _current_day
from .iw3_fixtures import assert_test_database, seed_workspaces
from .iw17_restore_tools import Endpoint, child_environment, new_target
from .models import ApprovalRequest, InternalAuditEvent
from .reporting.execution import execute
from .reporting.models import ReportRequest, ReportRun, ReportArtifact
from .reporting.services import request_report

# Run the real verifier in a separate process with an explicitly isolated
# default connection; no mutation of the test runner's connection registry.
VERIFY = """
import os
import dotenv
dotenv.load_dotenv = lambda *a, **k: False
import django
django.setup()
from django.core.management import call_command
from django.db import connection
from apps.internal_ops.iw3_fixtures import assert_test_database
assert_test_database()
if connection.vendor != "postgresql":
    raise RuntimeError("PostgreSQL required.")
with connection.cursor() as cursor:
    cursor.execute("SELECT current_database(), host(inet_server_addr()), inet_server_port()")
    name, host, port = cursor.fetchone()
if (name, host, port) != (os.environ["TEST_DB_NAME"], os.environ["TEST_DB_HOST"], int(os.environ["TEST_DB_PORT"])):
    raise RuntimeError("Unexpected restore target.")
call_command("verify_database_restore")
call_command("check")
"""

# Deliberately select only synthetic business fields, without exposing data in
# assertions, stdout or artifacts. Source and target both contain test data.
PROJECTIONS = {
    "studios": "SELECT id, user_id, slug FROM accounts_photographerprofile ORDER BY id",
    "clients": "SELECT id, photographer_id FROM clients_client ORDER BY id",
    "galleries": "SELECT id, photographer_id, slug FROM galleries_gallery ORDER BY id",
    "photos": "SELECT id, gallery_id, photographer_id, file, file_size FROM galleries_galleryphoto ORDER BY id",
    "invitations": "SELECT id, gallery_id, status FROM galleries_galleryinvitation ORDER BY id",
    "invoices": "SELECT id, photographer_id, client_id, total, currency, status FROM clients_clientinvoice ORDER BY id",
    "payments": "SELECT id, photographer_id, invoice_id, amount, status FROM clients_invoicepayment ORDER BY id",
    "jobs": f"SELECT id, photographer_id, status, attempts, error_code FROM {AutomationJob._meta.db_table} ORDER BY id",
    "job_attempts": f"SELECT id, job_id, number, outcome FROM {AutomationAttempt._meta.db_table} ORDER BY id",
    "email": f"SELECT id, status, attempt_count, failure_kind FROM {EmailDelivery._meta.db_table} ORDER BY id",
    "email_attempts": f"SELECT id, delivery_id, number, outcome FROM {EmailAttempt._meta.db_table} ORDER BY id",
    "approvals": f"SELECT id, requester_user_id, kind, status FROM {ApprovalRequest._meta.db_table} ORDER BY id",
    "reports": f"SELECT id, owner_id, report_key, status FROM {ReportRequest._meta.db_table} ORDER BY id",
    "report_attempts": f"SELECT id, request_id, attempt, status FROM {ReportRun._meta.db_table} ORDER BY id",
    "report_artifacts": f"SELECT id, request_id, byte_count, checksum, payload FROM {ReportArtifact._meta.db_table} ORDER BY id",
}


def run_tool(argv, env, label):
    try:
        result = subprocess.run(argv, env=env, cwd=settings.BASE_DIR,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise AssertionError(label + " could not finish; verify local tool availability and timeout.") from None
    return result


def projections(db):
    with db.cursor() as cursor:
        result = {}
        for label, sql in PROJECTIONS.items():
            cursor.execute(sql)
            result[label] = cursor.fetchall()
        return result


class EnterpriseRestoreAcceptance(TransactionTestCase):
    def test_synthetic_dump_restore_and_integrity_rejection(self):
        assert_test_database()
        self.assertEqual(connection.vendor, "postgresql")
        self.assertTrue(connection.get_autocommit())
        dump, restore = shutil.which("pg_dump"), shutil.which("pg_restore")
        self.assertTrue(dump and restore, "Put compatible PostgreSQL pg_dump and pg_restore on PATH.")
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database(), host(inet_server_addr()), inet_server_port(), current_user")
            source, host, port, user = cursor.fetchone()
        self.assertEqual(source, connection.settings_dict["NAME"])
        endpoint = Endpoint(host, port, user, source)
        password = connection.settings_dict.get("PASSWORD")
        env = child_environment(endpoint, password)
        target = new_target()
        endpoint.check_target(target)
        verifier_env = child_environment(endpoint, password, target=target)
        Plan.objects.get_or_create(code="free", defaults={"name": "Free", "is_active": True})
        seed_workspaces(0, 2)
        first, other = list(Gallery.objects.filter(
            photographer__slug__in=("iw3-studio-0", "iw3-studio-1")).order_by("pk"))
        studio = PhotographerProfile.objects.get(pk=first.photographer_id)
        client = Client.objects.create(photographer=studio, first_name="Synthetic")
        invoice = ClientInvoice.objects.create(photographer=studio, client=client, total=Decimal("100"),
                                               currency="USD", status="sent")
        InvoicePayment.objects.create(photographer=studio, invoice=invoice,
                                      amount=Decimal("20"), status="completed")
        photo = GalleryPhoto(gallery=first, photographer=studio,
            file=f"galleries/{studio.pk}/{first.pk}/originals/recovery.jpg",
            original_name="recovery.jpg", file_size=42)
        GalleryPhoto.objects.bulk_create([photo])
        GalleryInvitation.objects.bulk_create([GalleryInvitation(gallery=first,
            client_name="Synthetic", email="iw17-restore@example.invalid", status="not_sent")])
        # Committed durable evidence; no real send, workflow schedule or task dispatch.
        admin = User.objects.create_superuser(email="iw17-restore-admin@example.invalid")
        ApprovalRequest.objects.create(requester_user=admin, kind="other", title="Synthetic", reason="Synthetic")
        job = AutomationJob.objects.create(photographer=studio, kind="iw17.synthetic",
                                           event_key="iw17-restore", target_id=first.pk)
        self.assertEqual(services.claim(job.pk), (1, "running"))
        delivery = EmailDelivery.objects.create(idempotency_key="a"*64, event_key="iw17-restore",
            subject="Synthetic", plain_body="", recipients=["synthetic@example.invalid"],
            status="uncertain", attempt_count=1, failure_kind="unknown")
        EmailAttempt.objects.create(delivery=delivery, number=1, started_at=timezone.now(),
                                    finished_at=timezone.now(), outcome="uncertain")
        end = _current_day(timezone.now()).start
        report = request_report(admin, "GR01", Period(end-timedelta(days=1), end),
                                token=uuid4(), format="csv")
        self.assertTrue(execute(report.pk))
        expected = projections(connection)
        # A committed marker before the dump and another after it demonstrate
        # logical snapshot boundaries, not provider-backed PITR/RPO.
        before = InternalAuditEvent.objects.create(category="access", action="iw17.restore.before",
            target_type="synthetic", target_id="before", summary="Synthetic before backup")
        self.assertTrue(all(expected.values()))
        created = False
        timings = {}
        try:
            with TemporaryDirectory(prefix="iw17-synthetic-") as directory:
                archive = Path(directory) / "synthetic.dump"
                start = perf_counter()
                result = run_tool(endpoint.dump_args(dump, archive), env, "pg_dump")
                self.assertEqual(result.returncode, 0, "Synthetic pg_dump failed; check compatible local PostgreSQL tools.")
                self.assertTrue(archive.is_file() and archive.stat().st_size > 0)
                timings["dump_seconds"] = perf_counter()-start
                InternalAuditEvent.objects.create(category="access", action="iw17.restore.after",
                    target_type="synthetic", target_id="after", summary="Synthetic after backup")
                start = perf_counter()
                # Unique name, never DROP/overwrite an existing database.
                with connection.cursor() as cursor:
                    cursor.execute("CREATE DATABASE " + connection.ops.quote_name(target) + " TEMPLATE template0")
                created = True
                result = run_tool(endpoint.restore_args(restore, archive, target), env, "pg_restore")
                self.assertEqual(result.returncode, 0, "Synthetic pg_restore failed.")
                timings["restore_seconds"] = perf_counter()-start
                start = perf_counter()
                result = run_tool([sys.executable, "-c", VERIFY], verifier_env, "restore verifier")
                self.assertEqual(result.returncode, 0, "Canonical restored database verification failed.")
                self.assertIn(b"Restore verification passed", result.stdout)
                timings["verifier_seconds"] = perf_counter()-start
                with closing(connection.Database.connect(host=endpoint.host, port=endpoint.port,
                        user=endpoint.user, password=password, dbname=target, connect_timeout=5)) as recovered:
                    with recovered.cursor() as cursor:
                        cursor.execute("SELECT current_database(), host(inet_server_addr()), inet_server_port()")
                        self.assertEqual(cursor.fetchone(), (target, endpoint.host, endpoint.port))
                    actual = projections(recovered)
                    for label in PROJECTIONS:
                        self.assertTrue(actual[label] == expected[label], "Restore differs: " + label)
                    with recovered.cursor() as cursor:
                        cursor.execute("SELECT COUNT(*) FROM internal_ops_internalauditevent WHERE id=%s AND action=%s",
                                       (before.pk, "iw17.restore.before"))
                        self.assertEqual(cursor.fetchone(), (1,))
                        cursor.execute("SELECT COUNT(*) FROM internal_ops_internalauditevent WHERE action=%s",
                                       ("iw17.restore.after",))
                        self.assertEqual(cursor.fetchone(), (0,))
                        # Negative control: valid foreign keys but inconsistent tenant ownership.
                        cursor.execute("UPDATE galleries_galleryphoto SET photographer_id=%s WHERE id=%s",
                                       (other.photographer_id, photo.pk))
                        self.assertEqual(cursor.rowcount, 1)
                    recovered.commit()
                result = run_tool([sys.executable, "-c", VERIFY], verifier_env, "negative restore verifier")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"registered tenant relationship violations", result.stderr)
                # Confirm the source was not affected.
                self.assertEqual(GalleryPhoto._base_manager.get(pk=photo.pk).photographer_id, studio.pk)
                self.assertTrue(InternalAuditEvent.objects.filter(action="iw17.restore.after").exists())
        finally:
            if created:
                # Only drop our own successfully created unique target, never source.
                endpoint.check_target(target)
                assert_test_database()
                with connection.cursor() as cursor:
                    cursor.execute("DROP DATABASE " + connection.ops.quote_name(target))
        print("IW17_RESTORE " + json.dumps({**timings, "source_population": 2,
            "representative_projections": len(PROJECTIONS), "snapshot_boundary": True,
            "canonical_verifier": "passed", "tenant_corruption_rejected": True,
            "disposable_target_removed": True, "media_bytes_restored": False,
            "mode": "synthetic_local_logical_restore"}, sort_keys=True), flush=True)
