from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0016_assignment_recovery_checkpoints")]
    operations = [
        migrations.AddField(model_name="assignmentrecoverycheckpoint", name="last_success_at",
            field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="assignmentrecoverycheckpoint", name="last_failure_at",
            field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="assignmentrecoverycheckpoint", name="last_error_type",
            field=models.CharField(max_length=120, blank=True, default="")),
        migrations.AddField(model_name="assignmentrecoverycheckpoint", name="last_result",
            field=models.JSONField(default=dict)),
    ]
