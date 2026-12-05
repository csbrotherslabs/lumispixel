from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("galleries", "0041_multipart_activity")]
    operations = [
        migrations.AddField(
            model_name="gallery", name="cover_height",
            field=models.CharField(choices=[("compact", "Compact"), ("immersive", "Immersive"), ("fullscreen", "Full screen")], default="immersive", max_length=12),
        ),
        migrations.AddField(
            model_name="gallery", name="cover_fit",
            field=models.CharField(choices=[("cover", "Fill the hero"), ("contain", "Show entire image")], default="cover", max_length=8),
        ),
    ]
