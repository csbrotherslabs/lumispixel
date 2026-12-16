from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("workflows", "0001_initial")]
    operations = [
        migrations.AddField(model_name="automationexecution", name="attempts", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="automationexecution", name="max_attempts", field=models.PositiveIntegerField(default=6)),
        migrations.AddField(model_name="automationexecution", name="available_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AlterField(model_name="automationexecution", name="status", field=models.CharField(choices=[
            ("queued", "Queued"), ("running", "Running"), ("retry", "Retry scheduled"),
            ("succeeded", "Succeeded"), ("skipped", "Skipped"), ("failed", "Failed")], default="queued", max_length=16)),
        migrations.AddIndex(model_name="automationexecution", index=models.Index(fields=["status", "available_at", "id"], name="iw12_workflow_due_idx")),
        migrations.AddIndex(model_name="automationexecution", index=models.Index(fields=["status", "started_at", "id"], name="iw12_workflow_claim_idx")),
        migrations.CreateModel(name="WorkflowAttempt", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("number", models.PositiveIntegerField()),
            ("started_at", models.DateTimeField()),
            ("finished_at", models.DateTimeField(blank=True, null=True)),
            ("outcome", models.CharField(default="running", max_length=16)),
            ("error_code", models.CharField(blank=True, max_length=100)),
            ("execution", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="attempt_history", to="workflows.automationexecution")),
        ], options={"constraints": [models.UniqueConstraint(fields=("execution", "number"), name="iw12_workflow_attempt_unique")]}),
    ]
