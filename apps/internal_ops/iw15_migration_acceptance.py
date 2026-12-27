"""Disposable PostgreSQL migration rehearsal for IW15's additive schema.

The test runner DB is isolated. Never reverse these migrations in production.
"""
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from .iw3_fixtures import assert_test_database


class ReportingMigrationAcceptance(TransactionTestCase):
    def test_existing_admission_and_attempt_survive_execution_schema(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql")
        before=("internal_ops","0040_iw15_reporting_foundation")
        after=("internal_ops","0041_iw15_report_execution")
        owner=get_user_model().objects.create_superuser(email="iw15-migration@example.test")
        executor=MigrationExecutor(connection)
        graph = executor.loader.graph
        leaves = graph.leaf_nodes("internal_ops")
        self.assertEqual(len(leaves), 1)
        plan = graph.forwards_plan(leaves[0])
        self.assertIn(("internal_ops", "0042_account_erasure_kind"), plan)
        self.assertIn(after, graph.forwards_plan(("internal_ops", "0042_account_erasure_kind")))
        self.assertIn(before, graph.forwards_plan(after))
        restore_targets = graph.leaf_nodes()
        try:
            executor.migrate([before])
            old=executor.loader.project_state([before]).apps
            Request=old.get_model("internal_ops","ReportRequest")
            Run=old.get_model("internal_ops","ReportRun")
            end=timezone.now().replace(hour=0,minute=0,second=0,microsecond=0)
            request=Request.objects.create(owner_id=owner.pk,token=uuid4(),report_key="GR01",
                definition_version=1,period_start=end-timedelta(days=1),period_end=end,format="csv")
            run=Run.objects.create(request_id=request.pk,attempt=1)
            executor=MigrationExecutor(connection)
            executor.migrate([after])
            new=executor.loader.project_state([after]).apps
            preserved=new.get_model("internal_ops","ReportRequest").objects.get(pk=request.pk)
            attempt=new.get_model("internal_ops","ReportRun").objects.get(pk=run.pk)
            self.assertEqual(preserved.owner_id,owner.pk)
            self.assertEqual(preserved.token,request.token)
            self.assertEqual(preserved.period_start,request.period_start)
            self.assertEqual(preserved.period_end,request.period_end)
            self.assertIsNone(preserved.schedule_id)
            self.assertFalse(preserved.notify_owner)
            self.assertEqual(attempt.request_id,preserved.pk)
            self.assertEqual(attempt.status,"running")
            self.assertEqual(attempt.error_code,"")
            for model_name in ("ReportRequest","ReportRun","ReportSchedule","ReportArtifact"):
                model=new.get_model("internal_ops",model_name)
                with connection.cursor() as cursor:
                    constraints=connection.introspection.get_constraints(cursor,model._meta.db_table)
                for expected in model._meta.constraints:
                    self.assertIn(expected.name,constraints)
                for expected in model._meta.indexes:
                    self.assertIn(expected.name,constraints)
        finally:
            # Leave the runner schema current even if a comparison fails.
            MigrationExecutor(connection).migrate(restore_targets)
