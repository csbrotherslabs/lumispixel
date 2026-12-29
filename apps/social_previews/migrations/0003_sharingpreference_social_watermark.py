from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("social_previews", "0002_sharingpreference")]
    operations = [
        migrations.AddField(
            model_name="sharingpreference",
            name="social_watermark",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
