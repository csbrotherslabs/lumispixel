from django.db import migrations, models
from django.db.models import F, Q
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("ai_engine", "0003_iw3_job_index"), ("visual_search", "0013_iw10_semantic_attempt_fields")]
    operations = [
        migrations.CreateModel(
            name="ProcessingAttempt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sequence", models.PositiveIntegerField()),
                ("started_at", models.DateTimeField()),
                ("observed_at", models.DateTimeField()),
                ("ended_at", models.DateTimeField(null=True, blank=True)),
                ("outcome", models.CharField(max_length=16, choices=[("active", "Active"), ("completed", "Completed"), ("failed", "Failed"), ("retry", "Retry scheduled"), ("cancelled", "Cancelled"), ("interrupted", "Interrupted / superseded")], default="active")),
                ("gallery_job", models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.CASCADE, related_name="observed_attempts", to="ai_engine.aijob")),
                ("face_job", models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.CASCADE, related_name="observed_attempts", to="visual_search.faceindexjob")),
                ("semantic_job", models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.CASCADE, related_name="observed_attempts", to="visual_search.semanticindexjob")),
            ],
            options={"indexes": [models.Index(fields=["-started_at", "-id"], name="iw10_attempt_recent")],
                "constraints": [
                    models.CheckConstraint(condition=(Q(gallery_job__isnull=False, face_job__isnull=True, semantic_job__isnull=True) | Q(gallery_job__isnull=True, face_job__isnull=False, semantic_job__isnull=True) | Q(gallery_job__isnull=True, face_job__isnull=True, semantic_job__isnull=False)), name="iw10_attempt_one_source"),
                    models.CheckConstraint(condition=Q(sequence__gte=1), name="iw10_attempt_positive_seq"),
                    models.CheckConstraint(condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")), name="iw10_attempt_time_order"),
                    models.CheckConstraint(condition=(Q(outcome__in=["active", "interrupted"], ended_at__isnull=True) | Q(outcome__in=["completed", "failed", "retry", "cancelled"], ended_at__isnull=False)), name="iw10_attempt_outcome_time"),
                    models.UniqueConstraint(fields=["gallery_job", "sequence"], name="iw10_gallery_attempt_seq"),
                    models.UniqueConstraint(fields=["face_job", "sequence"], name="iw10_face_attempt_seq"),
                    models.UniqueConstraint(fields=["semantic_job", "sequence"], name="iw10_semantic_attempt_seq"),
                ]}),
        migrations.CreateModel(name="WorkerObservation", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("observed_at", models.DateTimeField()),
            ("status", models.CharField(max_length=16, choices=[("observed", "Observed"), ("unavailable", "Unavailable")])),
            ("responding_workers", models.PositiveIntegerField(null=True, blank=True)),
            ("default_queue_workers", models.PositiveIntegerField(null=True, blank=True)),
            ("visual_queue_workers", models.PositiveIntegerField(null=True, blank=True)),
            ("dedicated_queues", models.BooleanField(default=False)),
        ]),
    ]
