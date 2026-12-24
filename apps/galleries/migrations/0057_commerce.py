
import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


def populate(apps, schema_editor):
    db = schema_editor.connection.alias
    def rows(name):
        return apps.get_model("galleries", name).objects.using(db)

    offers = rows("StudioPrint")
    for item in offers.select_related("price_list").iterator(chunk_size=250):
        product = rows("StudioProduct").create(
            photographer_id=item.price_list.photographer_id, name=item.name, image=item.image.name,
            description=item.description, product_type=item.product_type, personalized=False,
            state="active" if item.active else "archived")
        variant = rows("StudioProductVariant").create(product=product)
        offers.filter(pk=item.pk).update(variant=variant)

    stores = rows("GalleryStore")
    for store in stores.exclude(published_catalog=None).iterator(chunk_size=100):
        plan = store.published_catalog
        if not plan.get("list"):
            continue
        items = offers.filter(price_list_id=plan["list"], price_list__currency=store.currency,
                              price_list__photographer_id=store.photographer_id)
        selected = set(plan["products"])
        plan["snapshot"] = {
            f"s{p.pk}": {"name": p.name, "description": p.description, "price": str(p.price),
                         "image": p.image.name or "", "product_type": p.product_type}
            for p in items if f"s{p.pk}" in selected}
        plan["schema"] = 2
        plan["currency"] = store.currency
        if plan["snapshot"].keys() != selected:
            plan["review_required"] = True
        stores.filter(pk=store.pk).update(published_catalog=plan)


def rollback(apps, schema_editor):
    # Old readers use live prices. Never expose an unreviewed price on downgrade.
    stores = apps.get_model("galleries", "GalleryStore").objects.using(schema_editor.connection.alias)
    for store in stores.exclude(published_catalog=None).iterator():
        if store.published_catalog.get("schema") == 2:
            stores.filter(pk=store.pk).update(enabled=False)


class Migration(migrations.Migration):

    dependencies = [
        ('galleries', '0056_gallery_catalog'),
    ]

    operations = [
        migrations.AddField(
            model_name='studioprint',
            name='cost',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=10, null=True, validators=[django.core.validators.MinValueValidator(0)]),
        ),
        migrations.AddField(
            model_name='studiostorepreset',
            name='archived',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='studiostorepreset',
            name='digital',
            field=models.BooleanField(default=False, verbose_name='Include digital offers in planning only'),
        ),
        migrations.AddField(
            model_name='studiostorepreset',
            name='fulfillment',
            field=models.CharField(choices=[('studio', 'Studio managed'), ('lab', 'Lab preference only')], default='studio', max_length=16),
        ),
        migrations.AddField(
            model_name='studiostorepreset',
            name='is_default',
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name='studioprint',
            name='product_type',
            field=models.CharField(choices=[('print', 'Print'), ('canvas', 'Canvas'), ('framed_print', 'Framed print'), ('photo_album', 'Album'), ('fine_art', 'Fine art print'), ('metal', 'Metal print'), ('book', 'Photo book'), ('package', 'Physical package'), ('digital', 'Digital download'), ('gallery', 'Full gallery download'), ('high_res', 'High resolution'), ('web', 'Web resolution'), ('collection', 'Digital collection'), ('license', 'License')], max_length=30),
        ),
        migrations.CreateModel(
            name='CommerceEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('actor', models.CharField(max_length=64)),
                ('action', models.CharField(max_length=60)),
                ('targets', models.JSONField(default=list)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('photographer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='accounts.photographerprofile')),
            ],
        ),
        migrations.CreateModel(
            name='StudioProduct',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('state', models.CharField(choices=[('draft', 'Draft'), ('active', 'Active'), ('archived', 'Archived')], default='draft', max_length=10)),
                ('name', models.CharField(max_length=180)),
                ('description', models.CharField(blank=True, max_length=400)),
                ('image', models.ImageField(blank=True, upload_to='galleries/products/%Y/%m/')),
                ('personalized', models.BooleanField(default=True)),
                ('product_type', models.CharField(choices=[('print', 'Print'), ('canvas', 'Canvas'), ('framed_print', 'Framed print'), ('photo_album', 'Album'), ('fine_art', 'Fine art print'), ('metal', 'Metal print'), ('book', 'Photo book'), ('package', 'Physical package'), ('digital', 'Digital download'), ('gallery', 'Full gallery download'), ('high_res', 'High resolution'), ('web', 'Web resolution'), ('collection', 'Digital collection'), ('license', 'License')], max_length=30)),
                ('photographer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='accounts.photographerprofile')),
            ],
        ),
        migrations.CreateModel(
            name='StudioProductVariant',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('label', models.CharField(default='Standard', max_length=80)),
                ('material', models.CharField(blank=True, max_length=80)),
                ('finish', models.CharField(blank=True, max_length=80)),
                ('active', models.BooleanField(default=True)),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='variants', to='galleries.studioproduct')),
            ],
        ),
        migrations.AddField(
            model_name='studioprint',
            name='variant',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='offers', to='galleries.studioproductvariant'),
        ),
        migrations.AddConstraint(
            model_name='studioprint',
            constraint=models.UniqueConstraint(fields=('price_list', 'variant'), name='cw_list_variant'),
        ),
        migrations.AddConstraint(
            model_name='studioproductvariant',
            constraint=models.UniqueConstraint(fields=('product', 'label'), name='cw_product_label'),
        ),
        migrations.RunPython(populate, rollback),
    ]
