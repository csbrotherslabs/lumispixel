from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0031_iw11_enterprise_hardening")]
    operations = [
        migrations.AddIndex(model_name="supportnotificationevent", index=models.Index(fields=["finished_at"], name="iw12_support_event_end_idx")),
    ]
