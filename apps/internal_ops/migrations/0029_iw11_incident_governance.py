from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0028_iw11_external_evidence")]
    operations = [
        migrations.CreateModel(name="SystemIncident", fields=[
            ("id", models.BigAutoField(primary_key=True, serialize=False)),
            ("dependency", models.CharField(max_length=80)),
            ("severity", models.CharField(max_length=4)),
            ("status", models.CharField(max_length=24, default='detected')),
            ("policy_version", models.PositiveSmallIntegerField(default=1)),
            ("detected_at", models.DateTimeField()),
            ("response_started_at", models.DateTimeField()),
            ("escalated_at", models.DateTimeField(null=True, blank=True)),
            ("first_failure_at", models.DateTimeField()),
            ("acknowledged_at", models.DateTimeField(null=True, blank=True)),
            ("recovered_at", models.DateTimeField(null=True, blank=True)),
            ("resolved_at", models.DateTimeField(null=True, blank=True)),
            ("closed_at", models.DateTimeField(null=True, blank=True)),
            ("assignee", models.ForeignKey("internal_ops.EmployeeProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")),
            ("alert", models.ForeignKey("internal_ops.SystemAlert", on_delete=models.PROTECT, related_name="incidents")),
        ], options={"indexes": [models.Index(fields=["-detected_at", "-id"], name="iw11_incident_recent"), models.Index(fields=["status", "severity", "response_started_at"], name="iw11_incident_status")], "constraints": [models.UniqueConstraint(fields=["dependency"], condition=models.Q(closed_at__isnull=True), name="iw11_incident_one_active"), models.CheckConstraint(condition=models.Q(status__in=["detected", "acknowledged", "investigating", "mitigating", "recovery_verification", "resolved", "closed"]), name="iw11_incident_status_valid"), models.CheckConstraint(condition=models.Q(severity__in=["sev1", "sev2", "sev3", "sev4"]), name="iw11_incident_severity_valid"), models.CheckConstraint(condition=(models.Q(status="closed", closed_at__isnull=False) | (~models.Q(status="closed") & models.Q(closed_at__isnull=True))), name="iw11_incident_close_valid")]}),
        migrations.CreateModel(name="IncidentEvent", fields=[
            ("id", models.BigAutoField(primary_key=True, serialize=False)),
            ("incident", models.ForeignKey("internal_ops.SystemIncident", on_delete=models.PROTECT, related_name="events")),
            ("kind", models.CharField(max_length=32)),
            ("created_at", models.DateTimeField()),
            ("actor", models.ForeignKey("internal_ops.EmployeeProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")),
            ("evidence_at", models.DateTimeField(null=True, blank=True)),
            ("evidence_id", models.PositiveBigIntegerField(null=True, blank=True, db_index=True)),
            ("detail", models.CharField(max_length=32, blank=True, default='')),
        ], options={"indexes": [models.Index(fields=["incident", "-created_at", "-id"], name="iw11_incident_event_recent")], }),
        migrations.CreateModel(name="MonitoringAlertState", fields=[
            ("dependency", models.CharField(max_length=80, primary_key=True, serialize=False)),
            ("policy_version", models.PositiveSmallIntegerField(default=1)),
            ("last_sample_at", models.DateTimeField(null=True, blank=True)),
            ("last_observation_id", models.PositiveBigIntegerField(null=True, blank=True)),
            ("failure_count", models.PositiveIntegerField(default=0)),
            ("recovery_count", models.PositiveIntegerField(default=0)),
            ("first_failure_at", models.DateTimeField(null=True, blank=True)),
        ]),
        migrations.CreateModel(name="MaintenanceWindow", fields=[
            ("id", models.BigAutoField(primary_key=True, serialize=False)),
            ("dependency", models.CharField(max_length=80)),
            ("starts_at", models.DateTimeField()),
            ("ends_at", models.DateTimeField()),
            ("reason", models.CharField(max_length=32)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("created_by", models.ForeignKey("internal_ops.EmployeeProfile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")),
            ("cancelled_at", models.DateTimeField(null=True, blank=True)),
        ], options={"indexes": [models.Index(fields=["dependency", "ends_at", "starts_at"], name="iw11_maintenance_window")], "constraints": [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="iw11_maintenance_time_valid"), models.CheckConstraint(condition=models.Q(reason__in=["planned_change", "provider_maintenance", "investigation"]), name="iw11_maintenance_reason_valid")]}),
        migrations.CreateModel(name="IncidentNotification", fields=[
            ("id", models.BigAutoField(primary_key=True, serialize=False)),
            ("incident", models.ForeignKey("internal_ops.SystemIncident", on_delete=models.PROTECT, related_name="notices")),
            ("event", models.OneToOneField("internal_ops.IncidentEvent", on_delete=models.PROTECT, related_name="notice")),
            ("kind", models.CharField(max_length=24)),
            ("status", models.CharField(max_length=12, default='pending')),
            ("due_at", models.DateTimeField()),
            ("finished_at", models.DateTimeField(null=True, blank=True)),
            ("recipient_count", models.PositiveIntegerField(default=0)),
            ("attempts", models.PositiveSmallIntegerField(default=0)),
        ], options={"indexes": [models.Index(fields=["status", "due_at", "id"], name="iw11_notice_due")], "constraints": [models.CheckConstraint(condition=models.Q(status__in=["pending", "sent", "cancelled", "failed"]), name="iw11_notice_status_valid")]}),
    ]
