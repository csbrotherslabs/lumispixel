from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0029_iw11_incident_governance")]
    operations = [migrations.CreateModel(name="SystemHealthRollup", fields=[
        ("id", models.BigAutoField(primary_key=True, serialize=False)),
        ("dependency", models.CharField(max_length=80)),
        ("version", models.PositiveSmallIntegerField(default=1)),
        ("grain", models.CharField(max_length=8)),
        ("period_start", models.DateTimeField()),
        ("calculated_at", models.DateTimeField()),
        ("summary", models.JSONField(default=dict)),
    ], options={"indexes": [models.Index(fields=["grain", "period_start", "id"], name="iw11_rollup_retention"), models.Index(fields=["dependency", "grain", "-period_start"], name="iw11_rollup_history")], "constraints": [models.UniqueConstraint(fields=["dependency", "version", "grain", "period_start"], name="iw11_rollup_unique"), models.CheckConstraint(condition=models.Q(grain__in=["hour", "day"]), name="iw11_rollup_grain_valid")]})]
