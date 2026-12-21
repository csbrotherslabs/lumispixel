from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("galleries", "0040_draft_gallery_invitees")]
    operations = [
        migrations.AddField(model_name="gallerymultipartupload", name="last_activity_at",
            field=models.DateTimeField(blank=True, null=True)),
    ]
