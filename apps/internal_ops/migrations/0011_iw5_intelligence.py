from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0010_iw3_audit_indexes")]
    operations = [
        migrations.CreateModel(
            name="MetricDefinition",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=100)),
                ("version", models.PositiveIntegerField(default=1)),
                ("label", models.CharField(max_length=160)),
                ("unit", models.CharField(max_length=24)),
                ("kind", models.CharField(max_length=16)),
                ("capability", models.CharField(max_length=64)),
                ("source", models.CharField(max_length=200)),
                ("description", models.TextField()),
                ("freshness_seconds", models.PositiveIntegerField(default=3600)),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=("key", "version"), name="iw5_metric_version_unique"),
                models.CheckConstraint(condition=models.Q(version__gt=0, freshness_seconds__gt=0), name="iw5_definition_positive"),
            ]},
        ),
        migrations.CreateModel(
            name="MetricAggregationRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("requested_start", models.DateTimeField()),
                ("requested_end", models.DateTimeField()),
                ("started_at", models.DateTimeField(auto_now_add=True)),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                ("status", models.CharField(choices=[("running", "Running"), ("succeeded", "Succeeded"), ("partial", "Partial"), ("failed", "Failed")], default="running", max_length=12)),
                ("unavailable_count", models.PositiveIntegerField(default=0)),
            ],
            options={"constraints": [models.CheckConstraint(condition=models.Q(requested_end__gt=models.F("requested_start")), name="iw5_run_period_order")]},
        ),
        migrations.CreateModel(
            name="MetricSnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("dimension", models.CharField(blank=True, default="", max_length=100)),
                ("period_start", models.DateTimeField()),
                ("period_end", models.DateTimeField()),
                ("calculated_at", models.DateTimeField()),
                ("refresh_failed_at", models.DateTimeField(blank=True, null=True)),
                ("status", models.CharField(choices=[("measured", "Measured"), ("unavailable", "Unavailable")], max_length=12)),
                ("value", models.DecimalField(blank=True, decimal_places=6, max_digits=30, null=True)),
                ("definition", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="internal_ops.metricdefinition")),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="internal_ops.metricaggregationrun")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("definition", "dimension", "period_start", "period_end"), name="iw5_snapshot_grain_unique"),
                    models.CheckConstraint(condition=models.Q(period_end__gt=models.F("period_start")), name="iw5_snapshot_period_order"),
                    models.CheckConstraint(condition=models.Q(status="measured", value__isnull=False, value__gte=0) | models.Q(status="unavailable", value__isnull=True), name="iw5_snapshot_value_state"),
                ],
                "indexes": [models.Index(fields=["definition", "-period_end"], name="iw5_snapshot_latest_idx")],
            },
        ),
    ]
