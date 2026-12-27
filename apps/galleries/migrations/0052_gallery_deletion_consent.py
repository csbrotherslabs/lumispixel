import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('galleries', '0051_gallery_deletion_request'),
    ]

    operations = [
        migrations.CreateModel(
            name='GalleryDeletionDecision',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('owner_id', models.UUIDField(editable=False)),
                ('choice', models.CharField(choices=[('approve', 'Approve'), ('reject', 'Reject')], max_length=7)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.RemoveConstraint(
            model_name='gallerydeletionrequest',
            name='gallery_deletion_one_pending',
        ),
        migrations.RemoveConstraint(
            model_name='gallerydeletionrequest',
            name='gallery_deletion_valid_state',
        ),
        migrations.AlterField(
            model_name='gallerydeletionevent',
            name='kind',
            field=models.CharField(choices=[('opened', 'Opened'), ('review', 'Awaiting photographer review'), ('rejected', 'Rejected'), ('withdrawn', 'Withdrawn'), ('stale', 'Ownership changed')], max_length=12),
        ),
        migrations.AlterField(
            model_name='gallerydeletionrequest',
            name='status',
            field=models.CharField(choices=[('pending', 'Pending owner decisions'), ('review', 'Awaiting photographer review'), ('rejected', 'Rejected'), ('withdrawn', 'Withdrawn'), ('stale', 'Ownership changed')], default='pending', max_length=12),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['pending', 'review'])), fields=('gallery',), name='gallery_deletion_one_open'),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('status__in', ['pending', 'review'])), models.Q(('closed_at__isnull', False), ('status__in', ['withdrawn', 'stale', 'rejected'])), _connector='OR'), name='gallery_deletion_valid_state'),
        ),
        migrations.AddField(
            model_name='gallerydeletiondecision',
            name='request',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='decisions', to='galleries.gallerydeletionrequest'),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletiondecision',
            constraint=models.UniqueConstraint(fields=('request', 'owner_id'), name='gallery_deletion_owner_vote'),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletiondecision',
            constraint=models.CheckConstraint(condition=models.Q(('choice__in', ['approve', 'reject'])), name='gallery_deletion_choice'),
        ),
    ]
