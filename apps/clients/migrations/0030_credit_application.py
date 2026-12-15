from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("clients", "0029_clientsession_event_title")]
    operations = [
        migrations.CreateModel(
            name="CreditApplication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("currency", models.CharField(max_length=3)),
                ("submission_key", models.CharField(blank=True, max_length=64)),
                ("applied_at", models.DateTimeField(auto_now_add=True)),
                ("credit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="applications", to="clients.invoicecredit")),
            ],
            options={"ordering": ["-applied_at", "-pk"], "indexes": [models.Index(fields=["credit", "-applied_at"], name="credit_application_recent")],
                "constraints": [models.CheckConstraint(condition=models.Q(amount__gt=0), name="credit_application_positive"),
                    models.UniqueConstraint(fields=["credit", "submission_key"], condition=~models.Q(submission_key=""), name="credit_application_submission")]},
        ),
    ]
