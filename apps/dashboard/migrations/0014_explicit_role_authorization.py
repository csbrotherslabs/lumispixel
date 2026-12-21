from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0013_assignment_transition_key")]
    operations = [
        migrations.AddField(model_name="studiorole", name="explicit_authorization", field=models.BooleanField(default=False)),
    ]
