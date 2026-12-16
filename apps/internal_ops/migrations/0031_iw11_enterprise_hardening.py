from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0030_iw11_reliability_rollups")]
    operations = [
        migrations.CreateModel(name="ExternalEvidenceQuota", fields=[
            ("source", models.CharField(max_length=16, primary_key=True, serialize=False)),
            ("minute", models.DateTimeField()),
            ("accepted", models.PositiveSmallIntegerField(default=0)),
        ]),
        migrations.AddIndex(model_name="systemalert", index=models.Index(fields=["-last_seen_at","-id"], condition=~models.Q(status="resolved"), name="iw11_active_alert_recent")),
        migrations.AddIndex(model_name="systemincident", index=models.Index(fields=["dependency","closed_at"], name="iw11_incident_recurrence")),
        migrations.AddIndex(model_name="systemincident", index=models.Index(fields=["severity","-detected_at","-id"], name="iw11_incident_sev_recent")),
        migrations.AddIndex(model_name="incidentevent", index=models.Index(fields=["created_at","id"], name="iw11_event_period")),
        migrations.AddIndex(model_name="incidentevent", index=models.Index(fields=["incident","kind","-created_at","-id"], name="iw11_event_cycle")),
        migrations.AddIndex(model_name="monitoringrun", index=models.Index(fields=["kind","status","requested_at"], name="iw11_run_kind_pending")),
        migrations.AddIndex(model_name="healthobservation", index=models.Index(fields=["source_observed_at","id"], condition=models.Q(source_observed_at__isnull=False), name="iw11_obs_source_period")),
    ]
