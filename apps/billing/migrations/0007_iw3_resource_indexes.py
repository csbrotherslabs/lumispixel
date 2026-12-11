from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("billing", "0006_refresh_paid_plan_pricing")]
    operations = [
        migrations.AddIndex(model_name="subscription", index=models.Index(fields=["-created_at","-id"], name="iw3_subscription_recent_idx")),
        migrations.AddIndex(model_name="aiusagetransaction", index=models.Index(fields=["-created_at","-id"], name="iw3_ai_ledger_recent_idx")),
    ]
