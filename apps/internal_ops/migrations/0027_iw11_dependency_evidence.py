from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0026_iw11_monitoring_foundation")]
    operations = [
        migrations.AddField(model_name="healthobservation", name="source_observed_at", field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="healthobservation", name="metrics", field=models.JSONField(default=dict, blank=True)),
        migrations.RemoveConstraint(model_name="healthobservation", name="iw11_obs_evidence_valid"),
        migrations.AddConstraint(model_name="healthobservation", constraint=models.CheckConstraint(
            condition=(models.Q(status__in=["healthy", "degraded", "unhealthy"]) |
                       models.Q(status__in=["observed", "unavailable", "not_configured"], latency_ms__isnull=True)),
            name="iw11_obs_evidence_valid")),
        migrations.CreateModel(name="MonitoringHeartbeat", fields=[
            ("key", models.CharField(primary_key=True, max_length=32, serialize=False)),
            ("observed_at", models.DateTimeField()),
        ]),
    ]
