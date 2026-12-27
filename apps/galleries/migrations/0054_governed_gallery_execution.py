from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('galleries', '0053_consent_withdrawal'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='gallerydeletionrequest',
            name='gallery_deletion_valid_state',
        ),
        migrations.AddField(
            model_name='gallerydeletionrequest',
            name='cleared_retention_until',
            field=models.DateField(editable=False, null=True),
        ),
        migrations.AlterField(
            model_name='gallerydeletionevent',
            name='kind',
            field=models.CharField(choices=[('opened', 'Opened'), ('review', 'Awaiting photographer review'), ('rejected', 'Rejected'), ('withdrawn', 'Withdrawn'), ('revoked', 'Consent withdrawn'), ('stale', 'Ownership changed'), ('declined', 'Photographer declined'), ('executed', 'Gallery removed, cleanup queued')], max_length=12),
        ),
        migrations.AlterField(
            model_name='gallerydeletionrequest',
            name='status',
            field=models.CharField(choices=[('pending', 'Pending owner decisions'), ('review', 'Awaiting photographer review'), ('rejected', 'Rejected'), ('withdrawn', 'Withdrawn'), ('revoked', 'Consent withdrawn'), ('stale', 'Ownership changed'), ('declined', 'Photographer declined'), ('executed', 'Gallery removed, cleanup queued')], default='pending', max_length=12),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('status__in', ['pending', 'review'])), models.Q(('closed_at__isnull', False), ('status__in', ['withdrawn', 'stale', 'rejected', 'revoked', 'declined', 'executed'])), _connector='OR'), name='gallery_deletion_valid_state'),
        ),
    ]
