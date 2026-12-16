from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0025_iw10_infrastructure_reviewer_uuid")]
    operations = [
        migrations.CreateModel(name="MonitoringRun", fields=[
            ("key", models.CharField(primary_key=True, max_length=80, serialize=False)),
            ("kind", models.CharField(max_length=12)),
            ("status", models.CharField(max_length=12, default='queued')),
            ("requested_at", models.DateTimeField()),
            ("started_at", models.DateTimeField(null=True, blank=True)),
            ("finished_at", models.DateTimeField(null=True, blank=True)),
            ("error_code", models.CharField(max_length=32, blank=True, default='')),
        ], options={"indexes": [models.Index(fields=["status", "requested_at"], name="iw11_run_pending_idx"), models.Index(fields=["finished_at"], name="iw11_run_finished_idx"), models.Index(fields=["-requested_at", "-key"], name="iw11_run_recent_idx")], "constraints": [models.CheckConstraint(condition=models.Q(kind__in=["scheduled", "manual", "command"]), name="iw11_run_kind_valid"), models.CheckConstraint(condition=models.Q(status__in=["queued", "running", "succeeded", "partial", "failed"]), name="iw11_run_status_valid")]}),
        migrations.CreateModel(name="MonitoringLease", fields=[
            ("key", models.CharField(primary_key=True, max_length=32, serialize=False)),
            ("run_key", models.CharField(max_length=80, blank=True, default='')),
            ("token", models.UUIDField(null=True, blank=True)),
            ("expires_at", models.DateTimeField(null=True, blank=True)),
        ]),
        migrations.CreateModel(name="HealthObservation", fields=[
            ("id", models.BigAutoField(primary_key=True, serialize=False)),
            ("run", models.ForeignKey("internal_ops.MonitoringRun", on_delete=models.PROTECT)),
            ("dependency", models.CharField(max_length=80)),
            ("contract_version", models.PositiveSmallIntegerField(default=1)),
            ("observed_at", models.DateTimeField()),
            ("status", models.CharField(max_length=16)),
            ("latency_ms", models.PositiveIntegerField(null=True, blank=True)),
            ("reason", models.CharField(max_length=32, blank=True, default='')),
        ], options={"indexes": [models.Index(fields=["dependency", "-observed_at", "-id"], name="iw11_obs_dependency_idx"), models.Index(fields=["observed_at", "id"], name="iw11_obs_retention_idx")], "constraints": [models.UniqueConstraint(fields=["run", "dependency"], name="iw11_obs_run_dep_unique"), models.CheckConstraint(condition=(models.Q(status__in=["healthy", "degraded", "unhealthy"], latency_ms__isnull=False) | models.Q(status__in=["unavailable", "not_configured"], latency_ms__isnull=True)), name="iw11_obs_evidence_valid")]}),
        migrations.CreateModel(name="DependencyHealthState", fields=[
            ("dependency", models.CharField(primary_key=True, max_length=80, serialize=False)),
            ("observation", models.OneToOneField("internal_ops.HealthObservation", on_delete=models.PROTECT)),
        ]),
    ]
