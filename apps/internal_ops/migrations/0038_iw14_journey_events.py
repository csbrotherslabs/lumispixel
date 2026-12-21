from django.db import migrations, models

KINDS = ["gallery.created","crm.lead_created","crm.client_created","workspace.signup","workspace.enabled","owner.verified","workspace.onboarding_completed","gallery.upload_finalized"]
CHOICES = [("gallery.created", "Gallery created"), ("crm.lead_created", "CRM lead created"), ("crm.client_created", "CRM client created"), ("workspace.signup", "New photographer signup"), ("workspace.enabled", "Existing account enabled workspace"), ("owner.verified", "Owner email verified"), ("workspace.onboarding_completed", "Workspace onboarding completed"), ("gallery.upload_finalized", "Gallery image upload finalized")]


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0037_iw14_event_foundation")]
    operations = [
        migrations.RemoveConstraint(model_name="productevent", name="iw14_event_kind_valid"),
        migrations.RemoveConstraint(model_name="productevent", name="iw14_event_version_valid"),
        migrations.RemoveConstraint(model_name="productworkspaceday", name="iw14_workspace_day_valid"),
        migrations.AlterField(model_name="productevent", name="kind", field=models.CharField(choices=CHOICES, max_length=32)),
        migrations.AlterField(model_name="productworkspaceday", name="kind", field=models.CharField(choices=CHOICES, max_length=32)),
        migrations.AddConstraint(model_name="productevent", constraint=models.CheckConstraint(condition=models.Q(kind__in=KINDS), name="iw14_event_kind_valid")),
        migrations.AddConstraint(model_name="productevent", constraint=models.CheckConstraint(condition=models.Q(policy_version=1) & (models.Q(schema_version=1, kind__in=KINDS[:3]) | models.Q(schema_version=2, kind__in=KINDS[3:])), name="iw14_event_version_valid")),
        migrations.AddConstraint(model_name="productworkspaceday", constraint=models.CheckConstraint(condition=models.Q(event_count__gt=0, kind__in=KINDS), name="iw14_workspace_day_valid")),
    ]
