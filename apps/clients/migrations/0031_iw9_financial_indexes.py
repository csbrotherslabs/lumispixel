from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("clients", "0030_credit_application")]
    operations = [
        migrations.AddIndex(model_name="invoicepayment", index=models.Index(fields=["paid_at", "invoice"],
            condition=models.Q(status="completed"), name="iw9_payment_completed_date")),
        migrations.AddIndex(model_name="paymentrefund", index=models.Index(fields=["refunded_at", "payment"],
            condition=models.Q(status="completed"), name="iw9_refund_completed_date")),
        migrations.AddIndex(model_name="creditapplication", index=models.Index(fields=["applied_at", "currency"],
            name="iw9_credit_applied_date")),
    ]
