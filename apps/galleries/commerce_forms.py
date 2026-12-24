from django import forms
from django.core.exceptions import ValidationError

from .catalog_library import ProductForm, PresetForm
from .commerce_pricing import selling_price
from .studio_catalog import StudioProduct, StudioProductVariant, StudioPriceList, StudioPrint, StudioPromotion


class ProductEditor(forms.ModelForm):
    class Meta:
        model = StudioProduct
        fields = ("name", "product_type", "state", "personalized", "description", "image")
        labels = {"personalized": "Require a gallery photo to publish", "product_type": "Category"}
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean_image(self):
        if "image" in self.files:
            return ProductForm.clean_image(self)
        return self.cleaned_data["image"]

    def clean_product_type(self):
        kind = self.cleaned_data["product_type"]
        if self.instance.pk and kind != self.instance.product_type and self.instance.variants.filter(offers__isnull=False).exists():
            raise ValidationError("Duplicate this product to change the category of a priced item.")
        return kind


class VariantEditor(forms.ModelForm):
    class Meta:
        model = StudioProductVariant
        fields = ("label", "material", "finish", "active")
        labels = {"label": "Variant or size (include units)"}


class ListEditor(forms.ModelForm):
    class Meta:
        model = StudioPriceList
        fields = ("name", "currency")


class PromotionEditor(forms.ModelForm):
    class Meta:
        model = StudioPromotion
        fields = ("code", "percent")


class OfferChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, item):
        return f"{item.price_list.name} · {item.name} · {item.price_list.currency} {item.price}"


class PresetEditor(PresetForm):
    products = OfferChoice(queryset=StudioPrint.objects.none(), widget=forms.CheckboxSelectMultiple)

    class Meta(PresetForm.Meta):
        fields = PresetForm.Meta.fields + ("fulfillment", "digital", "is_default")
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}

    def clean(self):
        data = super().clean()
        products = data.get("products", [])
        if not data.get("digital") and any(p.product_type not in dict(StudioPrint.KINDS) for p in products):
            self.add_error("digital", "Enable digital planning or remove digital offers.")
        return data


class PriceEditor(forms.Form):
    price_list = forms.ModelChoiceField(queryset=StudioPriceList.objects.none())
    variants = forms.ModelMultipleChoiceField(queryset=StudioProductVariant.objects.none(),
                                               widget=forms.CheckboxSelectMultiple)
    cost = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False,
                              label="Production cost per variant (blank keeps existing cost)")
    method = forms.ChoiceField(choices=(("manual", "Selling price"), ("fixed", "Fixed markup"),
                                        ("percent", "Markup %"), ("margin", "Target margin %")))
    value = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0, label="Amount or percentage")
    allow_loss = forms.BooleanField(required=False, label="Allow prices below production cost")

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        existing = {p.variant_id: p for p in StudioPrint.objects.filter(
            price_list=data["price_list"], variant__in=data["variants"])}
        self.changes = []
        for variant in data["variants"]:
            old = existing.get(variant.pk)
            cost = data.get("cost")
            if cost is None and old:
                cost = old.cost
            price = selling_price(data["method"], data["value"], cost)
            if cost is not None and price < cost and not data["allow_loss"]:
                raise ValidationError("Price below production cost. Review and explicitly allow a loss.")
            self.changes.append((variant, old, cost, price))
        return data
