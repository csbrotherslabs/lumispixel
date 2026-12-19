"""Isolated Batch E acceptance: real renderers, durable attempts and private downloads."""
import csv
import io
from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch
from uuid import uuid4, uuid5

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from apps.notifications.models import EmailDelivery, EmailIntent, Notification, NotificationEventReceipt
from .models import Department, EmployeeProfile, InternalRole, InternalAuditEvent
from .reporting.execution import claim, due_ids, execute, finish, purge_expired, request_retry
from .reporting.library import download, library
from .reporting.models import ReportArtifact, ReportRequest, ReportRun, ReportSchedule
from .reporting.rendering import render, snapshot, digest
from .reporting.preview import preview
from .reporting.scheduling import advance, boundary, closed_period, create_schedule, materialize_due, pause_schedule, list_schedules, resume_schedule
from .reporting.services import request_report
from .test_iw15_business import window

User=get_user_model()


@override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=True)
class ReportExecutionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin=User.objects.create_superuser(email="iw15e-admin@example.test")
        cls.other=User.objects.create_superuser(email="iw15e-other@example.test")
        department=Department.objects.get(code="executive")
        role=InternalRole.objects.create(name="IW15E executive",code="iw15e-exec",department=department)
        cls.executive=User.objects.create_user(email="iw15e-exec@example.test",email_verified=True,
                                               account_status=User.AccountStatus.ACTIVE)
        EmployeeProfile.objects.create(user=cls.executive,department=department,role=role,
                                       employee_id="IW15E-EXEC",status=EmployeeProfile.Status.ACTIVE)

    def admission(self,*,actor=None,format="csv",key="GR01",currency="",notify=False):
        return request_report(actor or self.admin,key,window(1),token=uuid4(),format=format,
                              currency=currency,notify_owner=notify)

    def test_real_formats_and_idempotent_artifacts(self):
        for format in ("pdf","xlsx","csv"):
            with self.subTest(format=format):
                row=self.admission(format=format)
                self.assertIn(row.pk,due_ids())
                self.assertTrue(execute(row.pk))
                self.assertFalse(execute(row.pk))
                self.assertEqual(row.runs.count(),1)
                self.assertEqual(row.runs.get().status,"succeeded")
                fmt,data=download(self.admin,row.pk)
                self.assertEqual(fmt,format)
                if fmt=="pdf":
                    self.assertTrue(data.startswith(b"%PDF-"))
                elif fmt=="xlsx":
                    workbook=load_workbook(io.BytesIO(data))
                    self.assertEqual(workbook.sheetnames,["Report","Summary","Evidence"])
                else:
                    records=list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
                    self.assertIn("State",records[0])
                    self.assertTrue(any("unavailable" in r for r in records))
        self.assertEqual(ReportArtifact.objects.count(),3)

    def test_export_formula_neutralization_and_exact_decimal_text(self):
        doc=snapshot(preview(self.admin,"GR01",window(1)))
        first=list(doc["rows"][0])
        first[1]='=HYPERLINK("https://example.invalid","test")'
        first[5]="123456789012345678.123456"
        doc["rows"]=[tuple(first)]
        data=render(doc,"xlsx")
        sheet=load_workbook(io.BytesIO(data))["Evidence"]
        self.assertEqual(sheet["B2"].data_type,"s")
        self.assertEqual(sheet["F2"].value,first[5])
        csv_rows=list(csv.reader(io.StringIO(render(doc,"csv").decode("utf-8-sig"))))
        self.assertIn("'"+first[1],csv_rows[1])
        self.assertIn(first[5],csv_rows[1])

    def test_admission_does_not_grant_generation_or_export(self):
        row=self.admission(actor=self.executive)
        self.assertFalse(execute(row.pk))
        self.assertEqual(row.runs.get().error_code,"access_denied")
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())
        self.assertNotIn(row.pk,due_ids())
        with self.assertRaises(PermissionDenied):
            self.admission(key="TS01")
        with self.assertRaises(PermissionDenied):
            self.admission(actor=self.executive,notify=True)

    def test_owner_library_and_revoked_identity_download(self):
        row=self.admission()
        self.assertTrue(execute(row.pk))
        self.assertEqual([r["pk"] for r in library(self.admin)],[row.pk])
        self.assertNotIn("payload",library(self.admin)[0])
        self.assertEqual(library(self.other),[])
        with self.assertRaises(PermissionDenied):
            download(self.other,row.pk)
        self.client.force_login(self.admin)
        url=reverse("internal_ops:report_download",args=[row.pk])
        response=self.client.get(url)
        self.assertEqual(response.status_code,200)
        self.assertIn("no-store",response["Cache-Control"])
        self.assertEqual(response["X-Content-Type-Options"],"nosniff")
        self.assertEqual(self.client.post(url).status_code,405)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code,404)
        User.objects.filter(pk=self.admin.pk).update(required_password_reset=True)
        with self.assertRaises(PermissionDenied):
            download(self.admin,row.pk)

    def test_download_revalidates_evidence_and_checksum(self):
        row=self.admission()
        self.assertTrue(execute(row.pk))
        doc=snapshot(preview(self.admin,"GR01",window(1)))
        doc["scope"]="changed evidence"
        with patch("apps.internal_ops.reporting.library._document",return_value=doc):
            with self.assertRaises(PermissionDenied):
                download(self.admin,row.pk)
        ReportArtifact.objects.filter(request=row).update(payload=b"tampered")
        with self.assertRaises(PermissionDenied):
            download(self.admin,row.pk)

    def test_claim_fencing_and_stale_recovery(self):
        row=self.admission()
        old=claim(row.pk)
        self.assertIsNotNone(old)
        self.assertIsNone(claim(row.pk))
        ReportRun.objects.filter(pk=old).update(started_at=timezone.now()-timedelta(minutes=6))
        self.assertIn(row.pk,due_ids())
        self.assertIsNone(claim(row.pk))
        self.assertEqual(row.runs.get(pk=old).error_code,"lease_expired")
        self.assertFalse(finish(row.pk,old,error="render_failed"))
        ReportRun.objects.filter(pk=old).update(finished_at=timezone.now()-timedelta(minutes=2))
        self.assertTrue(execute(row.pk))
        self.assertEqual(row.runs.count(),2)
        self.assertFalse(finish(row.pk,old,error="render_failed"))
        self.assertEqual(ReportArtifact.objects.get(request=row).run.attempt,2)

    def test_renderer_failure_retry_and_attempt_limit(self):
        row=self.admission()
        for i in range(3):
            with patch("apps.internal_ops.reporting.execution.render",side_effect=RuntimeError("SECRET")):
                self.assertFalse(execute(row.pk))
            run=row.runs.get(attempt=i+1)
            self.assertEqual(run.error_code,"render_failed")
            self.assertIsNone(claim(row.pk))
            ReportRun.objects.filter(pk=run.pk).update(started_at=timezone.now()-timedelta(minutes=3),
                                                        finished_at=timezone.now()-timedelta(minutes=2))
        self.assertNotIn(row.pk,due_ids())
        self.assertFalse(execute(row.pk))
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())
        self.assertEqual(row.runs.count(),3)

    def test_publication_revocation_and_atomic_audit(self):
        row=self.admission()
        run=claim(row.pk)
        doc=snapshot(preview(self.admin,"GR01",window(1)))
        payload=render(doc,"csv")
        with patch("apps.internal_ops.reporting.execution._audit",side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(RuntimeError):
                finish(row.pk,run,document=doc,data=payload)
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())
        self.assertEqual(row.runs.get().status,"running")
        User.objects.filter(pk=self.admin.pk).update(required_password_reset=True)
        self.assertFalse(finish(row.pk,run,document=doc,data=payload))
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())

    def test_publication_reobserves_evidence_inside_attempt_fence(self):
        row=self.admission()
        run=claim(row.pk)
        doc=snapshot(preview(self.admin,"GR01",window(1)))
        data=render(doc,"csv")
        changed=dict(doc,scope="Changed after render")
        with patch("apps.internal_ops.reporting.execution._document",return_value=changed):
            self.assertFalse(finish(row.pk,run,document=doc,data=data))
        self.assertEqual(row.runs.get().error_code,"render_failed")
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())

    def test_source_revocation_during_final_read_fails_closed(self):
        row=self.admission()
        run=claim(row.pk)
        doc=snapshot(preview(self.admin,"GR01",window(1)))
        data=render(doc,"csv")
        def revoke(*args):
            User.objects.filter(pk=self.admin.pk).update(required_password_reset=True)
            return doc
        with patch("apps.internal_ops.reporting.execution._document",side_effect=revoke):
            self.assertFalse(finish(row.pk,run,document=doc,data=data))
        self.assertEqual(row.runs.get().error_code,"access_denied")
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())

    def test_cohort_shrink_revokes_old_export_and_minimizes_new_artifact(self):
        from .intelligence_snapshots import sync_registry
        from .models import MetricAggregationRun, MetricSnapshot
        period=window(1)
        definitions=sync_registry()
        observed=timezone.now()
        capture=MetricAggregationRun.objects.create(requested_start=period.start,requested_end=period.end,
            status=MetricAggregationRun.Status.SUCCEEDED,finished_at=observed)
        family={"growth.activation_rate":50,"growth.activation_cohort_size":20,
                "growth.activated_workspaces":10}
        for key,value in family.items():
            MetricSnapshot.objects.create(definition=definitions[key],run=capture,
                period_start=period.start,period_end=period.end,dimension="",value=value,
                calculated_at=observed,status="measured")
        row=self.admission(key="GR02")
        self.assertTrue(execute(row.pk))
        _,data=download(self.admin,row.pk)
        records=[r[5:] for r in list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))[1:]]
        self.assertTrue(any(r[0]=="growth.activation_rate" and r[2]=="current" and r[6]=="measured"
                            for r in records))
        for key,value in (("growth.activation_cohort_size",8),("growth.activated_workspaces",4)):
            MetricSnapshot.objects.filter(definition=definitions[key],run=capture).update(value=value)
        with self.assertRaises(PermissionDenied):
            download(self.admin,row.pk)
        replacement=self.admission(key="GR02")
        self.assertTrue(execute(replacement.pk))
        _,data=download(self.admin,replacement.pk)
        records=[r[5:] for r in list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))[1:]]
        protected=[r for r in records if r[0] in family and r[2]=="current"]
        self.assertEqual({r[0] for r in protected},set(family))
        for r in protected:
            self.assertEqual(r[6],"suppressed")
            self.assertEqual([r[i] for i in (5,9,10,11,12)],[""]*5)

    def test_expiry_and_bounded_purge(self):
        row=self.admission()
        self.assertTrue(execute(row.pk))
        now=timezone.now()
        ReportArtifact.objects.filter(request=row).update(created_at=now-timedelta(days=8),expires_at=now-timedelta(seconds=1))
        with self.assertRaises(PermissionDenied):
            download(self.admin,row.pk)
        self.assertEqual(purge_expired(),1)
        self.assertEqual(purge_expired(),0)
        artifact=ReportArtifact.objects.get(request=row)
        self.assertIsNone(artifact.payload)
        self.assertIsNotNone(artifact.purged_at)
        self.assertFalse(execute(row.pk))

    def test_calendar_schedule_boundaries_and_duplicate_materialization(self):
        stamp=datetime(2028,4,1,10,tzinfo=utc.utc)
        quarter=boundary(stamp,"quarterly")
        self.assertEqual(closed_period(quarter,"quarterly").start,datetime(2028,1,1,tzinfo=utc.utc))
        self.assertEqual(advance(quarter,"quarterly"),datetime(2028,7,1,tzinfo=utc.utc))
        month=boundary(datetime(2028,3,1,tzinfo=utc.utc),"monthly")
        self.assertEqual((closed_period(month,"monthly").end-closed_period(month,"monthly").start).days,29)
        week=boundary(stamp,"weekly")
        self.assertEqual(week.weekday(),0)
        token=uuid4()
        schedule=create_schedule(self.admin,"GR01",token=token,cadence="daily",format="csv")
        self.assertEqual(create_schedule(self.admin,"GR01",token=token,cadence="daily",format="csv").pk,schedule.pk)
        with self.assertRaises(ValidationError):
            create_schedule(self.admin,"GR01",token=token,cadence="weekly",format="csv")
        slot=boundary(timezone.now(),"daily")
        ReportSchedule.objects.filter(pk=schedule.pk).update(next_due_at=slot-timedelta(days=3))
        self.assertEqual(materialize_due(),1)
        self.assertEqual(materialize_due(),0)
        row=schedule.requests.get()
        self.assertEqual(row.period_end,slot)
        self.assertEqual(row.period_start,slot-timedelta(days=1))
        self.assertTrue(execute(row.pk))

    def test_schedule_pause_owner_only_and_no_governance_schedule(self):
        with self.assertRaises(PermissionDenied):
            create_schedule(self.executive,"GR01",token=uuid4(),cadence="daily",format="pdf")
        with self.assertRaises(PermissionDenied):
            create_schedule(self.admin,"TS01",token=uuid4(),cadence="daily",format="pdf")
        schedule=create_schedule(self.admin,"GR01",token=uuid4(),cadence="monthly",format="csv")
        with self.assertRaises(PermissionDenied):
            pause_schedule(self.other,schedule.pk)
        ReportSchedule.objects.filter(pk=schedule.pk).update(next_due_at=boundary(timezone.now(),"monthly"))
        self.assertEqual(materialize_due(),1)
        row=schedule.requests.get()
        pause_schedule(self.admin,schedule.pk)
        self.assertFalse(execute(row.pk))
        self.assertEqual(row.runs.get().error_code,"access_denied")
        self.assertEqual(list_schedules(self.other),[])
        self.assertFalse(list_schedules(self.admin)[0]["active"])
        resumed=resume_schedule(self.admin,schedule.pk)
        self.assertTrue(resumed.active)
        self.assertGreater(resumed.next_due_at,timezone.now())

    def test_notice_owner_only_and_external_delivery_frozen(self):
        deliveries,intents=EmailDelivery.objects.count(),EmailIntent.objects.count()
        row=self.admission(notify=True)
        self.assertTrue(execute(row.pk))
        self.assertFalse(execute(row.pk))
        self.assertEqual(Notification.objects.filter(recipient=self.admin,title="Internal report available").count(),1)
        self.assertEqual(NotificationEventReceipt.objects.filter(recipient=self.admin,notification__title="Internal report available").count(),1)
        self.assertEqual(EmailDelivery.objects.count(),deliveries)
        self.assertEqual(EmailIntent.objects.count(),intents)
        self.assertIsNotNone(ReportArtifact.objects.get(request=row).notified_at)

    @override_settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False)
    def test_production_activation_disabled(self):
        from .tasks import execute_internal_report, scan_internal_reports
        self.assertFalse(execute_internal_report.run(str(uuid4())))
        self.assertEqual(scan_internal_reports.run(),0)
        with self.assertRaises(PermissionDenied):
            create_schedule(self.admin,"GR01",token=uuid4(),cadence="daily",format="pdf")
        with self.assertRaises(PermissionDenied):
            library(self.admin)
        self.assertFalse(ReportSchedule.objects.exists())

    def test_schedule_never_adopts_ad_hoc_request_on_token_collision(self):
        schedule=create_schedule(self.admin,"GR01",token=uuid4(),cadence="daily",format="csv")
        slot=boundary(timezone.now(),"daily")
        token=uuid5(schedule.pk,slot.isoformat())
        existing=request_report(self.admin,"GR01",closed_period(slot,"daily"),token=token,format="csv")
        ReportSchedule.objects.filter(pk=schedule.pk).update(next_due_at=slot)
        self.assertEqual(materialize_due(),0)
        schedule.refresh_from_db()
        existing.refresh_from_db()
        self.assertFalse(schedule.active)
        self.assertIsNone(existing.schedule_id)

    def test_email_operations_local_only_owner_reauthorization(self):
        from apps.notifications.lifecycle import eligible
        from .reporting.distribution import queue_report_email
        row=self.admission()
        self.assertTrue(execute(row.pk))
        with self.assertRaises(PermissionDenied):
            queue_report_email(self.other,row.pk)
        with self.settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend"):
            with self.assertRaises(PermissionDenied):
                queue_report_email(self.admin,row.pk)
        with self.captureOnCommitCallbacks(execute=False):
            delivery=queue_report_email(self.admin,row.pk)
            duplicate=queue_report_email(self.admin,row.pk)
        self.assertEqual(delivery.pk,duplicate.pk)
        self.assertTrue(EmailIntent.objects.filter(delivery=delivery).exists())
        self.assertTrue(delivery.sensitive)
        self.assertEqual(delivery.plain_body,"")
        self.assertTrue(eligible(delivery))
        with self.settings(LUMISPIXEL_ISOLATED_TEST_SETTINGS=False):
            self.assertFalse(eligible(delivery))
        User.objects.filter(pk=self.admin.pk).update(required_password_reset=True)
        self.assertFalse(eligible(delivery))

    def test_manual_recovery_audited_and_does_not_reset_attempt(self):
        row=self.admission()
        with patch("apps.internal_ops.reporting.execution.render",side_effect=RuntimeError("test")):
            self.assertFalse(execute(row.pk))
        with self.assertRaises(ValidationError):
            request_retry(self.admin,row.pk)
        ReportRun.objects.filter(request=row).update(started_at=timezone.now()-timedelta(minutes=4),
            finished_at=timezone.now()-timedelta(minutes=3))
        with self.assertRaises(PermissionDenied):
            request_retry(self.other,row.pk)
        with patch("apps.internal_ops.tasks.execute_internal_report.delay") as dispatch, self.captureOnCommitCallbacks(execute=True):
            request_retry(self.admin,row.pk)
        dispatch.assert_called_once_with(str(row.pk))
        self.assertEqual(row.runs.count(),1)
        self.assertTrue(InternalAuditEvent.objects.filter(action="iw15.report.retry",target_id=str(row.pk)).exists())
        self.assertTrue(execute(row.pk))
        self.assertEqual(row.runs.count(),2)


    @override_settings(CELERY_BROKER_URL="memory://")
    def test_iw16_dispatch_failure_preserves_private_report_request(self):
        from .tasks import scan_internal_reports
        row = self.admission()
        with patch("apps.internal_ops.tasks.execute_internal_report.delay",
                   side_effect=RuntimeError("synthetic broker unavailable")) as dispatch:
            self.assertEqual(scan_internal_reports(), 0)
            dispatch.assert_called_once_with(str(row.pk))
        self.assertIn(row.pk, due_ids())
        self.assertFalse(row.runs.exists())
        self.assertFalse(ReportArtifact.objects.filter(request=row).exists())
        with patch("apps.internal_ops.tasks.execute_internal_report.delay") as dispatch:
            self.assertEqual(scan_internal_reports(), 1)
            dispatch.assert_called_once_with(str(row.pk))
        self.assertTrue(execute(row.pk))
        self.assertFalse(execute(row.pk))
        self.assertEqual(ReportArtifact.objects.filter(request=row).count(), 1)
