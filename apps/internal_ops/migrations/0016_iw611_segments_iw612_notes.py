import uuid
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [
        ("internal_ops", "0015_iw66_directory_search_indexes"),
        ("accounts", "0016_user_session_generation"),
    ]
    operations = [
        migrations.CreateModel(name="CustomerSegmentSnapshot", fields=[
            ("version", models.PositiveIntegerField(primary_key=True, serialize=False)),
            ("calculated_at", models.DateTimeField(null=True, blank=True)),
            ("refresh_failed_at", models.DateTimeField(null=True, blank=True)),
            ("payload", models.JSONField(default=dict, blank=True)),
        ]),
        migrations.CreateModel(name="CustomerOperationalNote", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("submission_id", models.UUIDField(default=uuid.uuid4, unique=True, editable=False)),
            ("body", models.CharField(max_length=2000)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("customer", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                related_name="internal_operational_notes", to=settings.AUTH_USER_MODEL)),
            ("author", models.ForeignKey(on_delete=django.db.models.deletion.SET_NULL, null=True,
                related_name="authored_internal_customer_notes", to=settings.AUTH_USER_MODEL)),
        ], options={"ordering": ("-id",), "indexes": [models.Index(fields=["customer", "-id"], name="iw612_note_customer_idx")]}),
    ]
