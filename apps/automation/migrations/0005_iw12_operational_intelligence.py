from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("automation", "0004_iw12_mixed_source_identity")]
    operations = [
        migrations.CreateModel(
            name="OperationalReconciliationState",
            fields=[
                ("key", models.CharField(primary_key=True, max_length=32, serialize=False)),
                ("started_at", models.DateTimeField()),
                ("finished_at", models.DateTimeField()),
                ("outcome", models.CharField(max_length=12, choices=[("completed", "Completed"),
                    ("degraded", "Degraded"), ("failed", "Failed")])),
            ],
        ),
        migrations.AddIndex(model_name="automationattempt", index=models.Index(fields=["started_at"], name="iw12_job_attempt_start_idx")),
        migrations.AddIndex(model_name="automationattempt", index=models.Index(fields=["finished_at"], name="iw12_job_attempt_end_idx")),
    ]
