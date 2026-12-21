from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0014_explicit_role_authorization")]
    operations = [
        migrations.AddField(model_name="professionalassignmentevent", name="in_app_expected",
            field=models.BooleanField(default=False)),
        migrations.AddField(model_name="professionalassignmentevent", name="recipient_email_key",
            field=models.CharField(max_length=64, blank=True, default="")),
    ]
