from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("notifications", "0012_iw3_email_index")]
    operations = [
        migrations.CreateModel(name="EmailRecipientSuppression", fields=[
            ("recipient_hash", models.CharField(max_length=64, primary_key=True, serialize=False)),
            ("reason", models.CharField(max_length=32)),
            ("active", models.BooleanField(default=True)),
            ("source_event", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, to="notifications.brevoemailevent")),
            ("last_event_at", models.PositiveBigIntegerField(default=0)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("cleared_at", models.DateTimeField(blank=True, null=True)),
        ]),
        migrations.CreateModel(name="EmailEvidenceCursor", fields=[
            ("key", models.CharField(max_length=32, primary_key=True, serialize=False)),
            ("last_pk", models.PositiveBigIntegerField(default=0)),
            ("updated_at", models.DateTimeField(auto_now=True)),
        ]),
        migrations.AddIndex(model_name="brevoemailevent", index=models.Index(
            fields=["delivery", "provider_message_id", "event", "recipient_hash"], name="iw12_email_event_evidence_idx")),
        migrations.AddIndex(model_name="brevoemailevent", index=models.Index(
            fields=["provider_message_id", "id"], name="iw12_email_event_message_idx")),
    ]
