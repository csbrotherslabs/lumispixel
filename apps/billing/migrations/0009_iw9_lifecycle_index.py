from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("billing", "0008_subscription_lifecycle")]
    operations = [
        migrations.AddIndex(model_name="subscriptionlifecycleevent",
            index=models.Index(fields=["created_at"], name="iw9_lifecycle_date")),
    ]
