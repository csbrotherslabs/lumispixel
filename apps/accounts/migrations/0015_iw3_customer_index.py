from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0014_user_preferred_studio")]
    operations = [
        migrations.AddIndex(model_name="user", index=models.Index(fields=["-date_joined","-id"], name="iw3_user_recent_idx")),
    ]
