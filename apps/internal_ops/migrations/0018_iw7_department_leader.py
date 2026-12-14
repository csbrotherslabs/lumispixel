from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0017_iw653_nonempty_trigram_indexes")]

    operations = [
        migrations.AddField(
            model_name="department",
            name="leader",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="led_departments", to="internal_ops.employeeprofile",
            ),
        ),
    ]
