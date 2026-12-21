from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0012_iw5_aggregation_lease")]
    operations = [
        migrations.AddIndex(
            model_name="internalauditevent",
            index=models.Index(fields=["target_id", "-created_at", "-id"],
                name="iw64_customer_view_idx",
                condition=models.Q(category="customer", action="internal.customer.view",
                                   target_type="accounts.User")),
        ),
    ]
