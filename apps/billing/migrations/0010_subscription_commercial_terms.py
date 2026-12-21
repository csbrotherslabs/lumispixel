from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("billing", "0009_iw9_lifecycle_index")]
    operations = [
        migrations.CreateModel(
            name="SubscriptionCommercialTerms",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("mode", models.CharField(choices=[("standard", "Standard pricing"), ("percent", "Percentage discount"), ("fixed", "Fixed amount discount"), ("custom", "Custom negotiated price"), ("complimentary", "Complimentary")], max_length=16)),
                ("currency", models.CharField(max_length=3)),
                ("billing_interval", models.CharField(choices=[("monthly", "Monthly"), ("annual", "Annual")], max_length=12)),
                ("catalog_amount_cents", models.PositiveIntegerField(blank=True, null=True)),
                ("agreed_amount_cents", models.PositiveIntegerField()),
                ("discount_basis_points", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("fixed_discount_cents", models.PositiveIntegerField(blank=True, null=True)),
                ("duration_months", models.PositiveSmallIntegerField(default=0)),
                ("starts_on", models.DateField()),
                ("ends_on", models.DateField(blank=True, null=True)),
                ("status", models.CharField(choices=[("pending_payment", "Awaiting acceptance and payment"), ("active", "Active"), ("superseded", "Superseded")], max_length=20)),
                ("approval_reference", models.CharField(max_length=100, unique=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("superseded_at", models.DateTimeField(blank=True, null=True)),
                ("subscription", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="commercial_terms", to="billing.subscription")),
                ("plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="billing.plan")),
                ("catalog_price", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="billing.planprice")),
            ],
            options={
                "ordering": ["-pk"],
                "constraints": [
                    models.UniqueConstraint(fields=["subscription"], condition=models.Q(status="active"), name="billing_terms_one_active"),
                    models.UniqueConstraint(fields=["subscription"], condition=models.Q(status="pending_payment"), name="billing_terms_one_pending"),
                    models.CheckConstraint(condition=models.Q(ends_on__isnull=True) | models.Q(ends_on__gt=models.F("starts_on")), name="billing_terms_date_order"),
                    models.CheckConstraint(condition=models.Q(discount_basis_points__isnull=True) | models.Q(discount_basis_points__lte=10000), name="billing_terms_percent_limit"),
                    models.CheckConstraint(condition=~models.Q(status="active") | models.Q(agreed_amount_cents=0), name="billing_terms_active_zero"),
                ],
                "indexes": [models.Index(fields=["status", "ends_on"], name="billing_terms_expiry_idx")],
            },
        ),
    ]
