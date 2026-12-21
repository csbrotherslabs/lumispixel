"""Replace blank-heavy text GIN indexes with nonempty partial equivalents.

Create and validate every replacement before removing the old indexes.
Concurrent builds/drops are restartable; never modify the historical migration.
"""
from django.db import migrations

INDEXES = (
    ("iw66_user_first_trgm", "iw66_user_first_nonempty_trgm", "accounts_user", "first_name"),
    ("iw66_user_last_trgm", "iw66_user_last_nonempty_trgm", "accounts_user", "last_name"),
    ("iw66_client_name_trgm", "iw66_client_name_nonempty_trgm", "accounts_clientprofile", "display_name"),
    ("iw66_photo_name_trgm", "iw66_photo_name_nonempty_trgm", "accounts_photographerprofile", "display_name"),
    ("iw66_photo_business_trgm", "iw66_photo_business_nonempty_trgm", "accounts_photographerprofile", "business_name"),
)


def _build(schema_editor, name, table, field, *, partial):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT indisvalid, indisready FROM pg_index WHERE indexrelid=to_regclass(%s)", [name])
        existing = cursor.fetchone()
    if existing is not None and not all(existing):
        raise RuntimeError(f"Invalid index {name}; inspect and drop it concurrently before retry.")
    predicate = f""" WHERE "{field}" <> ''""" if partial else ""
    schema_editor.execute(
        f'CREATE INDEX CONCURRENTLY IF NOT EXISTS "{name}" ON "{table}" '
        f'USING gin (UPPER("{field}"::text) gin_trgm_ops)' + predicate)
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT indisvalid, indisready FROM pg_index WHERE indexrelid=to_regclass(%s)", [name])
        result = cursor.fetchone()
    if result is None or not all(result):
        raise RuntimeError(f"Index {name} is not valid and ready.")


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for old, new, table, field in INDEXES:
        _build(schema_editor, new, table, field, partial=True)
    for old, new, table, field in INDEXES:
        schema_editor.execute(f'DROP INDEX CONCURRENTLY IF EXISTS "{old}"')


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for old, new, table, field in INDEXES:
        _build(schema_editor, old, table, field, partial=False)
    for old, new, table, field in INDEXES:
        schema_editor.execute(f'DROP INDEX CONCURRENTLY IF EXISTS "{new}"')


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("internal_ops", "0016_iw611_segments_iw612_notes")]
    operations = [migrations.RunPython(forwards, backwards, atomic=False)]
