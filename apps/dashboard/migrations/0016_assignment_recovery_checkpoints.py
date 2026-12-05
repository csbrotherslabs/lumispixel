from django.db import migrations, models


KINDS = (
    ("clients", "ClientSession", "booking", "photographer"),
    ("galleries", "Gallery", "gallery", "photographer"),
    ("clients", "MiniSession", "mini", "photographer"),
    ("dashboard", "ScheduleConstraint", "editing", "studio"),
)


def specifications(apps, schema_editor):
    quote = schema_editor.quote_name
    dirty = quote(apps.get_model("dashboard", "AssignmentDirtyLink")._meta.db_table)
    for app, name, kind, owner in KINDS:
        model = apps.get_model(app, name)
        relation = model._meta.get_field("assigned_members")
        through = relation.remote_field.through
        source = quote(through._meta.get_field(relation.m2m_field_name()).column)
        member = quote(through._meta.get_field(relation.m2m_reverse_field_name()).column)
        table = quote(through._meta.db_table)
        parent = quote(model._meta.db_table)
        pk = quote(model._meta.pk.column)
        studio = quote(model._meta.get_field(owner).column)
        yield kind, table, parent, pk, studio, source, member, dirty


def install(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    if vendor not in ("postgresql", "sqlite"):
        raise RuntimeError("Assignment recovery requires PostgreSQL or SQLite.")
    for kind, table, parent, pk, studio, source, member, dirty in specifications(apps, schema_editor):
        def insert(row):
            clock = "clock_timestamp()" if vendor == "postgresql" else "STRFTIME('%Y-%m-%d %H:%M:%f','NOW')"
            return f"""
                INSERT INTO {dirty} (record_kind, record_id, membership_id, studio_id, revision, updated_at)
                SELECT '{kind}', {row}.{source}, {row}.{member}, p.{studio}, 1, {clock}
                FROM {parent} p WHERE p.{pk} = {row}.{source}
                ON CONFLICT (record_kind, record_id, membership_id, studio_id)
                DO UPDATE SET revision = {dirty}.revision + 1, updated_at = excluded.updated_at;
            """
        prefix = "lp_assignment_dirty_" + kind
        if vendor == "postgresql":
            schema_editor.execute(f"""
                CREATE FUNCTION {prefix}() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF TG_OP IN ('DELETE', 'UPDATE') THEN {insert("OLD")} END IF;
                    IF TG_OP IN ('INSERT', 'UPDATE') THEN {insert("NEW")} END IF;
                    RETURN NULL;
                END;
                $$;
            """)
            schema_editor.execute(f"CREATE TRIGGER {prefix} AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION {prefix}()")
        else:
            for event, body in (("INSERT", insert("NEW")), ("DELETE", insert("OLD")), ("UPDATE", insert("OLD") + insert("NEW"))):
                schema_editor.execute(f"CREATE TRIGGER {prefix}_{event.lower()} AFTER {event} ON {table} BEGIN {body} END", params=None)


def uninstall(apps, schema_editor):
    for kind, table, *_ in specifications(apps, schema_editor):
        prefix = "lp_assignment_dirty_" + kind
        if schema_editor.connection.vendor == "postgresql":
            schema_editor.execute(f"DROP TRIGGER IF EXISTS {prefix} ON {table}")
            schema_editor.execute(f"DROP FUNCTION IF EXISTS {prefix}()")
        elif schema_editor.connection.vendor == "sqlite":
            for event in ("insert", "delete", "update"):
                schema_editor.execute(f"DROP TRIGGER IF EXISTS {prefix}_{event}")


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0015_assignment_recovery_evidence"),
        ("clients", "0029_clientsession_event_title"),
        ("galleries", "0040_draft_gallery_invitees"),
    ]
    operations = [
        migrations.CreateModel(name="AssignmentDirtyLink", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("record_kind", models.CharField(max_length=20)),
            ("record_id", models.PositiveBigIntegerField()),
            ("membership_id", models.PositiveBigIntegerField()),
            ("studio_id", models.PositiveBigIntegerField()),
            ("revision", models.PositiveBigIntegerField(default=1)),
            ("updated_at", models.DateTimeField()),
        ], options={
            "constraints": [models.UniqueConstraint(fields=("record_kind", "record_id", "membership_id", "studio_id"), name="assignment_dirty_link_unique")],
            "indexes": [models.Index(fields=("studio_id", "updated_at"), name="assignment_dirty_studio_time")],
        }),
        migrations.CreateModel(name="AssignmentRecoveryCheckpoint", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("key", models.CharField(max_length=80, unique=True)),
            ("cutover", models.DateTimeField()),
            ("cursors", models.JSONField(default=dict)),
            ("lease_token", models.CharField(max_length=64, blank=True, default="")),
            ("lease_until", models.DateTimeField(null=True, blank=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
        ]),
        migrations.RunPython(install, uninstall),
    ]
