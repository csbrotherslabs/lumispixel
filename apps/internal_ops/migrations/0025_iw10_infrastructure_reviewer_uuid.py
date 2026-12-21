"""Correct the new reviewer identifiers without discarding existing evidence."""
from django.db import migrations, models


REVIEWED_MODELS = ("InfrastructureRateCard", "InfrastructureCostRecord", "InfrastructureAllocationRun")


def require_empty_evidence(apps, schema_editor):
    alias = schema_editor.connection.alias
    tables = [apps.get_model("internal_ops", name) for name in REVIEWED_MODELS]
    if schema_editor.connection.vendor == "postgresql":
        # Prevent a concurrent import between the empty-table check and DDL.
        quoted = ", ".join(schema_editor.quote_name(model._meta.db_table) for model in tables)
        schema_editor.execute(f"LOCK TABLE {quoted} IN ACCESS EXCLUSIVE MODE")
    if any(model.objects.using(alias).exists() for model in tables):
        raise RuntimeError(
            "Infrastructure reviewer UUID migration requires empty evidence tables. "
            "Existing evidence must be reconciled to verified reviewer UUIDs before migration. "
            "Do not delete the evidence."
        )


class Migration(migrations.Migration):
    atomic = True
    dependencies = [("internal_ops", "0024_iw10_infrastructure_economics")]
    operations = [
        # Deliberately irreversible: UUID audit identifiers cannot safely become bigint.
        migrations.RunPython(require_empty_evidence),
        migrations.RemoveField(model_name="infrastructureratecard", name="reviewed_by_id"),
        migrations.AddField(model_name="infrastructureratecard", name="reviewed_by_id", field=models.UUIDField()),
        migrations.RemoveField(model_name="infrastructurecostrecord", name="reviewed_by_id"),
        migrations.AddField(model_name="infrastructurecostrecord", name="reviewed_by_id", field=models.UUIDField()),
        migrations.RemoveField(model_name="infrastructureallocationrun", name="reviewed_by_id"),
        migrations.AddField(model_name="infrastructureallocationrun", name="reviewed_by_id", field=models.UUIDField()),
    ]
