import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0013_photographerwebsiteequipment")]
    operations = [
        migrations.AddField(
            model_name="user",
            name="preferred_studio",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="+", to="accounts.photographerprofile"),
        ),
    ]
