"""Release rehearsal using a real Django ingestion boundary and simulated network failures."""
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.notifications.models import Notification
from scripts import iw11_independent_monitor as collector
from . import incident_engine as incidents, monitoring_engine as engine
from .models import DependencyHealthState, HealthObservation, SystemIncident, IncidentNotification
from .monitoring_contracts import registry, display_status
from .test_iw11_incidents import employee
from .test_iw11_external_monitoring import SECRET


@override_settings(GALLERY_STORAGE_ENVIRONMENT="dev",IW11_EXTERNAL_AVAILABILITY_SECRET=SECRET,
    IW11_EXTERNAL_CDN_ENABLED=False,IW11_MONITORING_ENABLED=False)
class ReleaseFailureRehearsal(TestCase):
    def test_independent_outage_replay_and_recovery_through_signed_ingress(self):
        key="platform.public_live"
        contract=next(c for c in registry() if c.key==key)
        engineer,profile=employee("engineering","release-engineer")
        admin=get_user_model().objects.create_superuser(email="release-admin@example.invalid",password="test")
        now=timezone.now().replace(microsecond=0)
        spool=collector.open_spool(":memory:")
        self.addCleanup(spool.close)
        relay=[]
        # No actual network: collector still constructs and signs the original request.
        def endpoint(url,*,body,headers,**kwargs):
            if url=="https://relay.example.invalid":
                relay.append(body)
                return 200,b"{}"
            response=self.client.post(reverse("iw11_external_evidence"),body,
                content_type=headers["Content-Type"],secure=True,
                HTTP_X_IW11_SOURCE=headers["X-IW11-Source"],
                HTTP_X_IW11_TIMESTAMP=headers["X-IW11-Timestamp"],
                HTTP_X_IW11_SIGNATURE=headers["X-IW11-Signature"])
            return response.status_code,response.content

        failed=[collector.row(key,"unhealthy",reason="http_unavailable")]
        healthy=[collector.row(key,"healthy",latency=10)]
        with patch.object(collector.time,"time",return_value=(now-timedelta(seconds=100)).timestamp()):
            collector.enqueue(spool,"dev","availability",failed)
        with patch.object(collector,"http",return_value=(503,b"")):
            self.assertFalse(collector.deliver(spool,"https://app.example.invalid","availability",SECRET))
        self.assertEqual(HealthObservation.objects.count(),0)
        self.assertEqual(spool.execute("SELECT count(*) FROM pending").fetchone()[0],1)
        with patch.object(collector,"http",side_effect=endpoint):
            self.assertTrue(collector.notify(spool,"https://relay.example.invalid","dev",failed))
            self.assertTrue(collector.notify(spool,"https://relay.example.invalid","dev",failed))
            self.assertEqual(len(relay),1)
            with patch.object(collector.time,"time",return_value=(now-timedelta(seconds=60)).timestamp()):
                collector.enqueue(spool,"dev","availability",failed)
            self.assertTrue(collector.deliver(spool,"https://app.example.invalid","availability",SECRET))
            item=SystemIncident.objects.get(dependency=key)
            self.assertEqual(item.status,"detected")
            self.assertEqual(item.severity,"sev1")
            incidents.dispatch_notices()
            self.assertEqual(Notification.objects.filter(recipient=engineer).count(),1)
            incidents.dispatch_notices()
            self.assertEqual(Notification.objects.filter(recipient=engineer).count(),1)
            with self.assertRaises(ValueError):
                incidents.transition(admin,None,item.pk,"resolve")
            for seconds in (40,10):
                with patch.object(collector.time,"time",return_value=(now-timedelta(seconds=seconds)).timestamp()):
                    collector.enqueue(spool,"dev","availability",healthy)
                self.assertTrue(collector.deliver(spool,"https://app.example.invalid","availability",SECRET))
            self.assertTrue(collector.notify(spool,"https://relay.example.invalid","dev",healthy))
            self.assertEqual(len(relay),2)
        item.refresh_from_db()
        self.assertEqual(item.status,"recovery_verification")
        incidents.transition(admin,None,item.pk,"resolve")
        incidents.transition(admin,None,item.pk,"close")
        item.refresh_from_db()
        self.assertEqual(item.status,"closed")
        self.assertEqual(spool.execute("SELECT count(*) FROM pending").fetchone()[0],0)
        self.assertEqual(HealthObservation.objects.count(),4)
        latest=DependencyHealthState.objects.get(pk=key).observation
        self.assertEqual(display_status(contract,latest,now),"healthy")
        self.assertEqual(display_status(contract,latest,now+timedelta(minutes=4)),"stale")
        self.assertEqual(item.events.filter(kind="recovery_verified").count(),1)

    def test_poison_event_does_not_block_new_evidence_or_hide_loss(self):
        spool=collector.open_spool(":memory:")
        self.addCleanup(spool.close)
        for _ in range(2):
            collector.enqueue(spool,"dev","availability",[collector.row("platform.public_live","healthy")])
        with patch.object(collector,"http",side_effect=[(409,b""),(200,b'{"status":"accepted"}')]):
            self.assertFalse(collector.deliver(spool,"https://app.example.invalid","availability",SECRET))
        self.assertEqual(spool.execute("SELECT count(*) FROM pending").fetchone()[0],0)
        self.assertEqual(spool.execute("SELECT count FROM rejected WHERE singleton=1").fetchone()[0],1)
        collector.enqueue(spool,"dev","availability",[collector.row("platform.public_live","healthy")])
        for status in (403,429,503):
            with patch.object(collector,"http",return_value=(status,b"")):
                self.assertFalse(collector.deliver(spool,"https://app.example.invalid","availability",SECRET))
            self.assertEqual(spool.execute("SELECT count(*) FROM pending").fetchone()[0],1)
