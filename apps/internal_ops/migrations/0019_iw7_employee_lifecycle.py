from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0018_iw7_department_leader")]

    operations = [
        migrations.AddField(model_name="employeeprofile", name="onboarding_acknowledged_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="employeeprofile", name="password_setup_completed_at",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="employeeprofile", name="access_revision",
                            field=models.PositiveBigIntegerField(default=0)),
    ]
