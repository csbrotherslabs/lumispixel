from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("galleries", "0054_governed_gallery_execution")]
    operations = [
        migrations.AddField(
            model_name="gallerydeletionrequest",
            name="asset_scope",
            field=models.JSONField(editable=False, null=True),
        ),
    ]
