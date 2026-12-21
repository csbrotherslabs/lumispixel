from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0011_iw5_intelligence")]
    operations = [
        migrations.CreateModel(
            name="MetricAggregationLease",
            fields=[
                ("key", models.CharField(max_length=32, primary_key=True, serialize=False)),
                ("last_slot", models.DateTimeField(blank=True, null=True)),
                ("last_success_at", models.DateTimeField(blank=True, null=True)),
                ("last_error_code", models.CharField(blank=True, default="", max_length=40)),
            ],
        ),
    ]
