import django.db.models.deletion
from django.db import migrations, models


KINDS = ["gallery.created", "crm.lead_created", "crm.client_created"]
CHOICES = [("gallery.created", "Gallery created"), ("crm.lead_created", "CRM lead created"),
           ("crm.client_created", "CRM client created")]


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0036_iw13_governance")]
    operations = [
        migrations.CreateModel(
            name="ProductEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="accounts.photographerprofile")),
                ("kind", models.CharField(choices=CHOICES, max_length=32)),
                ("schema_version", models.PositiveSmallIntegerField(default=1)),
                ("policy_version", models.PositiveSmallIntegerField(default=1)),
                ("source_digest", models.CharField(editable=False, max_length=64, unique=True)),
                ("occurred_at", models.DateTimeField()),
                ("received_at", models.DateTimeField(auto_now_add=True)),
                ("projected_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(condition=models.Q(kind__in=KINDS), name="iw14_event_kind_valid"),
                    models.CheckConstraint(condition=models.Q(schema_version=1, policy_version=1), name="iw14_event_version_valid"),
                    models.CheckConstraint(condition=models.Q(occurred_at__lte=models.F("received_at")), name="iw14_event_time_order"),
                    models.CheckConstraint(condition=models.Q(projected_at__isnull=True) | models.Q(projected_at__gte=models.F("received_at")), name="iw14_event_project_order"),
                ],
                "indexes": [
                    models.Index(fields=["id"], condition=models.Q(projected_at__isnull=True), name="iw14_event_pending_idx"),
                    models.Index(fields=["occurred_at", "projected_at"], name="iw14_event_period_idx"),
                    models.Index(fields=["workspace", "occurred_at"], name="iw14_event_workspace_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="ProductWorkspaceDay",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to="accounts.photographerprofile")),
                ("day", models.DateField()),
                ("kind", models.CharField(choices=CHOICES, max_length=32)),
                ("event_count", models.PositiveBigIntegerField()),
                ("updated_at", models.DateTimeField()),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=["workspace", "day", "kind"], name="iw14_workspace_day_kind_unique"),
                    models.CheckConstraint(condition=models.Q(event_count__gt=0, kind__in=KINDS), name="iw14_workspace_day_valid"),
                ],
                "indexes": [models.Index(fields=["day", "workspace"], name="iw14_day_workspace_idx")],
            },
        ),
    ]
