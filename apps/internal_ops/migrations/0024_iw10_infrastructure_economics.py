from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0023_iw10_storage_inventory")]
    operations = [
        migrations.CreateModel(name="InfrastructureRateCard", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("provider", models.CharField(max_length=24)),
            ("service", models.CharField(max_length=24)),
            ("currency", models.CharField(max_length=3)),
            ("period", models.DateField()),
            ("unit", models.CharField(max_length=24)),
            ("unit_rate", models.DecimalField(max_digits=20, decimal_places=8)),
            ("evidence_digest", models.CharField(max_length=64)),
            ("reviewed_by_id", models.PositiveBigIntegerField()),
            ("created_at", models.DateTimeField(auto_now_add=True)),
        ], options={"constraints": [models.UniqueConstraint(fields=["provider","service","currency","period","unit"], name="iw10_rate_month_unique"), models.CheckConstraint(condition=models.Q(unit_rate__gte=0), name="iw10_rate_nonnegative")]}),
        migrations.CreateModel(name="InfrastructureCostRecord", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("provider", models.CharField(max_length=24)),
            ("service", models.CharField(max_length=24)),
            ("currency", models.CharField(max_length=3)),
            ("period", models.DateField()),
            ("provenance", models.CharField(max_length=20, choices=[("provider_reported","Provider reported"),("estimated","Estimated")])),
            ("behavior", models.CharField(max_length=12, choices=[("fixed","Fixed"),("variable","Variable"),("mixed","Mixed"),("unknown","Unknown")])),
            ("amount", models.DecimalField(max_digits=20, decimal_places=6)),
            ("quantity", models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)),
            ("unit", models.CharField(max_length=24, blank=True)),
            ("rate_card", models.ForeignKey(to="internal_ops.infrastructureratecard", null=True, blank=True, on_delete=django.db.models.deletion.PROTECT)),
            ("evidence_digest", models.CharField(max_length=64)),
            ("reviewed_by_id", models.PositiveBigIntegerField()),
            ("created_at", models.DateTimeField(auto_now_add=True)),
        ], options={"constraints": [models.UniqueConstraint(fields=["provider","service","currency","period","provenance"], name="iw10_cost_pool_unique"), models.CheckConstraint(condition=models.Q(amount__gte=0), name="iw10_cost_nonnegative"), models.CheckConstraint(condition=models.Q(quantity__isnull=True,unit="") | (models.Q(quantity__gte=0,quantity__isnull=False) & ~models.Q(unit="")), name="iw10_cost_quantity_pair"), models.CheckConstraint(condition=models.Q(provenance="provider_reported",rate_card__isnull=True) | models.Q(provenance="estimated",rate_card__isnull=False,quantity__isnull=False), name="iw10_cost_provenance")], "indexes": [models.Index(fields=["period","provenance","currency"], name="iw10_cost_month_idx")]}),
        migrations.CreateModel(name="InfrastructureAllocationRun", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("cost", models.OneToOneField(to="internal_ops.infrastructurecostrecord", on_delete=django.db.models.deletion.PROTECT, related_name="allocation_run")),
            ("policy", models.CharField(max_length=24, choices=[("direct","Direct attribution"),("weighted","Measured usage share")])),
            ("policy_version", models.PositiveIntegerField(default=1)),
            ("unit", models.CharField(max_length=24)),
            ("total_weight", models.DecimalField(max_digits=24,decimal_places=6)),
            ("allocated_amount", models.DecimalField(max_digits=20,decimal_places=6)),
            ("unallocated_amount", models.DecimalField(max_digits=20,decimal_places=6)),
            ("evidence_digest", models.CharField(max_length=64)),
            ("reviewed_by_id", models.PositiveBigIntegerField()),
            ("created_at", models.DateTimeField(auto_now_add=True)),
        ], options={"constraints": [models.CheckConstraint(condition=models.Q(total_weight__gt=0,allocated_amount__gte=0,unallocated_amount__gte=0,policy_version__gt=0), name="iw10_alloc_valid_totals")]}),
        migrations.CreateModel(name="InfrastructureCostAllocation", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("run", models.ForeignKey(to="internal_ops.infrastructureallocationrun",on_delete=django.db.models.deletion.PROTECT,related_name="shares")),
            ("workspace_id", models.PositiveBigIntegerField()),
            ("weight", models.DecimalField(max_digits=24,decimal_places=6)),
            ("amount", models.DecimalField(max_digits=20,decimal_places=6)),
        ], options={"constraints": [models.UniqueConstraint(fields=["run","workspace_id"], name="iw10_alloc_workspace_unique"), models.CheckConstraint(condition=models.Q(weight__gt=0,amount__gte=0), name="iw10_alloc_valid_share")], "indexes": [models.Index(fields=["workspace_id","run"],name="iw10_alloc_workspace_idx")]}),
    ]
