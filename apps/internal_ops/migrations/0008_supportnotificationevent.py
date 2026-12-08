import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0007_supportticket_customer_last_read_at")]

    operations = [
        migrations.CreateModel(
            name="SupportNotificationEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(max_length=24)),
                ("context", models.JSONField(blank=True, default=dict)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("retry", "Retry"), ("queued", "Queued"), ("failed", "Failed"), ("superseded", "Superseded")], default="pending", max_length=16)),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("max_attempts", models.PositiveIntegerField(default=5)),
                ("available_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                ("error_code", models.CharField(blank=True, max_length=100)),
                ("comment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="internal_ops.supportticketcomment")),
                ("ticket", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="notification_events", to="internal_ops.supportticket")),
            ],
            options={"indexes": [models.Index(fields=["status", "available_at"], name="support_notify_due_idx")]},
        ),
    ]
