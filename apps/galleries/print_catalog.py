"""The client-facing assortment, shared with the authorized studio preview."""
from .models import StoreProduct


def print_catalog(products):
    kind = StoreProduct.ProductType
    return products.filter(
        active=True, product_type__in=(kind.PRINT, kind.CANVAS, kind.FRAMED, kind.ALBUM),
    ).prefetch_related("variants")
