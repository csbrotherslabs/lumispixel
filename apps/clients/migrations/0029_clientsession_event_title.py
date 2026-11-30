from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("clients", "0028_contract_previous_review_digest_and_more")]
    operations = [
        migrations.AddField(
            model_name="clientsession",
            name="event_title",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
    ]
