from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notifications", "0013_iw12_email_evidence")]
    operations = [
        migrations.AddIndex(model_name="emailattempt", index=models.Index(fields=["started_at"], name="iw12_mail_attempt_start_idx")),
        migrations.AddIndex(model_name="emailattempt", index=models.Index(fields=["finished_at"], name="iw12_mail_attempt_end_idx")),
        migrations.AddIndex(model_name="brevoemailevent", index=models.Index(fields=["received_at"], name="iw12_mail_event_received_idx")),
        migrations.AddIndex(model_name="emailintent", index=models.Index(fields=["created_at"], name="iw12_missing_intent_idx",
            condition=models.Q(delivery__isnull=True, cancelled_at__isnull=True))),
    ]
