
import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('galleries', '0055_asset_scope'),
    ]

    operations = [
        migrations.AddField(
            model_name='gallerystore',
            name='draft_catalog',
            field=models.JSONField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='gallerystore',
            name='published_catalog',
            field=models.JSONField(editable=False, null=True),
        ),
        migrations.CreateModel(
            name='StudioPriceList',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100)),
                ('currency', models.CharField(choices=[('USD', 'USD'), ('CAD', 'CAD'), ('EUR', 'EUR'), ('GBP', 'GBP')], max_length=3)),
                ('photographer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='accounts.photographerprofile')),
            ],
        ),
        migrations.CreateModel(
            name='StudioPrint',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=180)),
                ('product_type', models.CharField(choices=[('print', 'Print'), ('canvas', 'Canvas'), ('framed_print', 'Framed print'), ('photo_album', 'Album')], max_length=30)),
                ('price', models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('image', models.ImageField(blank=True, upload_to='galleries/products/%Y/%m/')),
                ('description', models.CharField(blank=True, max_length=400)),
                ('active', models.BooleanField(default=True)),
                ('price_list', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='prints', to='galleries.studiopricelist')),
            ],
        ),
        migrations.CreateModel(
            name='StudioPromotion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.SlugField(max_length=40)),
                ('percent', models.PositiveSmallIntegerField(validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(100)])),
                ('photographer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='accounts.photographerprofile')),
            ],
        ),
        migrations.CreateModel(
            name='StudioStorePreset',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=100)),
                ('days', models.PositiveSmallIntegerField(blank=True, null=True, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(3650)])),
                ('purchase_prints', models.BooleanField(default=False)),
                ('message', models.CharField(blank=True, max_length=500)),
                ('price_list', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='galleries.studiopricelist')),
                ('products', models.ManyToManyField(to='galleries.studioprint')),
                ('promotion', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to='galleries.studiopromotion')),
            ],
        ),
    ]

