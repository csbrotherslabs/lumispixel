from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0020_iw8_support_lifecycle_sla"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="SupportReplyTemplate", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("title", models.CharField(max_length=100)),
            ("kind", models.CharField(max_length=16, choices=[("public","Public reply"),("internal","Internal note")])),
            ("body", models.TextField(max_length=4000)),
            ("is_active", models.BooleanField(default=True)),
            ("revision", models.PositiveIntegerField(default=1)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("updated_by", models.ForeignKey(to=settings.AUTH_USER_MODEL,on_delete=django.db.models.deletion.PROTECT)),
        ], options={"ordering":("title","pk"),"indexes":[models.Index(fields=("kind","is_active","title"),name="support_reply_library_idx")]}),
    ]
