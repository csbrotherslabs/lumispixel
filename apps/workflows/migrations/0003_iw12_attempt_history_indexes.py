from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("workflows", "0002_iw12_execution_foundation")]
    operations = [
        migrations.AddIndex(model_name="workflowattempt", index=models.Index(fields=["started_at"], name="iw12_wf_attempt_start_idx")),
        migrations.AddIndex(model_name="workflowattempt", index=models.Index(fields=["finished_at"], name="iw12_wf_attempt_end_idx")),
    ]
