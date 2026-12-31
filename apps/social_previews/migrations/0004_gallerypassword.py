from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("social_previews", "0003_sharingpreference_social_watermark")]
    operations = [
        migrations.CreateModel(
            name="GalleryPassword",
            fields=[
                ("gallery", models.OneToOneField(on_delete=models.CASCADE, primary_key=True,
                    related_name="password_lock", serialize=False, to="galleries.gallery")),
                ("encoded", models.CharField(editable=False, max_length=256)),
                ("window", models.DateTimeField(editable=False, null=True)),
                ("failures", models.JSONField(default=dict, editable=False)),
            ],
        ),
    ]
