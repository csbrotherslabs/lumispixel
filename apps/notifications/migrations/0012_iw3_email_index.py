from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0011_attempt_provider")]
    operations = [
        migrations.AddIndex(model_name="emaildelivery", index=models.Index(fields=["-created_at","-id"], name="iw3_email_recent_idx")),
    ]
