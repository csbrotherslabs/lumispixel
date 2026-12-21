"""Canonical relational ownership checks for operational query boundaries.

Raw model managers remain available for trusted maintenance and integrity audits.
Do not silently repair ownership mismatches: quarantine them from tenant reads,
report identifiers to operators, and require an explicit repair decision.
"""
from django.apps import apps
from django.db.models import F, Q, Subquery

# (left path, right path, nullable relations which make the comparison optional).
# All checks use a base-table subquery so the caller can safely row-lock without
# joining a nullable relation into the outer SELECT FOR UPDATE.
CHECKS = {
    "clients.client": (("converted_lead__photographer_id", "photographer_id", ("converted_lead",)),),
    "clients.clientnote": (("client__photographer_id", "photographer_id", ()),),
    "clients.clienttask": (("client__photographer_id", "photographer_id", ("client",)),
                           ("lead__photographer_id", "photographer_id", ("lead",))),
    "clients.clientactivity": (("client__photographer_id", "photographer_id", ("client",)),
        ("lead__photographer_id", "photographer_id", ("lead",)),
        ("booking__photographer_id", "photographer_id", ("booking",)),
        ("booking__client__photographer_id", "photographer_id", ("booking",)),
        ("booking__client_id", "client_id", ("booking", "client"))),
    "clients.clientsession": (("client__photographer_id", "photographer_id", ()),),
    "clients.contract": (("booking__photographer_id", "photographer_id", ()),
        ("client__photographer_id", "photographer_id", ()), ("booking__client_id", "client_id", ()),
        ("template__photographer_id", "photographer_id", ("template",))),
    "clients.contractsignature": (("contract__photographer_id", "photographer_id", ()),
        ("contract__client_id", "client_id", ()), ("client__photographer_id", "photographer_id", ())),
    "clients.contractphotographersignature": (("contract__photographer_id", "photographer_id", ()),),
    "clients.minisessionslotbooking": (("client__photographer_id", "photographer_id", ()),
        ("slot__mini_session__photographer_id", "photographer_id", ())),
    "clients.clientinvoice": (("client__photographer_id", "photographer_id", ()),
        ("booking__photographer_id", "photographer_id", ("booking",)),
        ("booking__client_id", "client_id", ("booking",))),
    "clients.invoiceactivity": (("invoice__photographer_id", "photographer_id", ()),
        ("invoice__client__photographer_id", "photographer_id", ())),
    "clients.invoicepayment": (("invoice__photographer_id", "photographer_id", ()),
        ("invoice__client__photographer_id", "photographer_id", ())),
    "clients.paymentrefund": (("payment__photographer_id", "photographer_id", ()),
        ("payment__invoice__photographer_id", "photographer_id", ()),
        ("payment__invoice__client__photographer_id", "photographer_id", ())),
    "clients.invoicecredit": (("invoice__photographer_id", "photographer_id", ()),
        ("invoice__client__photographer_id", "photographer_id", ())),
    "galleries.gallery": (("client__photographer_id", "photographer_id", ("client",)),
        ("booking__photographer_id", "photographer_id", ("booking",)),
        ("booking__client__photographer_id", "photographer_id", ("booking",)),
        ("booking__client_id", "client_id", ("booking", "client"))),
    "galleries.galleryactivity": (("gallery__photographer_id", "photographer_id", ()),),
    "galleries.galleryanalyticsevent": (("gallery__photographer_id", "photographer_id", ()),
        ("related_photo__gallery_id", "gallery_id", ("related_photo",)),
        ("related_photo__photographer_id", "photographer_id", ("related_photo",)),
        ("related_album__gallery_id", "gallery_id", ("related_album",))),
    "galleries.galleryphoto": (("gallery__photographer_id", "photographer_id", ()),
        ("multipart_upload__gallery_id", "gallery_id", ("multipart_upload",)),
        ("multipart_upload__photographer_id", "photographer_id", ("multipart_upload",))),
    "galleries.gallerymultipartupload": (("gallery__photographer_id", "photographer_id", ()),),
    "galleries.album": (("cover_photo__gallery_id", "gallery_id", ("cover_photo",)),
        ("cover_photo__photographer_id", "gallery__photographer_id", ("cover_photo",))),
    "galleries.albumphoto": (("album__gallery_id", "photo__gallery_id", ()),
        ("photo__photographer_id", "album__gallery__photographer_id", ())),
    "galleries.galleryphotocomment": (("photo__gallery_id", "gallery_id", ()),
        ("photo__photographer_id", "gallery__photographer_id", ()),
        ("invitation__gallery_id", "gallery_id", ("invitation",)),
        ("parent__gallery_id", "gallery_id", ("parent",)),
        ("parent__photo_id", "photo_id", ("parent",))),
    "galleries.gallerystore": (("gallery__photographer_id", "photographer_id", ()),),
    "galleries.storeproduct": (("gallery__photographer_id", "photographer_id", ()),
        ("store__photographer_id", "photographer_id", ()), ("store__gallery_id", "gallery_id", ())),
    "galleries.galleryorder": (("gallery__photographer_id", "photographer_id", ()),
        ("store__photographer_id", "photographer_id", ()), ("store__gallery_id", "gallery_id", ())),
    "galleries.galleryorderitem": (("product__gallery_id", "order__gallery_id", ("product",)),
        ("variant__product_id", "product_id", ("variant", "product")),
        ("variant__product__gallery_id", "order__gallery_id", ("variant",))),
    "galleries.discountcode": (("gallery__photographer_id", "photographer_id", ()),),
    "dashboard.review": (("client__photographer_id", "photographer_id", ("client",)),),
    "dashboard.reviewrequest": (("client__photographer_id", "photographer_id", ()),
        ("booking__photographer_id", "photographer_id", ("booking",)),
        ("booking__client_id", "client_id", ("booking",))),
    "dashboard.referrallink": (("client__photographer_id", "photographer_id", ("client",)),
        ("campaign__photographer_id", "photographer_id", ("campaign",))),
    "dashboard.referralattribution": (("referral_link__photographer_id", "photographer_id", ()),
        ("lead__photographer_id", "photographer_id", ()), ("booking__photographer_id", "photographer_id", ("booking",))),
    "dashboard.studiomembership": (("access_role__studio_id", "studio_id", ("access_role",)),),
    "marketplace.platformbooking": (("session__photographer_id", "photographer_id", ()),
        ("session__client__photographer_id", "photographer_id", ())),
    "workflows.automationexecution": (("rule__photographer_id", "photographer_id", ()),),
    "visual_search.facedeletionreview": (("photo__gallery_id", "gallery_id", ()),
        ("photo__photographer_id", "gallery__photographer_id", ())),
}

