from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0013_iw64_customer_audit_index")]
    operations = [
        migrations.CreateModel(
            name="CustomerCommandSnapshot",
            fields=[
                ("version", models.PositiveIntegerField(primary_key=True, serialize=False)),
                ("calculated_at", models.DateTimeField(blank=True, null=True)),
                ("refresh_failed_at", models.DateTimeField(blank=True, null=True)),
                ("payload", models.JSONField(blank=True, default=dict)),
            ],
        ),
    ]
