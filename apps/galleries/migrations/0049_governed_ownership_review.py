from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("galleries", "0048_gallery_ownership_transfer"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(
            model_name="galleryownershiprelinquishment", name="status",
            field=models.CharField(max_length=12, choices=[
                ("pending", "Pending review"), ("withdrawn", "Withdrawn"),
                ("rejected", "Rejected"), ("executed", "Executed")], default="pending"),
        ),
        migrations.AddField(
            model_name="galleryownershiprelinquishment", name="closed_at",
            field=models.DateTimeField(null=True, blank=True),
        ),
        migrations.AddField(
            model_name="galleryownershiprelinquishment", name="closed_by",
            field=models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL,
                                    related_name="+", to=settings.AUTH_USER_MODEL),
        ),
        migrations.RemoveConstraint(
            model_name="galleryownershiprelinquishment", name="gallery_relinquishment_revision_unique",
        ),
        migrations.AddConstraint(
            model_name="galleryownershiprelinquishment",
            constraint=models.UniqueConstraint(fields=("gallery", "user", "ownership_revision"),
                condition=models.Q(status="pending"), name="gallery_relinquishment_pending_unique"),
        ),
    ]
