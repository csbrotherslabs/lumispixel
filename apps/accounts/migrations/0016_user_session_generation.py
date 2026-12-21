from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("accounts","0015_iw3_customer_index")]
    operations=[migrations.AddField(model_name="user",name="session_generation",
        field=models.PositiveBigIntegerField(default=0,editable=False))]
