from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("billing", "0007_iw3_resource_indexes")]
    operations = [
        migrations.CreateModel(
            name="SubscriptionLifecycleEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source", models.CharField(choices=[("provision", "Free provisioning"), ("customer", "Customer selection"), ("managed", "Managed assignment"), ("approval", "Approved override")], max_length=24)),
                ("previous_state", models.JSONField(default=dict)),
                ("current_state", models.JSONField()),
                ("approval_reference", models.CharField(blank=True, max_length=100)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("subscription", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="lifecycle_events", to="billing.subscription")),
            ],
            options={"ordering": ["-created_at", "-pk"], "indexes": [models.Index(fields=["subscription", "-created_at", "-id"], name="billing_life_sub_recent")]},
        ),
    ]
