from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("galleries", "0043_iw3_storage_index")]
    operations = [
        migrations.AddIndex(model_name="galleryphoto", index=models.Index(fields=["file"], name="iw10_photo_file_idx")),
    ]
