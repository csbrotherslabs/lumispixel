import uuid
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("internal_ops", "0038_iw14_journey_events"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="GrowthPlan",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("series", models.UUIDField(default=uuid.uuid4, editable=False)),
                ("revision", models.PositiveIntegerField(default=1)),
                ("kind", models.CharField(choices=[("campaign", "Marketing campaign"), ("spend", "Marketing spend statement"),
                    ("experiment", "Experiment plan"), ("target", "Metric target"), ("initiative", "Strategic initiative")], max_length=16)),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.SET_NULL, null=True, related_name="+", to=settings.AUTH_USER_MODEL)),
                ("title", models.CharField(max_length=120)),
                ("payload", models.JSONField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=["series", "revision"], name="iw14_strategy_revision_unique"),
                    models.CheckConstraint(condition=models.Q(revision__gt=0, kind__in=["campaign", "spend", "experiment", "target", "initiative"]), name="iw14_strategy_valid"),
                ],
                "indexes": [models.Index(fields=["kind", "-created_at"], name="iw14_strategy_kind_recent")],
            },
        ),
    ]
