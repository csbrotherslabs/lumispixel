"""Owner-only studio setup. No gallery mutations."""
from django import forms
from django.db import transaction
from .models import StudioPriceList, StudioPrint, StudioPromotion, StudioStorePreset


class ProductForm(forms.ModelForm):
    class Meta:
        model = StudioPrint
        fields = ("price_list", "name", "product_type", "price", "description", "image")

    def clean_image(self):
        image = self.cleaned_data["image"]
        if image:
            if image.size > 5 * 1024 * 1024 or image.image.format not in ("JPEG", "PNG", "WEBP"):
                raise forms.ValidationError("Choose a JPEG, PNG or WebP under 5 MB.")
            from uuid import uuid4
            image.name = f"{uuid4().hex}.{image.image.format.lower()}"
        return image


class PresetForm(forms.ModelForm):
    class Meta:
        model = StudioStorePreset
        fields = ("name", "price_list", "products", "days", "promotion", "purchase_prints", "message")
        labels = {"days": "Selling period in days (blank for indefinite)"}
        widgets = {"products": forms.CheckboxSelectMultiple}

    def clean(self):
        data = super().clean()
        if data.get("products") and any(p.price_list_id != getattr(data.get("price_list"), "pk", None)
                                        for p in data["products"]):
            self.add_error("products", "Choose only products from the selected list.")
        return data


def library_forms(studio, post, files=None):
    types = {
        "Price list": forms.modelform_factory(StudioPriceList, fields=("name", "currency")),
        "Print product": ProductForm,
        "Promotion": forms.modelform_factory(StudioPromotion, fields=("code", "percent")),
        "Store preset": PresetForm,
    }
    lists = StudioPriceList.objects.filter(photographer=studio)
    result = {}
    for label, cls in types.items():
        form = cls(post if post and post.get("kind") == label else None, files if post and post.get("kind") == label else None, prefix=label.lower().replace(" ", "-"))
        if "price_list" in form.fields:
            form.fields["price_list"].queryset = lists
        if "products" in form.fields:
            form.fields["products"].queryset = StudioPrint.objects.filter(price_list__in=lists, active=True).select_related("price_list")
            form.fields["promotion"].queryset = StudioPromotion.objects.filter(photographer=studio)
        result[label] = form
    return result


@transaction.atomic
def create_entry(form, studio):
    from .studio_catalog import CommerceEvent, StudioProduct, StudioProductVariant
    type(studio).objects.select_for_update().get(pk=studio.pk)
    entry = form.save(commit=False)
    if isinstance(entry, StudioPrint):
        product = StudioProduct.objects.create(
            photographer=studio, name=entry.name, description=entry.description, state="active",
            product_type=entry.product_type, personalized=False)
        entry.variant = StudioProductVariant.objects.create(product=product)
    if isinstance(entry, (StudioPriceList, StudioPromotion)):
        entry.photographer = studio
    entry.full_clean()
    entry.save()
    form.save_m2m()
    if isinstance(entry, StudioPrint):
        StudioProduct.objects.filter(pk=product.pk).update(image=entry.image.name or "")
    CommerceEvent.objects.create(photographer=studio, actor=str(studio.user_id),
                                 action=f"legacy.{entry._meta.model_name}", targets=[entry.pk])
