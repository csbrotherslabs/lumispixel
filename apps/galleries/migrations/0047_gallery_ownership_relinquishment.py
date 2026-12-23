from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("galleries", "0046_gallery_ownership_nomination"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="GalleryOwnershipRelinquishment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ownership_revision", models.PositiveBigIntegerField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("gallery", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ownership_relinquishments", to="galleries.gallery")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("gallery", "user", "ownership_revision"), name="gallery_relinquishment_revision_unique")]},
        ),
    ]
