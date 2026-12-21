from django.db import migrations, models
import django.db.models.deletion


def quarantine_legacy(apps, schema_editor):
    Delivery = apps.get_model("notifications", "EmailDelivery")
    from django.utils import timezone
    # No trustworthy sensitivity classification exists before 0007: its
    # default False also applies to historical credential-bearing messages.
    # Fail closed for every pre-encryption payload, regardless of event key.
    rows = Delivery.objects.using(schema_editor.connection.alias).all()
    rows.filter(status__in=["pending", "retry", "sending", "uncertain"]).update(
        status="cancelled", next_attempt_at=None,
    )
    rows.update(
        sensitive=True, subject="[redacted]", plain_body="", html_body="",
        lifecycle_context={}, last_error="LegacyPayloadQuarantined",
        payload_purged_at=timezone.now(),
    )


class Migration(migrations.Migration):
    dependencies = [("notifications", "0007_email_lifecycle")]
    operations = [
        migrations.AddField(model_name="emaildelivery", name="encrypted_payload", field=models.TextField(blank=True, default="")),
        migrations.AddField(model_name="emaildelivery", name="supersession_scope", field=models.CharField(max_length=64, blank=True, default="", db_index=True)),
        migrations.CreateModel(name="EmailSupersession", fields=[
            ("scope", models.CharField(max_length=64, primary_key=True, serialize=False)),
            ("current", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, to="notifications.emaildelivery")),
        ]),
        migrations.RunPython(quarantine_legacy),
    ]
