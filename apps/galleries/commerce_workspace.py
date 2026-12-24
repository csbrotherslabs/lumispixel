"""Owner-only commands. The studio lock serializes revisions with Store publication."""
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from .commerce_forms import (ListEditor, PresetEditor, PriceEditor, ProductEditor, PromotionEditor, VariantEditor)
from .commerce_policy import available_offers, lock_revision, revision
from .commerce_pricing import estimate
from .studio_catalog import (CommerceEvent, PRODUCT_TYPES, StudioPriceList, StudioPrint, StudioProduct,
                             StudioProductVariant, StudioPromotion, StudioStorePreset)

TABS = {"catalog": "Product Catalog", "pricing": "Pricing", "presets": "Store Presets"}
EDITORS = {"product": ProductEditor, "variant": VariantEditor, "list": ListEditor,
           "price": PriceEditor, "preset": PresetEditor, "promotion": PromotionEditor}


def offer_values(variant):
    product = variant.product
    label = "" if variant.label == "Standard" else f" · {variant.label}"
    return dict(name=product.name[:180-len(label)] + label, image=product.image.name or "",
                description=product.description, product_type=product.product_type)


def sync_product(product):
    for variant in product.variants.all():
        variant.product = product
        variant.offers.filter(price_list__photographer=product.photographer).update(**offer_values(variant))


def select_rows(rows, ids):
    if not ids or len(ids) > 250 or any(not k.isascii() or not k.isdigit() or len(k) > 18 for k in ids):
        raise ValidationError("Choose between one and 250 records.")
    selected = rows.filter(pk__in=ids)
    if selected.count() != len(ids):
        raise ValidationError("Selection changed. Refresh and try again.")
    return selected


def manage(studio, scope, rows, action, keys):
    targets = select_rows(rows, keys)
    if scope == "catalog":
        if action in dict(StudioProduct.STATES):
            targets.update(state=action)
        elif action == "duplicate":
            for product in targets:
                variants = list(product.variants.all())
                product.pk = None
                product.name = product.name[:173] + " (copy)"
                product.state = "draft"
                product.save()
                for variant in variants:
                    variant.pk = None
                    variant.product = product
                    variant.save()
        else:
            raise Http404
    elif scope == "presets":
        if action == "archived":
            targets.update(archived=True, is_default=False)
        elif action == "restore":
            targets.update(archived=False)
        elif action == "duplicate":
            for preset in targets:
                items = list(preset.products.filter(price_list=preset.price_list))
                if preset.promotion_id and preset.promotion.photographer_id != studio.pk:
                    raise ValidationError("Review the promotion before copying.")
                preset.pk = None
                preset.name = preset.name[:93] + " (copy)"
                preset.is_default = preset.archived = False
                preset.save()
                preset.products.set(items)
        else:
            raise Http404
    else:
        raise Http404


def save_editor(studio, kind, form, parent):
    if kind == "price":
        ids = []
        for variant, old, cost, price in form.changes:
            offer, _ = StudioPrint.objects.update_or_create(
                price_list=form.cleaned_data["price_list"], variant=variant,
                defaults=dict(**offer_values(variant), cost=cost, price=price, active=True))
            ids.append(offer.pk)
        return ids
    row = form.save(commit=False)
    if kind in ("list", "promotion", "product"):
        row.photographer = studio
    if kind == "variant":
        row.product = parent
    if kind == "preset" and row.is_default:
        StudioStorePreset.objects.filter(price_list__photographer=studio).update(is_default=False)
    new = row.pk is None
    row.full_clean()
    row.save()
    form.save_m2m()
    if kind == "product":
        if new:
            StudioProductVariant.objects.create(product=row)
        else:
            sync_product(row)
    elif kind == "variant":
        sync_product(parent)
    return [row.pk]


def preview_token(request):
    return [str(request.studio.pk), str(request.user.pk),
            sorted([k, v] for k, v in request.POST.lists() if k not in ("csrfmiddlewaretoken", "confirm"))]


