from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [("automation", "0002_iw12_execution_foundation"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="ExceptionScanCursor", fields=[
            ("source", models.CharField(max_length=64, primary_key=True, serialize=False)),
            ("last_pk", models.PositiveBigIntegerField(default=0)),
            ("last_completed_at", models.DateTimeField(blank=True, null=True)),
        ]),
        migrations.CreateModel(name="OperationalException", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("source", models.CharField(max_length=64)),
            ("source_id", models.PositiveBigIntegerField()),
            ("code", models.CharField(max_length=64)),
            ("evidence", models.CharField(default="observed", max_length=64)),
            ("status", models.CharField(choices=[("open", "Open"), ("acknowledged", "Acknowledged"), ("resolved", "Resolved")], default="open", max_length=16)),
            ("first_seen_at", models.DateTimeField(default=django.utils.timezone.now)),
            ("last_checked_at", models.DateTimeField(default=django.utils.timezone.now)),
            ("acknowledged_at", models.DateTimeField(blank=True, null=True)),
            ("resolved_at", models.DateTimeField(blank=True, null=True)),
            ("assigned_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="automation_exceptions", to=settings.AUTH_USER_MODEL)),
        ], options={"constraints": [models.UniqueConstraint(fields=("source", "source_id"), name="iw12_exception_source_unique")],
                    "indexes": [models.Index(fields=["status", "last_checked_at", "id"], name="iw12_exception_refresh_idx"),
                                models.Index(fields=["-first_seen_at", "-id"], name="iw12_exception_recent_idx")]}),
    ]
