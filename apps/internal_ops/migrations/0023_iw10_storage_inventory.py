from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0022_iw8_support_indexes")]
    operations = [
        migrations.CreateModel(name="StorageInventoryObservation", fields=[
            ("scope", models.CharField(max_length=64, primary_key=True, serialize=False)),
            ("started_at", models.DateTimeField()),
            ("finished_at", models.DateTimeField()),
            ("status", models.CharField(max_length=12, choices=[("complete", "Complete listing"), ("partial", "Partial listing"), ("unavailable", "Unavailable")])),
            ("pages", models.PositiveIntegerField(default=0)),
            ("payload", models.JSONField(default=dict)),
            ("reason", models.CharField(max_length=32, blank=True)),
        ], options={"constraints": [models.CheckConstraint(condition=models.Q(finished_at__gte=models.F("started_at")), name="iw10_inventory_time_order")]}),
    ]
