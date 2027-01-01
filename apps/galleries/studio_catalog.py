"""Reusable inventory. No reference to client galleries, orders or private media."""
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from decimal import Decimal


class StudioPriceList(models.Model):
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    currency = models.CharField(max_length=3, choices=[(c, c) for c in ("USD", "CAD", "EUR", "GBP")])

    def __str__(self):
        return f"{self.name} · {self.currency}"


PHYSICAL_TYPES = (("print", "Print"), ("canvas", "Canvas"), ("framed_print", "Framed print"), ("photo_album", "Album")) + (
    ("fine_art", "Fine art print"), ("metal", "Metal print"), ("book", "Photo book"), ("package", "Physical package"),
)
PRODUCT_TYPES = PHYSICAL_TYPES + (
    ("digital", "Digital download"), ("gallery", "Full gallery download"), ("high_res", "High resolution"),
    ("web", "Web resolution"), ("collection", "Digital collection"), ("license", "License"),
)


class StudioProduct(models.Model):
    STATES = (("draft", "Draft"), ("active", "Active"), ("archived", "Archived"))
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE)
    state = models.CharField(max_length=10, choices=STATES, default="draft")
    name = models.CharField(max_length=180)
    description = models.CharField(max_length=400, blank=True)
    image = models.ImageField(upload_to="galleries/products/%Y/%m/", blank=True)
    personalized = models.BooleanField(default=True)
    product_type = models.CharField(max_length=30, choices=PRODUCT_TYPES)

    def __str__(self):
        return self.name


class StudioProductVariant(models.Model):
    product = models.ForeignKey(StudioProduct, related_name="variants", on_delete=models.PROTECT)
    label = models.CharField(max_length=80, default="Standard")
    material = models.CharField(max_length=80, blank=True)
    finish = models.CharField(max_length=80, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("product", "label"), name="cw_product_label")]

    def __str__(self):
        return f"{self.product.name} · {self.label}"


class CommerceEvent(models.Model):
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE)
    actor = models.CharField(max_length=64)
    action = models.CharField(max_length=60)
    targets = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)


class StudioPrint(models.Model):
    variant = models.ForeignKey(StudioProductVariant, null=True, blank=True, on_delete=models.PROTECT, related_name="offers")
    cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])

    class Meta:
        constraints = [models.UniqueConstraint(fields=("price_list", "variant"), name="cw_list_variant")]

    KINDS = PHYSICAL_TYPES
    price_list = models.ForeignKey(StudioPriceList, on_delete=models.CASCADE, related_name="prints")
    name = models.CharField(max_length=180)
    product_type = models.CharField(max_length=30, choices=PRODUCT_TYPES)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    image = models.ImageField(upload_to="galleries/products/%Y/%m/", blank=True)
    description = models.CharField(max_length=400, blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.price_list.name} · {self.name}"


class StudioPromotion(models.Model):
    photographer = models.ForeignKey("accounts.PhotographerProfile", on_delete=models.CASCADE)
    code = models.SlugField(max_length=40)
    percent = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(100)])

    def __str__(self):
        return f"{self.code} · {self.percent}% off"


class StudioStorePreset(models.Model):
    archived = models.BooleanField(default=False)
    is_default = models.BooleanField(default=False)
    fulfillment = models.CharField(max_length=16, choices=(("studio", "Studio managed"), ("lab", "Lab preference only")), default="studio")
    digital = models.BooleanField(default=False, verbose_name="Include digital offers in planning only")

    price_list = models.ForeignKey(StudioPriceList, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    products = models.ManyToManyField(StudioPrint)
    promotion = models.ForeignKey(StudioPromotion, blank=True, null=True, on_delete=models.SET_NULL)
    days = models.PositiveSmallIntegerField(blank=True, null=True, validators=[MinValueValidator(1), MaxValueValidator(3650)])
    purchase_prints = models.BooleanField(default=False)
    message = models.CharField(max_length=500, blank=True)
