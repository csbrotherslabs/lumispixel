from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ai_engine", "0002_ai_job_usage_reservation")]
    operations = [
        migrations.AddIndex(model_name="aijob", index=models.Index(fields=["-queued_at","-id"], name="iw3_ai_job_recent_idx")),
    ]
