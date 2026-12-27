from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("galleries", "0047_gallery_ownership_relinquishment"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="GalleryOwnershipTransfer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(max_length=12, choices=[("pending", "Pending"), ("accepted", "Accepted"), ("declined", "Declined")], default="pending")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("responded_at", models.DateTimeField(null=True, blank=True)),
                ("request", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="transfer", to="galleries.galleryownershiprelinquishment")),
                ("replacement", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="gallery_transfer_offers", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
