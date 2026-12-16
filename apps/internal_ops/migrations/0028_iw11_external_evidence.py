from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0027_iw11_dependency_evidence")]
    operations = [
        migrations.AddField(model_name="monitoringrun", name="evidence_digest",
            field=models.CharField(max_length=64, blank=True, default="")),
        migrations.RemoveConstraint(model_name="monitoringrun", name="iw11_run_kind_valid"),
        migrations.AddConstraint(model_name="monitoringrun", constraint=models.CheckConstraint(
            condition=models.Q(kind__in=["scheduled", "manual", "command", "external"]),
            name="iw11_run_kind_valid")),
    ]
