from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("visual_search", "0012_semantic_index_job")]
    operations = [
        migrations.AddField(model_name="semanticindexjob", name="attempts", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="semanticindexjob", name="claim_token", field=models.UUIDField(null=True, blank=True, editable=False)),
        migrations.AddField(model_name="semanticindexjob", name="started_at", field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="semanticindexjob", name="finished_at", field=models.DateTimeField(null=True, blank=True)),
    ]
