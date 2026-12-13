"""PostgreSQL monotonic session generation: stale full saves fail closed.

Not a complete account-state writer policy. Never activate lifecycle solely
because this trigger exists. No SQL trigger on lightweight SQLite.
"""
from django.db import migrations

def forwards(apps,schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute("""
        CREATE FUNCTION iw615_guard_session_generation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.session_generation < OLD.session_generation THEN
                RAISE EXCEPTION 'Session generation cannot decrease' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    schema_editor.execute("""
        CREATE TRIGGER iw615_session_generation_monotonic
        BEFORE UPDATE OF session_generation ON accounts_user
        FOR EACH ROW EXECUTE FUNCTION iw615_guard_session_generation();
    """)

def backwards(apps,schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("DROP TRIGGER IF EXISTS iw615_session_generation_monotonic ON accounts_user")
        schema_editor.execute("DROP FUNCTION IF EXISTS iw615_guard_session_generation()")

class Migration(migrations.Migration):
    dependencies=[("accounts","0016_user_session_generation")]
    operations=[migrations.RunPython(forwards,backwards)]
