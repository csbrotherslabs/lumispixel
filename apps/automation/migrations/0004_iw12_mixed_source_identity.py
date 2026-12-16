"""Preserve native UUID/integer identities in the exception projection."""
from uuid import UUID

from django.db import migrations, models


def normalize_existing(apps, schema_editor):
    alias = schema_editor.connection.alias
    Exception = apps.get_model("automation", "OperationalException")
    Cursor = apps.get_model("automation", "ExceptionScanCursor")
    # Migration 0003 could only store UUIDs whose integer representation fit
    # in a bigint. Recover those rare valid records without losing history.
    for row in Exception.objects.using(alias).filter(source="business.account_verification").iterator(chunk_size=500):
        row.source_id = str(UUID(int=int(row.source_id)))
        row.save(using=alias, update_fields=["source_id"])
    # Safe to replay discovery; findings are unique by source and source ID.
    # Reset only navigation state, preserving the last completed timestamp.
    Cursor.objects.using(alias).update(last_pk="")


class Migration(migrations.Migration):
    dependencies = [("automation", "0003_iw12_exception_governance")]
    operations = [
        migrations.AlterField(model_name="operationalexception", name="source_id",
                              field=models.CharField(max_length=64)),
        migrations.AlterField(model_name="exceptionscancursor", name="last_pk",
                              field=models.CharField(blank=True, default="", max_length=64)),
        # No lossy reverse conversion to bigint after UUID findings exist.
        migrations.RunPython(normalize_existing),
    ]
