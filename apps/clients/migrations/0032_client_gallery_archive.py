from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("clients", "0031_iw9_financial_indexes"),
        ("galleries", "0044_iw10_inventory_lookup"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="ClientGalleryArchive",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("archived_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ("gallery", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="galleries.gallery")),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("user", "gallery"), name="client_gallery_archive_unique")]},
        ),
    ]
