from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0006_approval_request")]

    operations = [
        migrations.AddField(
            model_name="supportticket",
            name="customer_last_read_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
