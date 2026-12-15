from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0019_iw7_employee_lifecycle"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(model_name="supportticket", name="resolution_reason", field=models.CharField(max_length=500, blank=True)),
        migrations.AddField(model_name="supportticket", name="duplicate_of", field=models.ForeignKey(to="internal_ops.supportticket", on_delete=django.db.models.deletion.PROTECT, null=True, blank=True, related_name="duplicate_requests")),
        migrations.AddField(model_name="supportticket", name="escalated_at", field=models.DateTimeField(null=True, blank=True)),
        migrations.CreateModel(name="SupportSLAPolicy", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("priority", models.CharField(max_length=16, choices=[("low","Low"),("normal","Normal"),("high","High"),("urgent","Urgent")])),
            ("version", models.PositiveIntegerField()),
            ("response_minutes", models.PositiveIntegerField()),
            ("resolution_minutes", models.PositiveIntegerField()),
            ("warning_minutes", models.PositiveIntegerField()),
            ("restart_on_reopen", models.BooleanField()),
            ("is_active", models.BooleanField(default=False)),
            ("approval_reason", models.CharField(max_length=500)),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("approved_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=django.db.models.deletion.PROTECT)),
        ], options={"constraints":[
            models.UniqueConstraint(fields=("priority","version"), name="support_sla_policy_version"),
            models.UniqueConstraint(fields=("priority",), condition=models.Q(is_active=True), name="support_sla_policy_active"),
            models.CheckConstraint(condition=models.Q(response_minutes__gt=0, resolution_minutes__gte=models.F("response_minutes"), warning_minutes__gt=0, warning_minutes__lt=models.F("response_minutes")), name="support_sla_policy_targets"),
        ]}),
        migrations.CreateModel(name="SupportSLAClock", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("kind", models.CharField(max_length=16, choices=[("response","First response"),("resolution","Resolution")])),
            ("cycle", models.PositiveIntegerField(default=1)),
            ("started_at", models.DateTimeField()),
            ("deadline", models.DateTimeField()),
            ("warning_at", models.DateTimeField()),
            ("next_check_at", models.DateTimeField(null=True, blank=True)),
            ("warned_at", models.DateTimeField(null=True, blank=True)),
            ("breached_at", models.DateTimeField(null=True, blank=True)),
            ("completed_at", models.DateTimeField(null=True, blank=True)),
            ("cancelled_at", models.DateTimeField(null=True, blank=True)),
            ("policy", models.ForeignKey(to="internal_ops.supportslapolicy", on_delete=django.db.models.deletion.PROTECT)),
            ("ticket", models.ForeignKey(to="internal_ops.supportticket", on_delete=django.db.models.deletion.CASCADE, related_name="sla_clocks")),
        ], options={"constraints":[
            models.UniqueConstraint(fields=("ticket","kind","cycle"), name="support_sla_clock_cycle"),
            models.CheckConstraint(condition=models.Q(deadline__gt=models.F("started_at"), warning_at__lt=models.F("deadline")), name="support_sla_clock_dates"),
            models.CheckConstraint(condition=models.Q(completed_at__isnull=True) | models.Q(cancelled_at__isnull=True), name="support_sla_clock_terminal"),
        ],"indexes":[models.Index(fields=("next_check_at","id"), name="support_sla_next_idx")]}),
    ]
