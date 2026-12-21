from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0011_professional_assignment_events")]
    operations = [
        migrations.AddField(model_name="professionalassignmentevent", name="state_fingerprint",
            field=models.CharField(max_length=64, blank=True, default="")),
        migrations.AddField(model_name="professionalassignmentevent", name="email_expected",
            field=models.BooleanField(default=False)),
    ]
