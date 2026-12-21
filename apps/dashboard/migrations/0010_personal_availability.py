import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0009_studio_access_roles"),
        ("accounts", "0014_user_preferred_studio"),
    ]

    operations = [
        migrations.CreateModel(
            name="PersonalAvailability",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("timezone_name", models.CharField(blank=True, default="", max_length=64)),
                ("working_days", models.JSONField(blank=True, default=list)),
                ("working_hours_start", models.TimeField(blank=True, null=True)),
                ("working_hours_end", models.TimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="personal_availability", to="accounts.user")),
            ],
        ),
        migrations.CreateModel(
            name="PersonalScheduleBlock",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("blocked", "Blocked time"), ("vacation", "Vacation"), ("editing", "Editing time")], max_length=12)),
                ("title", models.CharField(max_length=180)),
                ("starts_at", models.DateTimeField()),
                ("ends_at", models.DateTimeField()),
                ("blocks_booking", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="personal_schedule_blocks", to="accounts.user")),
            ],
            options={
                "ordering": ("starts_at", "pk"),
                "indexes": [models.Index(fields=["user", "starts_at"], name="personal_block_user_start")],
                "constraints": [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="personal_block_positive")],
            },
        ),
    ]
