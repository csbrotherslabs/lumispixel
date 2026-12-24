from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class AddOwnershipRevision(migrations.AddField):
    """Keep cross-table assignment triggers intact during SQLite upgrades."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        if schema_editor.connection.vendor != "sqlite":
            return super().database_forwards(app_label, schema_editor, from_state, to_state)
        model = to_state.apps.get_model(app_label, self.model_name)
        if self.allow_migrate_model(schema_editor.connection.alias, model):
            # SQLite supports a constant default in place. A table rebuild
            # temporarily invalidates triggers on other tables that read Gallery.
            table = schema_editor.quote_name(model._meta.db_table)
            schema_editor.execute(
                f'ALTER TABLE {table} ADD COLUMN "ownership_revision" bigint unsigned '
                'NOT NULL DEFAULT 0 CHECK ("ownership_revision" >= 0)'
            )


class Migration(migrations.Migration):
    dependencies = [("galleries", "0045_gallery_client_owner"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        AddOwnershipRevision(model_name="gallery", name="ownership_revision", field=models.PositiveBigIntegerField(default=0)),
        migrations.CreateModel(
            name="GalleryOwnershipNomination",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("pending", "Pending"), ("accepted", "Accepted"), ("declined", "Declined")], default="pending", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("responded_at", models.DateTimeField(blank=True, null=True)),
                ("gallery", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ownership_nominations", to="galleries.gallery")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="gallery_owner_nominations", to=settings.AUTH_USER_MODEL)),
                ("nominated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("gallery", "user"), name="gallery_owner_nomination_unique")]},
        ),
    ]
