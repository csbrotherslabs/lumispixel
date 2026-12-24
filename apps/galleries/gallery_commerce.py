"""Catalog configuration only. No payments, fulfillment or digital entitlements."""
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import (Gallery, GalleryPermission, GalleryStore, StoreProduct, StudioPriceList,
                     StudioPrint, StudioPromotion, StudioStorePreset)
from .print_catalog import print_catalog
from .commerce_policy import available_offers, lock_revision, revision


def local_prints(store):
    if not store.pk:
        return StoreProduct.objects.none()
    return print_catalog(StoreProduct.objects.filter(
        photographer_id=store.photographer_id, gallery_id=store.gallery_id, store=store))


def lists(store):
    rows = StudioPriceList.objects.filter(photographer_id=store.photographer_id)
    return rows.filter(currency=store.currency) if store.pk else rows


def offered(store):
    return available_offers(store.photographer).filter(price_list__in=lists(store),
                                      product_type__in=dict(StudioPrint.KINDS)).select_related("price_list", "variant__product").order_by("name", "pk")


def resolve(store, plan, *, preview=False):
    """Legacy stores keep their original catalog until an explicit publication."""
    if plan is None:
        return list(local_prints(store))
    if not preview and not plan.get("permission"):
        return []
    if not preview:
        start = parse_datetime(plan["start"]) if plan.get("start") else None
        if start and start > timezone.now():
            return []
    keys = set(plan["products"])
    if not plan["list"]:
        return [p for p in local_prints(store) if f"g{p.pk}" in keys]
    items = [p for p in offered(store).filter(price_list_id=plan["list"]) if f"s{p.pk}" in keys]
    if plan.get("schema") != 2:
        return items
    if plan.get("currency") != store.currency:
        return []
    frozen = []
    for item in items:
        saved = plan.get("snapshot", {}).get(f"s{item.pk}")
        if not saved or saved["product_type"] != item.product_type:
            continue
        item.price = Decimal(saved["price"])
        item.name, item.description, item.image = saved["name"], saved["description"], saved["image"]
        frozen.append(item)
    return frozen


def stamp(store):
    return store.updated_at.isoformat() if store.pk else "new"


def local_time(value):
    return timezone.localtime(value).strftime("%Y-%m-%dT%H:%M:%S") if value else ""


def editor_data(store, access, sources, permission):
    current = revision(store.photographer)
    shared = access.membership is None or access.scope("financials") == "all"
    products = []
    for item in [*local_prints(store), *(offered(store) if shared else [])]:
        local = isinstance(item, StoreProduct)
        products.append(dict(
            personalized=bool(not local and item.variant_id and item.variant.product.personalized),
            key=("g" if local else "s") + str(item.pk), name=item.name,
            group="" if local else str(item.price_list_id), kind=item.get_product_type_display(),
            type=item.product_type, image=item.image.url if item.image else "",
            currency=store.currency if local else item.price_list.currency,
            price=str(item.sale_price if local and item.sale_price is not None else item.price)))
    available = {p["key"]: p["group"] for p in products}
    promos = {str(p.pk): str(p) for p in StudioPromotion.objects.filter(photographer_id=store.photographer_id)} if shared else {}
    presets = []
    if shared:
        for preset in StudioStorePreset.objects.filter(price_list__in=lists(store), archived=False).order_by("-is_default", "name").prefetch_related("products"):
            group = str(preset.price_list_id)
            keys = [f"s{p.pk}" for p in preset.products.all() if available.get(f"s{p.pk}") == group]
            if keys:
                presets.append(dict(default=preset.is_default, id=str(preset.pk), name=preset.name, group=group, products=keys, days=preset.days,
                                    promotion=str(preset.promotion_id) if str(preset.promotion_id) in promos else "",
                                    message=preset.message, permission=preset.purchase_prints))
    copies = []
    if access.membership is None:
        other = GalleryStore.objects.filter(photographer_id=store.photographer_id, gallery__in=sources,
            gallery__photographer_id=store.photographer_id, currency=store.currency,
            gallery__archived_at=None, gallery__deleted_at=None, published_catalog__isnull=False
        ).exclude(gallery_id=store.gallery_id).values_list("gallery__name", "published_catalog")
        for name, plan in other:
            group = plan["list"]
            keys = [k for k in plan["products"] if group and available.get(k) == group]
            if keys:
                copies.append(dict(name=name, group=group, products=keys,
                                   promotion=plan["promotion"] if plan["promotion"] in promos else ""))
    plan = store.draft_catalog or store.published_catalog or dict(
        products=[p["key"] for p in products if not p["group"]], list="", message=store.message,
        start="", end=store.expires_at.isoformat() if store.expires_at else "", promotion="", permission=permission)
    locked = not shared and bool(plan["list"] or plan["promotion"])
    starts_at = (store.published_catalog or {}).get("start")
    scheduled = bool(starts_at and parse_datetime(starts_at) > timezone.now())
    scope = plan.get("photos") or {}
    baseline = store.published_catalog or {}
    previous = baseline.get("snapshot", {})
    for product in products:
        saved = previous.get(product["key"])
        if saved:
            product["previous"] = saved["price"]
    return dict(commerce_revision=current, review_required=baseline.get("review_required"),
                catalog_changed=bool(baseline.get("list") and baseline.get("revision") != current),
                catalog_timezone=timezone.get_current_timezone_name(),
                catalog_data=dict(photoMode=scope.get("mode", "none"), photoIds=scope.get("ids", []),
                                  today=timezone.localdate().isoformat(), products=products, presets=presets, copies=copies,
                                  selected=[] if locked else plan["products"]),
                price_lists=lists(store) if shared else [], promotions=promos, plan=plan if not locked else {},
                scheduled=scheduled, catalog_locked=locked, version=stamp(store), owner=access.membership is None,
                starts=local_time(parse_datetime(plan["start"])) if plan["start"] else "",
                ends=local_time(parse_datetime(plan["end"])) if plan["end"] else "")


