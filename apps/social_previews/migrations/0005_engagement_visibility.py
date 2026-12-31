from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("social_previews", "0004_gallerypassword")]
    operations = [
        migrations.AddField(
            model_name="sharingpreference",
            name="engagement_visibility",
            field=models.JSONField(default=dict, blank=True),
        ),
    ]
