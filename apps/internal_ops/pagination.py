"""Count-free forward keyset pages over already authorized querysets."""
from hashlib import sha256

from django.core import signing
from django.core.exceptions import ValidationError
from django.db.models import Q


def window(request, queryset, order, *, size=50, key="cursor"):
    # Cursor is navigation state, never authorization. Scope and filters must
    # already have been applied by the caller. Bind to route and filter state.
    if not 1 <= size <= 100 or not order or order[-1].lstrip("-") != "pk":
        raise ValueError("A bounded page and unique final sort key are required.")
    params = request.GET.copy()
    base = params.copy()
    for name in list(base):
        if name.startswith("cursor"):
            del base[name]
    route = getattr(getattr(request, "resolver_match", None), "view_name", "")
    signature = sha256(repr((route, request.path_info, key, order, sorted(base.lists()))).encode()).hexdigest()
    token = params.get(key, "")
    if token and len(token) <= 2048:
        try:
            payload = signing.loads(token, salt="internal.keyset.v1")
            if payload["scope"] != signature or len(payload["values"]) != len(order):
                raise ValueError("Cursor scope changed")
            values = []
            for name, value in zip(order, payload["values"]):
                field = queryset.model._meta.pk if name.lstrip("-") == "pk" else queryset.model._meta.get_field(name.lstrip("-"))
                values.append(field.to_python(value))
            predicate = Q(pk__in=[])
            prefix = Q()
            for name, value in zip(order, values):
                field = name.lstrip("-")
                op = "lt" if name.startswith("-") else "gt"
                predicate |= prefix & Q(**{f"{field}__{op}": value})
                prefix &= Q(**{field: value})
            queryset = queryset.filter(predicate)
        except (signing.BadSignature, ValidationError, ValueError, TypeError, KeyError, OverflowError):
            token = ""
    else:
        token = ""
    rows = list(queryset.order_by(*order)[:size+1])
    more = len(rows) > size
    rows = rows[:size]
    first_params = params.copy()
    first_params.pop(key, None)
    nav = {"first_url": "?" + first_params.urlencode() if token else "", "next_url": ""}
    if more:
        row = rows[-1]
        values = [str(row[name.lstrip("-")] if isinstance(row, dict) else getattr(row, name.lstrip("-"))) for name in order]
        params[key] = signing.dumps({"scope": signature, "values": values}, salt="internal.keyset.v1")
        nav["next_url"] = "?" + params.urlencode()
    return rows, nav
