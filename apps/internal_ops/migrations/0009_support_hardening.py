from django.db import migrations, models
import apps.internal_ops.models
import apps.internal_ops.support_storage


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0008_supportnotificationevent")]

    operations = [
        migrations.AlterField(model_name="supportticketattachment", name="file",
            field=models.FileField(upload_to=apps.internal_ops.models.support_attachment_upload_to,
                storage=apps.internal_ops.support_storage.SupportAttachmentStorage())),
        migrations.AddField(model_name="supportticket", name="customer_last_read_comment_id",
            field=models.PositiveBigIntegerField(null=True, blank=True, editable=False)),
        migrations.AddField(model_name="supportticket", name="submission_nonce",
            field=models.CharField(max_length=32, null=True, blank=True, editable=False)),
        migrations.AddField(model_name="supportticketcomment", name="submission_nonce",
            field=models.CharField(max_length=32, null=True, blank=True, editable=False)),
        migrations.AddConstraint(model_name="supportticket", constraint=models.UniqueConstraint(
            fields=("requester", "submission_nonce"), name="support_intake_nonce_unique")),
        migrations.AddConstraint(model_name="supportticketcomment", constraint=models.UniqueConstraint(
            fields=("ticket", "submission_nonce"), name="support_reply_nonce_unique")),
        migrations.AddIndex(model_name="supportticket", index=models.Index(
            fields=["requester", "-updated_at", "-id"], name="support_ticket_activity_idx")),
        migrations.AddIndex(model_name="supportticket", index=models.Index(
            fields=["-updated_at", "-id"], name="support_ticket_recent_idx")),
        migrations.AddIndex(model_name="supportticketcomment", index=models.Index(
            fields=["ticket", "is_internal", "-created_at", "-id"], name="support_comment_page_idx")),
    ]
