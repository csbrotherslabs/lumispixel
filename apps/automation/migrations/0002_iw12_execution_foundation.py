from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("automation", "0001_initial")]
    operations = [
        migrations.AddField(model_name="automationjob", name="claimed_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="automationjob", name="manual_recoveries", field=models.PositiveSmallIntegerField(default=0)),
        migrations.AlterField(model_name="automationjob", name="status", field=models.CharField(choices=[
            ("pending", "Pending"), ("retry", "Retry"), ("running", "Running"),
            ("succeeded", "Succeeded"), ("failed", "Failed")], default="pending", max_length=16)),
        migrations.AlterField(model_name="automationattempt", name="finished_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddIndex(model_name="automationjob", index=models.Index(fields=["status", "claimed_at", "id"], name="iw12_job_claim_idx")),
    ]