class CatalogForm(forms.Form):
    price_list = forms.CharField(required=False, max_length=19)
    preset = forms.CharField(required=False, max_length=19)
    promotion = forms.CharField(required=False, max_length=19)
    start = forms.DateTimeField(required=False)
    end = forms.DateTimeField(required=False)
    message = forms.CharField(required=False, max_length=2000)
    allow = forms.BooleanField(required=False)
    operation = forms.ChoiceField(choices=[(v, v) for v in ("draft", "publish", "pause")])


@transaction.atomic
def save_catalog(gallery, studio, access, post):
    gallery = Gallery.objects.select_for_update().get(pk=gallery.pk, photographer=studio)
    store = GalleryStore.objects.select_for_update().filter(gallery=gallery).first()
    if store and store.photographer_id != studio.pk:
        raise ValidationError("Store unavailable.")
    store = store or GalleryStore(gallery=gallery, photographer=studio, name=f"{gallery.name} Store"[:160])
    if stamp(store) != post.get("version"):
        raise ValidationError("Store settings changed. Refresh and review before saving.")
    if post.get("operation") == "pause" and store.pk:
        store.enabled = False
        store.save(update_fields=["enabled", "updated_at"])
        return "pause"
    if post.get("operation") == "pause":
        raise ValidationError("There is no catalog to pause.")
    form = CatalogForm(post)
    if not form.is_valid():
        raise ValidationError([e for errors in form.errors.values() for e in errors])
    data = form.cleaned_data
    group, promo = data["price_list"], data["promotion"]
    current = lock_revision(studio, post.get("commerce_revision", "0")) if group or promo else "0"
    if access.membership is not None and access.scope("financials") != "all":
        if group or promo or any(p and (p["list"] or p["promotion"]) for p in (store.draft_catalog, store.published_catalog)):
            raise ValidationError("Studio catalog access required.")
    if group and group not in {str(pk) for pk in lists(store).values_list("pk", flat=True)}:
        raise ValidationError("Choose an available studio price list.")
    if group and not store.pk:
        store.currency = lists(store).get(pk=group).currency
    preset = data["preset"]
    if preset and (not group or preset not in {str(pk) for pk in StudioStorePreset.objects.filter(
            price_list_id=group, price_list__photographer=studio, archived=False).values_list("pk", flat=True)}):
        raise ValidationError("Apply a preset from this price list or choose custom settings.")
    if promo and promo not in {str(pk) for pk in StudioPromotion.objects.filter(photographer=studio).values_list("pk", flat=True)}:
        raise ValidationError("Choose an available promotion.")
    start, end = data["start"], data["end"]
    if start and end and start >= end:
        raise ValidationError("Choose a closing date after the opening date.")
    keys = list(dict.fromkeys(post.getlist("products")))
    plan = dict(preset=preset, list=group, promotion=promo, products=keys, message=data["message"],
                permission=data["allow"], start=start.isoformat() if start else "", end=end.isoformat() if end else "")
    from .print_photos import photo_scope
    previous = store.draft_catalog or store.published_catalog or {}
    plan["photos"] = photo_scope(gallery, post, previous.get("photos"))
    items = resolve(store, plan, preview=True)
    if len(items) != len(keys):
        raise ValidationError("Product availability changed. Review your selection.")
    if group:
        plan.update(schema=2, revision=current, currency=store.currency, snapshot={
            f"s{p.pk}": dict(name=p.name, price=str(p.price), image=p.image.name or "",
                             description=p.description, product_type=p.product_type) for p in items})
        if preset:
            source = StudioStorePreset.objects.get(pk=preset, price_list_id=group, price_list__photographer=studio)
            plan["fulfillment"] = source.fulfillment
        if promo:
            promotion = StudioPromotion.objects.get(pk=promo, photographer=studio)
            plan["promotion_terms"] = dict(code=promotion.code, percent=promotion.percent)
    if data["operation"] == "publish":
        if group and any(p.variant_id and p.variant.product.personalized for p in items):
            from .print_photos import eligible
            if not plan["photos"] or not eligible(gallery).exists():
                raise ValidationError("Choose eligible photos for personalized products.")
        baseline = store.published_catalog or {}
        if baseline.get("list") and baseline.get("revision", "0") != current and post.get("review_prices") != "on":
            raise ValidationError("Review and confirm current studio pricing before republishing.")
        if (gallery.archived_at or gallery.deleted_at or (gallery.expires_at and gallery.expires_at <= timezone.now())
                or gallery.status not in (Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED)
                or not keys or not data["allow"] or (end and end <= timezone.now())):
            raise ValidationError("Check gallery publication, products, print permission and closing date.")
        if not GalleryPermission.objects.select_for_update().filter(gallery=gallery, purchase_prints=True).exists():
            raise ValidationError("Enable print access separately before publishing.")
        store.published_catalog = plan
        store.enabled = True
        store.message, store.expires_at = data["message"], end
        store.draft_catalog = None
    else:
        store.draft_catalog = plan
    store.full_clean()
    store.save()
    return data["operation"]
