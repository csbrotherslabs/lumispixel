from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("galleries", "0042_gallery_cover_display")]
    operations = [
        migrations.AddIndex(model_name="gallery", index=models.Index(fields=["-storage_used","-id"], name="iw3_gallery_storage_idx")),
    ]
