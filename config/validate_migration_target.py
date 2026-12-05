"""Verify the rehearsal target before running any schema-changing command."""
import os
from getpass import getpass
import sys

def main():
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_migration_validation"
    os.environ["LUMISPIXEL_MIGRATION_VALIDATION"] = "1"
    if not os.environ.get("LUMISPIXEL_MIGRATION_DB_PASSWORD"):
        os.environ["LUMISPIXEL_MIGRATION_DB_PASSWORD"] = getpass("Local migration database password: ")
    import django
    django.setup()
    from django.conf import settings
    from django.db import connection
    from django.core.management import call_command
    if (settings.GALLERY_STORAGE_BACKEND != "local"
            or settings.USER_UPLOAD_STORAGE_BACKEND != "local"
            or settings.CELERY_BROKER_URL != "memory://"
            or settings.EMAIL_BACKEND != "django.core.mail.backends.locmem.EmailBackend"
            or settings.VISUAL_SEARCH_DATABASE_URL or settings.BREVO_API_KEY
            or settings.B2_ACCESS_KEY_ID or settings.B2_SITE_ACCESS_KEY_ID
            or settings.B2_PRIVATE_UPLOAD_ACCESS_KEY_ID):
        raise RuntimeError("External infrastructure isolation failed.")
    with connection.cursor() as cursor:
        cursor.execute("""SELECT current_database(), current_user, inet_server_port(),
            current_setting('server_version_num')::int, inet_server_addr()::text,
            rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls
            FROM pg_roles WHERE rolname=current_user""")
        row = cursor.fetchone()
        if (row[:3] != ("lumispixel_migration_validation", "lumispixel_migration_user", 5433)
                or row[3] // 10000 != 18 or row[4] not in ("127.0.0.1/32", "127.0.0.1")
                or any(row[5:])):
            raise RuntimeError("Unexpected database identity or privileges.")
        cursor.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
        print("Public tables:", cursor.fetchone()[0])
    print("PASS: PostgreSQL 18 local target and infrastructure isolation")
    args = sys.argv[1:]
    if args == ["plan"]:
        call_command("migrate", plan=True)
    elif args:
        raise SystemExit("Only read-only validation or plan is supported.")

if __name__ == "__main__":
    main()
