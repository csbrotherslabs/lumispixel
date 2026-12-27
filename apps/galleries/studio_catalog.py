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


class StudioPrint(models.Model):
    KINDS = (("print", "Print"), ("canvas", "Canvas"), ("framed_print", "Framed print"), ("photo_album", "Album"))
    price_list = models.ForeignKey(StudioPriceList, on_delete=models.CASCADE, related_name="prints")
    name = models.CharField(max_length=180)
    product_type = models.CharField(max_length=30, choices=KINDS)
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
    price_list = models.ForeignKey(StudioPriceList, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    products = models.ManyToManyField(StudioPrint)
    promotion = models.ForeignKey(StudioPromotion, blank=True, null=True, on_delete=models.SET_NULL)
    days = models.PositiveSmallIntegerField(blank=True, null=True, validators=[MinValueValidator(1), MaxValueValidator(3650)])
    purchase_prints = models.BooleanField(default=False)
    message = models.CharField(max_length=500, blank=True)
