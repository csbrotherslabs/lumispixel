from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0012_assignment_delivery_evidence")]
    operations = [
        migrations.AddField(model_name="professionalassignmentevent", name="transition_key",
            field=models.CharField(max_length=64, null=True, blank=True, unique=True)),
    ]
