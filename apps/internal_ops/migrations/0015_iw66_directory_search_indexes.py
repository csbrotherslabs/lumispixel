"""PostgreSQL-only managed search indexes; SQLite has functional fallback.

Concurrent index DDL avoids blocking ordinary writes during build. A failed
concurrent build can leave an invalid index; detect it on rerun. Extension
creation requires DBA permission. No extension removal on rollback.
"""
from django.db import migrations

INDEXES = (
    ("iw66_user_email_trgm", "accounts_user", "email"),
    ("iw66_user_first_trgm", "accounts_user", "first_name"),
    ("iw66_user_last_trgm", "accounts_user", "last_name"),
    ("iw66_client_name_trgm", "accounts_clientprofile", "display_name"),
    ("iw66_photo_name_trgm", "accounts_photographerprofile", "display_name"),
    ("iw66_photo_business_trgm", "accounts_photographerprofile", "business_name"),
)
STATUS_INDEX = "iw66_user_status_recent_idx"


def _create(schema_editor, name, ddl):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT i.indisvalid FROM pg_index i WHERE i.indexrelid=to_regclass(%s)", [name])
        existing = cursor.fetchone()
    if existing is not None and not existing[0]:
        raise RuntimeError(f"Invalid index {name}; DBA must inspect and drop it concurrently before retry.")
    schema_editor.execute(ddl)


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for name, table, field in INDEXES:
        # Django PostgreSQL icontains/istartswith uses UPPER(field::text).
        _create(schema_editor, name, f'CREATE INDEX CONCURRENTLY IF NOT EXISTS "{name}" ON "{table}" USING gin (UPPER("{field}"::text) gin_trgm_ops)')
    _create(schema_editor, STATUS_INDEX,
        f'CREATE INDEX CONCURRENTLY IF NOT EXISTS "{STATUS_INDEX}" ON "accounts_user" ("account_status", "date_joined" DESC, "id" DESC)')


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(f'DROP INDEX CONCURRENTLY IF EXISTS "{STATUS_INDEX}"')
        for name, _, _ in reversed(INDEXES):
            schema_editor.execute(f'DROP INDEX CONCURRENTLY IF EXISTS "{name}"')


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("internal_ops", "0014_iw65_customer_command_snapshot"),
                    ("accounts", "0015_iw3_customer_index")]
    operations = [migrations.RunPython(forwards, backwards, atomic=False)]
