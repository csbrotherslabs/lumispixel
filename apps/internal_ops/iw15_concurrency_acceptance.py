"""Explicit isolated PostgreSQL races; SQLite must not substitute for locks."""
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from .iw3_fixtures import assert_test_database
from .iw14_concurrency_acceptance import run_pair
from .intelligence_contracts import Period
from .intelligence_snapshots import _current_day
from .reporting.execution import claim, finish, execute
from .reporting.models import ReportArtifact, ReportRequest, ReportRun, ReportSchedule
from .reporting.preview import preview
from .reporting.rendering import render, snapshot
from .reporting.scheduling import boundary, create_schedule, materialize_due, pause_schedule
from .reporting.services import request_report
from .models import InternalAuditEvent


class ReportingConcurrencyAcceptance(TransactionTestCase):
    def setUp(self):
        assert_test_database()
        self.assertEqual(connection.vendor,"postgresql","PostgreSQL is required for the IW15 lock gate")
        self.owner=get_user_model().objects.create_superuser(email="iw15-race@example.test")
        end=_current_day(timezone.now()).start
        self.period=Period(end-timedelta(days=1),end)

    def actor(self):
        return get_user_model().objects.get(pk=self.owner.pk)

    def request(self,token):
        return request_report(self.actor(),"GR01",self.period,token=token,format="csv")

    def test_admission_claim_and_fenced_publication(self):
        token=uuid4()
        ids=run_pair(lambda:self.request(token).pk)
        self.assertEqual(ids[0],ids[1])
        self.assertEqual(ReportRequest.objects.filter(owner=self.owner,token=token).count(),1)
        self.assertEqual(InternalAuditEvent.objects.filter(action="iw15.report.request",target_id=str(ids[0])).count(),1)
        results=run_pair(lambda:claim(ids[0]))
        winners=[pk for pk in results if pk is not None]
        self.assertEqual(len(winners),1)
        self.assertEqual(ReportRun.objects.filter(request_id=ids[0]).count(),1)
        doc=snapshot(preview(self.owner,"GR01",self.period))
        payload=render(doc,"csv")
        self.assertCountEqual(run_pair(lambda:finish(ids[0],winners[0],document=doc,data=payload)),[True,False])
        artifact=ReportArtifact.objects.get(request_id=ids[0])
        self.assertEqual(artifact.run_id,winners[0])
        self.assertEqual(artifact.run.status,"succeeded")
        self.assertEqual(bytes(artifact.payload),payload)
        self.assertEqual(InternalAuditEvent.objects.filter(action="iw15.report.success",target_id=str(ids[0])).count(),1)

    def test_duplicate_schedule_scan_and_pause_before_publication(self):
        token=uuid4()
        def schedule():
            return create_schedule(self.actor(),"GR01",token=token,cadence="daily",format="csv").pk
        ids=run_pair(schedule)
        self.assertEqual(ids[0],ids[1])
        self.assertEqual(ReportSchedule.objects.filter(owner=self.owner,token=token).count(),1)
        slot=boundary(timezone.now(),"daily")
        ReportSchedule.objects.filter(pk=ids[0]).update(next_due_at=slot)
        self.assertCountEqual(run_pair(materialize_due),[1,0])
        row=ReportRequest.objects.get(schedule_id=ids[0])
        self.assertEqual(row.period_end,slot)
        self.assertEqual(row.period_start,slot-timedelta(days=1))
        run=claim(row.pk)
        self.assertIsNotNone(run)
        doc=snapshot(preview(self.owner,"GR01",self.period))
        pause_schedule(self.owner,ids[0])
        self.assertFalse(finish(row.pk,run,document=doc,data=render(doc,"csv")))
        self.assertEqual(row.runs.get().error_code,"access_denied")
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())
        self.assertFalse(execute(row.pk))
