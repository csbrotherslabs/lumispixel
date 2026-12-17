"""Explicit PostgreSQL acceptance; no external systems or production records."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase, override_settings

from apps.accounts.models import PhotographerProfile
from apps.clients.models import Lead
from .iw14_events import capture_creation, process_pending
from .iw14_models import ProductEvent, ProductEventKind, ProductWorkspaceDay


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row-lock contract")
@override_settings(IW14_EVENT_CAPTURE_ENABLED=True, IW14_EVENT_PROCESSING_ENABLED=True)
class IW14ConcurrencyTests(TransactionTestCase):
    def test_concurrent_duplicate_capture_and_projection(self):
        owner = get_user_model().objects.create_user(email="iw14-race@example.test")
        workspace = PhotographerProfile.objects.create(user=owner, slug="iw14-race")
        lead = Lead.objects.create(photographer=workspace, first_name="Synthetic")
        wid, lid = workspace.pk, lead.pk

        def run_pair(fn):
            barrier = Barrier(2)
            def worker():
                close_old_connections()
                try:
                    barrier.wait(timeout=10)
                    return fn()
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(worker) for _ in range(2)]
                return [future.result(timeout=30) for future in futures]

        def capture():
            with transaction.atomic():
                return capture_creation(ProductEventKind.LEAD_CREATED, source_id=lid, workspace_id=wid).pk

        ids = run_pair(capture)
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(ProductEvent.objects.count(), 1)
        results = run_pair(lambda: process_pending()["processed"])
        self.assertEqual(sorted(results), [0, 1])
        self.assertEqual(ProductWorkspaceDay.objects.get().event_count, 1)
        self.assertIsNotNone(ProductEvent.objects.get().projected_at)
