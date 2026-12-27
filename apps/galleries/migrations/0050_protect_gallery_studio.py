from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("galleries", "0049_governed_ownership_review"),
        ("accounts", "0017_iw615_session_generation_guard"),
    ]
    operations = [
        migrations.AlterField(
            model_name="gallery", name="photographer",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                    related_name="galleries", to="accounts.photographerprofile"),
        ),
    ]
