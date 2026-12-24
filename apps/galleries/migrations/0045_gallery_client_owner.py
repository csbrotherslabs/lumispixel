from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("galleries", "0044_iw10_inventory_lookup"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="GalleryClientOwner",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("designated_at", models.DateTimeField(auto_now_add=True)),
                ("gallery", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="client_owners", to="galleries.gallery")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="gallery_ownerships", to=settings.AUTH_USER_MODEL)),
                ("designated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("gallery", "user"), name="gallery_client_owner_unique")]},
        ),
    ]
