from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0021_iw8_reply_templates")]
    operations = [
        migrations.AddIndex(model_name="supportticket", index=models.Index(fields=["-created_at","-id"], name="support_created_keyset_idx")),
        migrations.AddIndex(model_name="supportticket", index=models.Index(fields=["assignee","queue","-updated_at","-id"], name="support_owner_recent_idx")),
        migrations.AddIndex(model_name="supportticket", index=models.Index(fields=["resolved_at","id"], name="support_final_resolved_idx", condition=models.Q(status__in=("resolved","closed"),resolved_at__isnull=False))),
        migrations.AddIndex(model_name="supportticket", index=models.Index(fields=["due_at","id"], name="support_active_due_idx", condition=~models.Q(status__in=("resolved","closed")) & models.Q(due_at__isnull=False))),
        migrations.AddIndex(model_name="supportslaclock", index=models.Index(fields=["completed_at","kind"], name="support_sla_complete_idx", condition=models.Q(completed_at__isnull=False))),
        migrations.AddIndex(model_name="supportnotificationevent", index=models.Index(fields=["available_at","id"], name="support_event_due_order_idx", condition=models.Q(status__in=("pending","retry")))),
    ]
