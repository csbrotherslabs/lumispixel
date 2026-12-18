import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("internal_ops", "0040_iw15_reporting_foundation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="ReportSchedule",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("owner", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.SET_NULL, null=True, related_name="+")),
                ("token", models.UUIDField()),
                ("report_key", models.CharField(max_length=16)),
                ("definition_version", models.PositiveIntegerField()),
                ("currency", models.CharField(max_length=3, blank=True)),
                ("format", models.CharField(max_length=8)),
                ("cadence", models.CharField(max_length=12, choices=[("daily","Daily"),("weekly","Weekly"),("monthly","Monthly"),("quarterly","Quarterly")])),
                ("next_due_at", models.DateTimeField()),
                ("active", models.BooleanField(default=True)),
                ("notify_owner", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=["owner","token"], name="iw15_schedule_token"),
                    models.CheckConstraint(condition=models.Q(definition_version__gt=0,
                        cadence__in=["daily","weekly","monthly","quarterly"], format__in=["pdf","xlsx","csv"]),
                        name="iw15_schedule_valid"),
                ],
                "indexes": [models.Index(fields=["active","next_due_at","id"], name="iw15_schedule_due")],
            },
        ),
        migrations.AddField(model_name="reportrequest", name="schedule",
            field=models.ForeignKey(to="internal_ops.reportschedule", on_delete=django.db.models.deletion.PROTECT,
                                    null=True, blank=True, related_name="requests")),
        migrations.AddField(model_name="reportrequest", name="notify_owner", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="reportrun", name="error_code", field=models.CharField(max_length=32, blank=True, default="")),
        migrations.AddIndex(model_name="reportrequest", index=models.Index(fields=["status","created_at","id"], name="iw15_request_due")),
        migrations.CreateModel(
            name="ReportArtifact",
            fields=[
                ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ("request", models.OneToOneField(to="internal_ops.reportrequest", on_delete=django.db.models.deletion.PROTECT, related_name="artifact")),
                ("run", models.OneToOneField(to="internal_ops.reportrun", on_delete=django.db.models.deletion.PROTECT, related_name="artifact")),
                ("payload", models.BinaryField(null=True, editable=False)),
                ("byte_count", models.PositiveIntegerField()),
                ("checksum", models.CharField(max_length=64)),
                ("source_digest", models.CharField(max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField()),
                ("purged_at", models.DateTimeField(null=True, blank=True)),
                ("notified_at", models.DateTimeField(null=True, blank=True)),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(condition=models.Q(byte_count__gt=0, byte_count__lte=2097152), name="iw15_artifact_size"),
                    models.CheckConstraint(condition=models.Q(payload__isnull=False,purged_at__isnull=True) |
                        models.Q(payload__isnull=True,purged_at__isnull=False), name="iw15_artifact_state"),
                    models.CheckConstraint(condition=models.Q(expires_at__gt=models.F("created_at")), name="iw15_artifact_expiry"),
                ],
                "indexes": [models.Index(fields=["purged_at","expires_at","id"], name="iw15_artifact_expire")],
            },
        ),
    ]
