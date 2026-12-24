import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('galleries', '0050_protect_gallery_studio'),
    ]

    operations = [
        migrations.CreateModel(
            name='GalleryDeletionRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('submission_id', models.UUIDField(editable=False)),
                ('gallery_public_id', models.UUIDField(editable=False)),
                ('studio_id', models.PositiveBigIntegerField()),
                ('requester_id', models.UUIDField()),
                ('ownership_revision', models.PositiveBigIntegerField()),
                ('owner_snapshot', models.JSONField(editable=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('status', models.CharField(choices=[('pending', 'Pending owner decisions'), ('withdrawn', 'Withdrawn'), ('stale', 'Ownership changed')], default='pending', max_length=12)),
                ('closed_at', models.DateTimeField(null=True)),
                ('gallery', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='deletion_requests', to='galleries.gallery')),
            ],
        ),
        migrations.CreateModel(
            name='GalleryDeletionEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('kind', models.CharField(choices=[('opened', 'Opened'), ('withdrawn', 'Withdrawn'), ('stale', 'Ownership changed')], max_length=12)),
                ('actor_id', models.UUIDField(null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('request', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='galleries.gallerydeletionrequest')),
            ],
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionrequest',
            constraint=models.UniqueConstraint(fields=('requester_id', 'submission_id'), name='gallery_deletion_submission'),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionrequest',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'pending')), fields=('gallery',), name='gallery_deletion_one_pending'),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionrequest',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('closed_at__isnull', True), ('status', 'pending')), models.Q(('closed_at__isnull', False), ('status__in', ['withdrawn', 'stale'])), _connector='OR'), name='gallery_deletion_valid_state'),
        ),
        migrations.AddConstraint(
            model_name='gallerydeletionevent',
            constraint=models.UniqueConstraint(fields=('request', 'kind'), name='gallery_deletion_event_once'),
        ),
    ]
