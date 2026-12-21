import re
from contextlib import contextmanager

from django.db import migrations, models


@contextmanager
def preserve_sqlite_gallery_triggers(schema_editor, table):
    """Preserve triggers while SQLite's schema editor rebuilds the gallery table.

    Triggers on the assignment through table refer to galleries_gallery, so a
    DROP/RENAME sequence would otherwise fail schema validation. Triggers attached
    directly to the rebuilt table would also be lost. Restore their exact SQL
    within the same atomic migration, without changing PostgreSQL behavior.
    """
    if schema_editor.connection.vendor != "sqlite":
        yield
        return

    pattern = re.compile(r"\b" + re.escape(table) + r"\b", re.IGNORECASE)
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "SELECT name, tbl_name, sql FROM sqlite_master "
            "WHERE type = 'trigger' AND sql IS NOT NULL ORDER BY name"
        )
        triggers = [(name, sql) for name, owner, sql in cursor.fetchall()
                    if owner == table or pattern.search(sql)]

    for name, sql in triggers:
        schema_editor.execute(
            f"DROP TRIGGER {schema_editor.quote_name(name)}", params=None
        )
    yield
    for name, sql in triggers:
        schema_editor.execute(sql, params=None)


class GalleryCoverAddField(migrations.AddField):
    """Keep existing gallery trigger definitions across forward/reverse DDL."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        if not self.allow_migrate_model(schema_editor.connection.alias, model):
            return
        with preserve_sqlite_gallery_triggers(schema_editor, model._meta.db_table):
            super().database_forwards(app_label, schema_editor, from_state, to_state)

    def database_backwards(self, app_label, schema_editor, from_state, to_state):
        model = from_state.apps.get_model(app_label, self.model_name)
        if not self.allow_migrate_model(schema_editor.connection.alias, model):
            return
        with preserve_sqlite_gallery_triggers(schema_editor, model._meta.db_table):
            super().database_backwards(app_label, schema_editor, from_state, to_state)



class Migration(migrations.Migration):
    dependencies = [("galleries", "0041_multipart_activity")]
    operations = [
        GalleryCoverAddField(
            model_name="gallery", name="cover_height",
            field=models.CharField(choices=[("compact", "Compact"), ("immersive", "Immersive"), ("fullscreen", "Full screen")], default="immersive", max_length=12),
        ),
        GalleryCoverAddField(
            model_name="gallery", name="cover_fit",
            field=models.CharField(choices=[("cover", "Fill the hero"), ("contain", "Show entire image")], default="cover", max_length=8),
        ),
    ]
