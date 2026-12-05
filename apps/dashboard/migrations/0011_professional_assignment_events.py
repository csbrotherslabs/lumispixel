import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0010_personal_availability"),
        ("accounts", "0014_user_preferred_studio"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProfessionalNotificationPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("in_app", models.BooleanField(default=True)),
                ("email", models.BooleanField(default=False)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="professional_notification_preference", to="accounts.user")),
            ],
        ),
        migrations.CreateModel(
            name="ProfessionalAssignmentEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("record_kind", models.CharField(max_length=20)),
                ("record_id", models.PositiveBigIntegerField()),
                ("change", models.CharField(max_length=20)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("membership", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="professional_assignment_events", to="dashboard.studiomembership")),
                ("recipient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="professional_assignment_events", to="accounts.user")),
            ],
            options={"indexes": [models.Index(fields=["recipient", "membership", "record_kind", "record_id", "-id"], name="pro_assignment_latest")]},
        ),
    ]
