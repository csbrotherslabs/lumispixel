from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("internal_ops", "0041_iw15_report_execution")]
    operations = [
        migrations.RemoveConstraint(model_name="privacyrequest", name="iw13_priv_kind"),
        migrations.AlterField(model_name="privacyrequest", name="kind",
            field=models.CharField(max_length=20, choices=[
                ("access", "Access"), ("correction", "Correction"), ("erasure", "Erasure"),
                ("account_erasure", "Account erasure"), ("restriction", "Restriction"),
                ("portability", "Portability"), ("other", "Other privacy request")])),
        migrations.AddConstraint(model_name="privacyrequest", constraint=models.CheckConstraint(
            condition=models.Q(kind__in=("access", "correction", "erasure", "account_erasure",
                                         "restriction", "portability", "other")), name="iw13_priv_kind")),
    ]
