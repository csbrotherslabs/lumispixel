"""Read-only verification of the studio release's actual database objects."""
from django.apps import apps
from django.core.management.base import CommandError


MODELS = (
    "dashboard.StudioRole", "dashboard.StudioRolePermission", "dashboard.StudioRoleEvent",
    "dashboard.StudioMembership", "dashboard.PersonalAvailability",
    "dashboard.PersonalScheduleBlock", "dashboard.ProfessionalNotificationPreference",
    "dashboard.ProfessionalAssignmentEvent", "dashboard.AssignmentDirtyLink",
    "dashboard.AssignmentRecoveryCheckpoint", "galleries.GalleryMultipartUpload",
)
TRIGGER_MODELS = (
    ("clients.ClientSession", "booking"), ("galleries.Gallery", "gallery"),
    ("clients.MiniSession", "mini"), ("dashboard.ScheduleConstraint", "editing"),
)


def verify_release_schema(connection):
    if connection.vendor not in ("postgresql", "sqlite"):
        raise CommandError("Studio release verification requires PostgreSQL or SQLite.")
    introspection = connection.introspection
    failures = []
    tables = set(introspection.table_names())
    with connection.cursor() as cursor:
        for label in MODELS:
            model = apps.get_model(label)
            table = model._meta.db_table
            if table not in tables:
                failures.append("missing table " + table)
                continue
            columns = {field.name for field in introspection.get_table_description(cursor, table)}
            for field in model._meta.local_concrete_fields:
                if field.column not in columns:
                    failures.append(f"missing column {table}.{field.column}")
            constraints = introspection.get_constraints(cursor, table)
            for index in model._meta.indexes:
                actual = constraints.get(index.name, {})
                if not actual.get("index"):
                    failures.append("missing index " + index.name)
            for constraint in model._meta.constraints:
                actual = constraints.get(constraint.name, {})
                if constraint.__class__.__name__ == "UniqueConstraint":
                    if not actual.get("unique"):
                        failures.append("missing unique constraint " + constraint.name)
                elif constraint.name not in constraints:
                    failures.append("missing constraint " + constraint.name)
            for field in model._meta.local_concrete_fields:
                if field.unique and not field.primary_key and not any(
                    entry.get("unique") and entry.get("columns") == [field.column]
                    for entry in constraints.values()
                ):
                    failures.append(f"missing unique key {table}.{field.column}")

        for label, kind in TRIGGER_MODELS:
            model = apps.get_model(label)
            table = model._meta.get_field("assigned_members").remote_field.through._meta.db_table
            name = "lp_assignment_dirty_" + kind
            if table not in tables:
                failures.append("missing assignment table " + table)
                continue
            if connection.vendor == "postgresql":
                cursor.execute("""
                    SELECT t.tgenabled, p.proname, t.tgtype
                    FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid
                    WHERE t.tgrelid=to_regclass(%s) AND t.tgname=%s AND NOT t.tgisinternal
                """, [table, name])
                actual = cursor.fetchone()
                # AFTER ROW INSERT | DELETE | UPDATE = 1 + 4 + 8 + 16.
                if not actual or actual[0] not in ("O", "A") or actual[1] != name or actual[2] != 29:
                    failures.append("missing, disabled or mismatched trigger " + name)
            else:
                cursor.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name=%s", [table])
                names = {row[0] for row in cursor.fetchall()}
                for suffix in ("insert", "delete", "update"):
                    if name + "_" + suffix not in names:
                        failures.append("missing trigger " + name + "_" + suffix)
    if failures:
        raise CommandError("Studio release schema verification failed: " + "; ".join(failures))
