from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0009_support_hardening")]
    operations = [
        migrations.AddIndex(model_name="internalauditevent", index=models.Index(fields=["-created_at","-id"], name="iw3_audit_recent_idx")),
        migrations.AddIndex(model_name="internalauditevent", index=models.Index(fields=["target_id","-created_at","-id"], name="iw3_audit_target_idx")),
        migrations.AddIndex(model_name="approvalrequest", index=models.Index(fields=["-created_at","-id"], name="iw3_approval_recent_idx")),
        migrations.AddIndex(model_name="systemalert", index=models.Index(fields=["-last_seen_at","-id"], name="iw3_alert_recent_idx")),
    ]
