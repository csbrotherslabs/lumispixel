import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("internal_ops", "0039_iw14_strategy"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="ReportRequest",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("token", models.UUIDField()),
                ("report_key", models.CharField(max_length=16)),
                ("definition_version", models.PositiveIntegerField()),
                ("period_start", models.DateTimeField()),
                ("period_end", models.DateTimeField()),
                ("currency", models.CharField(max_length=3, blank=True)),
                ("format", models.CharField(max_length=8)),
                ("status", models.CharField(max_length=16, choices=[("requested", "Requested"), ("cancelled", "Cancelled")], default="requested")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("cancelled_at", models.DateTimeField(null=True, blank=True)),
                ("owner", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.SET_NULL, null=True, related_name="+")),
            ],
            options={
                "indexes": [models.Index(fields=["owner", "-created_at", "id"], name="iw15_request_owner_recent")],
                "constraints": [
                    models.UniqueConstraint(fields=["owner", "token"], name="iw15_request_token"),
                    models.CheckConstraint(condition=models.Q(period_end__gt=models.F("period_start"), definition_version__gt=0,
                        format__in=["pdf", "xlsx", "csv"]), name="iw15_request_valid"),
                    models.CheckConstraint(condition=models.Q(status="requested", cancelled_at__isnull=True) |
                        models.Q(status="cancelled", cancelled_at__isnull=False), name="iw15_request_state"),
                ],
            },
        ),
        migrations.CreateModel(
            name="ReportRun",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("attempt", models.PositiveSmallIntegerField()),
                ("status", models.CharField(max_length=16, choices=[("running", "Running"), ("succeeded", "Succeeded"), ("failed", "Failed")], default="running")),
                ("started_at", models.DateTimeField(auto_now_add=True)),
                ("finished_at", models.DateTimeField(null=True, blank=True)),
                ("request", models.ForeignKey(to="internal_ops.reportrequest", on_delete=django.db.models.deletion.PROTECT, related_name="runs")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=["request", "attempt"], name="iw15_run_attempt"),
                    models.UniqueConstraint(fields=["request"], condition=models.Q(status="running"), name="iw15_run_active"),
                    models.CheckConstraint(condition=models.Q(attempt__gt=0), name="iw15_run_attempt_positive"),
                    models.CheckConstraint(condition=models.Q(status="running", finished_at__isnull=True) |
                        models.Q(status__in=["succeeded", "failed"], finished_at__isnull=False, finished_at__gte=models.F("started_at")),
                        name="iw15_run_state"),
                ],
            },
        ),
    ]
