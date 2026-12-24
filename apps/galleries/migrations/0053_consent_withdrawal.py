from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('galleries', '0052_gallery_deletion_consent'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='gallerydeletionrequest',
            name='gallery_deletion_valid_state',
        ),
        migrations.AlterField(
            model_name='gallery',
            name='ownership_revision',
            field=models.PositiveBigIntegerField(default=0, editable=False),
        ),
        migrations.AlterField(
            model_name='gallerydeletionevent',
            name='kind',
            field=models.CharField(choices=[('opened', 'Opened'), ('review', 'Awaiting photographer review'), ('rejected', 'Rejected'), ('withdrawn', 'Withdrawn'), ('revoked', 'Consent withdrawn'), ('stale', 'Ownership changed')], max_length=12),
        ),
        migrations.AlterField(
            model_name='gallerydeletionrequest',
            name='status',
            field=models.CharField(choices=[('pending', 'Pending owner decisions'), ('review', 'Awaiting photographer review'), ('rejected', 'Rejected'), ('withdrawn', 'Withdrawn'), ('revoked', 'Consent withdrawn'), ('stale', 'Ownership changed')], default='pending', max_length=12),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('status__in', ['pending', 'review'])), models.Q(('closed_at__isnull', False), ('status__in', ['withdrawn', 'stale', 'rejected', 'revoked'])), _connector='OR'), name='gallery_deletion_valid_state'),
        ),
    ]