def workspace(request, context):
    if request.studio_access.membership is not None or not request.studio_access.allows_view("financials"):
        raise PermissionDenied
    studio = request.studio
    version = revision(studio)
    post = request.POST if request.method == "POST" else None
    tab = request.GET.get("tab", "catalog")
    kind = request.GET.get("edit", "")
    if tab not in TABS or (kind and kind not in EDITORS):
        raise Http404
    products = StudioProduct.objects.filter(photographer=studio)
    variants = StudioProductVariant.objects.filter(product__photographer=studio).select_related("product")
    lists = StudioPriceList.objects.filter(photographer=studio).order_by("name", "pk")
    presets = StudioStorePreset.objects.filter(price_list__in=lists)
    promos = StudioPromotion.objects.filter(photographer=studio)
    prices = StudioPrint.objects.filter(price_list__in=lists).filter(
        Q(variant=None) | Q(variant__product__photographer=studio)).select_related("price_list", "variant__product")
    rows = {"catalog": products, "presets": presets, "pricing": prices}[tab]
    form = parent = preview = token = problem = None
    if kind:
        allowed = {"catalog": {"product", "variant"}, "pricing": {"price", "list"},
                   "presets": {"preset", "promotion"}}
        if kind not in allowed[tab]:
            raise Http404
        options = {}
        if kind == "variant":
            parent = lookup(products, request.GET.get("product", ""))
            variants = variants.filter(product=parent)
        if "id" in request.GET:
            editable = {"product": products, "variant": variants, "preset": presets.filter(archived=False), "list": lists}
            if kind not in editable:
                raise Http404
            options["instance"] = lookup(editable[kind], request.GET["id"])
        form = EDITORS[kind](post, request.FILES or None, **options)
        if kind == "list" and options:
            form.fields["currency"].disabled = True
        if kind in ("price", "preset"):
            form.fields["price_list"].queryset = lists
        if kind == "price":
            form.fields["variants"].queryset = variants.filter(active=True).exclude(product__state="archived").order_by("product__name", "pk")
            form.initial.update(price_list=request.GET.get("list"), variants=request.GET.getlist("variant"))
        if kind == "preset":
            form.fields["promotion"].queryset = promos
            form.fields["products"].queryset = available_offers(studio).select_related("price_list").order_by("price_list", "name")
    if post is not None and (not kind or form.is_valid()):
        try:
            with transaction.atomic():
                lock_revision(studio, post.get("revision"))
                if kind == "price" and not post.get("confirm"):
                    preview = [(v, old, cost, price, *estimate(price, cost)) for v, old, cost, price in form.changes]
                    token = signing.dumps(preview_token(request), salt="cw.price")
                else:
                    if kind == "price" and signing.loads(post["confirm"], salt="cw.price", max_age=900) != preview_token(request):
                        raise ValidationError("Values changed. Preview again before saving.")
                    if kind:
                        ids = save_editor(studio, kind, form, parent)
                        action = kind
                    else:
                        action = post.get("action")
                        ids = post.getlist("selected")
                        manage(studio, tab, rows, action, ids)
                    CommerceEvent.objects.create(photographer=studio, actor=str(request.user.pk),
                                                 action=f"{tab}.{action}", targets=ids)
                    return redirect(f"{request.path}?tab={tab}&saved=1")
        except (IntegrityError, signing.BadSignature):
            problem = "Duplicate record or expired preview. Refresh and review your changes."
        except ValidationError as exc:
            problem = " ".join(exc.messages)
    query = request.GET.get("q", "").strip()[:100]
    if query:
        rows = rows.filter(name__icontains=query)
    if tab == "catalog":
        if request.GET.get("state"):
            rows = rows.filter(state=request.GET["state"])
        if request.GET.get("category"):
            rows = rows.filter(product_type=request.GET["category"])
        rows = rows.prefetch_related(Prefetch("variants", queryset=variants.order_by("pk")))
    elif tab == "presets":
        rows = rows.select_related("price_list").prefetch_related(Prefetch("products", queryset=prices, to_attr="items"))
    elif request.GET.get("list"):
        rows = rows.filter(price_list=lookup(lists, request.GET["list"]))
    order = {"recent": "-pk", "az": "name", "za": "-name"}.get(request.GET.get("sort"), "-pk")
    page = Paginator(rows.order_by(order, "pk"), 24).get_page(request.GET.get("page"))
    if tab == "catalog":
        page_ids = [p.pk for p in page]
        amounts = {}
        for pk, currency, amount in prices.filter(variant__product_id__in=page_ids, active=True,
                variant__active=True).values_list("variant__product_id", "price_list__currency", "price"):
            ranges = amounts.setdefault(pk, {})
            low, high = ranges.get(currency, (amount, amount))
            ranges[currency] = (min(low, amount), max(high, amount))
        for product in page:
            product.ranges = amounts.get(product.pk, {}).items()
    if tab == "pricing":
        for item in page:
            item.profit, item.margin = estimate(item.price, item.cost)
    params = request.GET.copy()
    params.pop("page", None)
    params.pop("saved", None)
    context.update(tab=tab, tabs=TABS.items(), title=TABS[tab], kind=kind, form=form, parent=parent,
                   page=page, query=query, params=params.urlencode(), categories=PRODUCT_TYPES,
                   states=StudioProduct.STATES, lists=lists, promos=promos, revision=post.get("revision") if post is not None else version,
                   preview=preview, token=token, problem=problem)
    response = render(request, "photographer_workspace/commerce.html", context)
    response["Cache-Control"] = "private, no-store"
    return response


def lookup(rows, value):
    if not value.isascii() or not value.isdigit() or len(value) > 18:
        raise Http404
    return get_object_or_404(rows, pk=value)