def consistent(queryset):
    """Exclude records with mismatched ownership, including optional relations."""
    checks = CHECKS.get(queryset.model._meta.label_lower)
    if not checks:
        return queryset
    valid = queryset.model._base_manager.using(queryset.db).all()
    for left, right, optional in checks:
        condition = Q(**{left: F(right)})
        for relation in optional:
            condition |= Q(**{relation + "__isnull": True})
        valid = valid.filter(condition)
    return queryset.filter(pk__in=Subquery(valid.order_by().values("pk")))


def inconsistent(queryset):
    return queryset.exclude(pk__in=Subquery(consistent(queryset).order_by().values("pk")))


def audit_integrity(using="default"):
    """Counts and bounded record IDs only; never log client or gallery content."""
    for label in sorted(CHECKS):
        model = apps.get_model(label)
        invalid = inconsistent(model._base_manager.using(using).all())
        count = invalid.count()
        if count:
            yield {"model": label, "count": count,
                   "sample_ids": list(invalid.order_by("pk").values_list("pk", flat=True)[:25])}
    # Assignment through tables may be inconsistent even if both parent
    # records are individually valid. Do not silently reassign or delete.
    for label, owner in (("clients.client", "photographer"), ("clients.clientsession", "photographer"),
        ("clients.minisession", "photographer"), ("galleries.gallery", "photographer"),
        ("dashboard.scheduleconstraint", "studio")):
        model = apps.get_model(label)
        relation = model._meta.get_field("assigned_members")
        through = relation.remote_field.through
        source, target = relation.m2m_field_name(), relation.m2m_reverse_field_name()
        invalid = through._base_manager.using(using).exclude(**{
            source + "__" + owner + "_id": F(target + "__studio_id")})
        count = invalid.count()
        if count:
            yield {"model": through._meta.label_lower, "count": count,
                   "sample_ids": list(invalid.order_by("pk").values_list("pk", flat=True)[:25])}

    # Order-item photo links must reference photos from the order's own gallery.
    item = apps.get_model("galleries", "GalleryOrderItem")
    relation = item._meta.get_field("selected_photos")
    through = relation.remote_field.through
    source, target = relation.m2m_field_name(), relation.m2m_reverse_field_name()
    invalid = through._base_manager.using(using).exclude(**{
        target + "__gallery_id": F(source + "__order__gallery_id"),
        target + "__photographer_id": F(source + "__order__photographer_id"),
    })
    count = invalid.count()
    if count:
        yield {"model": through._meta.label_lower, "count": count,
               "sample_ids": list(invalid.order_by("pk").values_list("pk", flat=True)[:25])}
