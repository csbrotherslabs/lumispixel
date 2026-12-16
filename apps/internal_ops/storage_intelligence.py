"""Safe storage projections. All capacity metrics derive from retained DB evidence."""
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
from django.db.models import BigIntegerField, CharField, Count, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce
from django.http import Http404
from django.utils import timezone
from apps.accounts.models import PhotographerProfile
from apps.dashboard.tenant_integrity import consistent
from apps.galleries.models import Gallery, GalleryPhoto, GalleryMultipartUpload, GalleryStorageDeletion
from apps.galleries.storage_quota import quota_population
from .pagination import window
from .data_projection import workspace_label


def format_bytes(value):
    if value is None:
        return "Unavailable"
    value=int(value)
    for factor,unit in ((1024**4,"TiB"),(1024**3,"GiB"),(1024**2,"MiB"),(1024,"KiB")):
        if abs(value)>=factor:
            return f"{Decimal(value)/factor:,.1f} {unit}"
    return f"{value:,} B"


def storage_population(ids):
    logical=consistent(Gallery.objects.filter(photographer_id=OuterRef("pk"))).order_by().values("photographer_id").annotate(total=Sum("storage_used")).values("total")
    return quota_population(PhotographerProfile.objects.filter(pk__in=ids)).annotate(
        logical=Coalesce(Subquery(logical,output_field=BigIntegerField()),Value(0),output_field=BigIntegerField())
    ).values("pk","logical","quota_used","quota_reserved")


def platform_capacity_counts():
    # No correlated query per photographer for fleet-level stock totals.
    from django.db import connection
    # Independent scalar subqueries share one statement snapshot; no per-studio scan.
    quote=connection.ops.quote_name
    gallery=quote(Gallery._meta.db_table)
    upload=quote(GalleryMultipartUpload._meta.db_table)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT (SELECT COALESCE(SUM(storage_used),0) FROM {gallery}), "
                       f"(SELECT COALESCE(SUM(file_size),0) FROM {upload} WHERE completed_at IS NULL AND aborted_at IS NULL), "
                       f"(SELECT COUNT(*) FROM {upload} WHERE completed_at IS NULL AND aborted_at IS NULL)")
        used,held,count=map(int,cursor.fetchone())
    return used,held,count


def platform_capacity():
    used,held,count=platform_capacity_counts()
    total=used+held
    return {"quota_used":format_bytes(used),"reserved":format_bytes(held),
            "committed":format_bytes(total),"active_uploads":count,
            "billed_percent":int(Decimal(used)*100/total) if total>0 else 0,
            "reserved_percent":100-int(Decimal(used)*100/total) if total>0 else 0,
            "has_commitment":total>0}


def quota_fields(pop, allowance):
    used=int(pop["quota_used"]); reserved=int(pop["quota_reserved"]); logical=int(pop["logical"])
    committed=used+reserved
    numeric=allowance is not None and allowance.limit_type=="numeric" and allowance.value is not None and allowance.value>=0
    limit=int(allowance.value) if numeric else None
    return {"quota_used":format_bytes(used),"reserved":format_bytes(reserved),"committed":format_bytes(committed),
        "quarantined":format_bytes(used-logical),"committed_bytes":committed,
        "remaining":format_bytes(max(limit-committed,0)) if numeric else ("No numeric limit" if allowance and allowance.limit_type in ("unlimited","custom") else "Unavailable"),
        "overage":format_bytes(max(committed-limit,0)) if numeric else "Unavailable",
        "capacity_percent":round(Decimal(committed)*100/limit) if limit else None,
        "capacity_status":("Over quota" if committed>limit else "Near limit" if limit and committed*100>=limit*90 else "Within quota") if numeric else "No numeric limit" if allowance and allowance.limit_type in ("unlimited","custom") else "Unknown"}


def _id(value):
    if not value.isascii() or not value.isdigit() or len(value)>18 or int(value)<1:
        raise Http404("Unknown workspace")
    return int(value)


def reconciliation(request, *, selected=None, preview=False):
    raw=request.GET.get("workspace","").strip() if selected is None else str(selected)
    if not raw:
        rows,nav=window(request,PhotographerProfile.objects.values("pk"),("pk",),key="cursor_storage_reconcile")
        return {"reconcile_workspaces":[{"id":row["pk"],"label":workspace_label(row["pk"])} for row in rows],"reconcile_nav":nav}
    workspace=_id(raw)
    pop=list(storage_population([workspace]))
    if not pop:
        raise Http404("Unknown workspace")
    pop=pop[0]
    galleries=Gallery._base_manager.filter(photographer_id=workspace)
    if preview:
        rows=list(galleries.order_by("-storage_used","-pk").values("pk","storage_used","image_count")[:5])
        nav={}
    else:
        rows,nav=window(request,galleries.values("pk","storage_used","image_count"),("pk",),key="cursor_storage_gallery")
    ids=[r["pk"] for r in rows]
    photos=consistent(GalleryPhoto.objects.filter(gallery_id__in=ids,photographer_id=workspace,
        status=GalleryPhoto.Status.COMPLETED)).exclude(file="")
    sums={r["gallery_id"]:r for r in photos.order_by().values("gallery_id").annotate(bytes=Sum("file_size"),count=Count("pk"))}
    valid=set(consistent(galleries.filter(pk__in=ids)).values_list("pk",flat=True))
    results=[]
    for row in rows:
        measured=sums.get(row["pk"],{})
        observed=int(measured.get("bytes",0)); count=measured.get("count",0)
        results.append({"id":row["pk"],"recorded":format_bytes(row["storage_used"]),"photo_bytes":format_bytes(observed),
            "difference":format_bytes(int(row["storage_used"])-observed),"count":row["image_count"],"photo_count":count,
            "status":"Ownership review" if row["pk"] not in valid else "Matches" if row["storage_used"]==observed and row["image_count"]==count else "Review mismatch"})
    active=GalleryMultipartUpload._base_manager.filter(photographer_id=workspace,completed_at__isnull=True,aborted_at__isnull=True)
    invalid=active.exclude(pk__in=consistent(active).values("pk")).count()
    return {"reconcile_workspace":workspace,"reconcile_quota":quota_fields(pop,None),"reconcile_rows":results,
        "reconcile_gallery_nav":nav,"invalid_reservations":invalid,
        "invalid_galleries":galleries.exclude(pk__in=consistent(galleries).values("pk")).count()}


def upload_context(request):
    """One active directory per request; legacy photo-state/cursor links still work."""
    tab=request.GET.get("tab")
    if tab is None:
        tab="photos" if "photo_state" in request.GET or "cursor_photo_upload" in request.GET else "multipart"
    if tab not in ("multipart","photos"):
        raise Http404("Unknown upload directory")
    status=request.GET.get("state","attention")
    photo_status=request.GET.get("photo_state","")
    if status not in ("","attention","active","stale","completed","aborted","conflict"):
        raise Http404("Unknown upload filter")
    if photo_status not in ("","all",*GalleryPhoto.Status.values):
        raise Http404("Unknown photo upload state")
    q=request.GET.get("q","").strip()[:160]
    def search(qs):
        return qs.annotate(_workspace=Cast("photographer_id",CharField()),_gallery=Cast("gallery_id",CharField())).filter(Q(_workspace__icontains=q)|Q(_gallery__icontains=q)) if q else qs
    if tab=="multipart":
        qs,predicates,cutoff=multipart_population()
        counts=qs.aggregate(**{k:Count("pk",filter=v) for k,v in predicates.items()})
        if status=="attention":
            qs=qs.filter(predicates["active"]|predicates["conflict"])
        elif status:
            qs=qs.filter(predicates[status])
        rows,nav=window(request,search(qs).values("pk","photographer_id","gallery_id","file_size","created_at","last_activity_at","completed_at","aborted_at"),("-created_at","-pk"),key="cursor_upload")
        for row in rows:
            row["workspace"]=workspace_label(row["photographer_id"])
            row["size"]=format_bytes(row["file_size"])
            row["activity"]=row["last_activity_at"] or row["created_at"]
            row["status"]="Conflict" if row["completed_at"] and row["aborted_at"] else "Completed" if row["completed_at"] else "Aborted" if row["aborted_at"] else "Stale candidate" if row["activity"]<cutoff else "Active"
        return {"upload_tab":tab,"storage_state":status,"storage_states":(("attention","Needs attention"),*tuple((k,k.title()) for k in predicates)),"upload_counts":counts,"upload_rows":rows,"upload_nav":nav}
    photo_qs=consistent(GalleryPhoto.objects.filter(gallery_id__in=consistent(Gallery.objects.all()).values("pk")))
    photo_counts=photo_qs.aggregate(**{k:Count("pk",filter=Q(status=k)) for k in GalleryPhoto.Status.values})
    if photo_status!="all":
        photo_qs=photo_qs.filter(status=photo_status) if photo_status else photo_qs.exclude(status=GalleryPhoto.Status.COMPLETED)
    photo_rows,photo_nav=window(request,search(photo_qs).values("pk","photographer_id","gallery_id","status","file_size","updated_at"),("-updated_at","-pk"),key="cursor_photo_upload")
    for row in photo_rows:
        row["workspace"]=workspace_label(row["photographer_id"])
        row["size"]=format_bytes(row["file_size"])
        row["status"]=dict(GalleryPhoto.Status.choices).get(row["status"],"Unknown")
    return {"upload_tab":tab,"photo_upload_counts":photo_counts,"photo_upload_rows":photo_rows,"photo_upload_nav":photo_nav,
        "photo_status":photo_status,"photo_statuses":GalleryPhoto.Status.choices}


def deletion_context(request):
    status=request.GET.get("state","attention")
    if status not in ("","attention","pending","retry","exhausted","completed"):
        raise Http404("Unknown deletion filter")
    qs,predicates,max_attempts=deletion_population()
    counts=qs.aggregate(**{k:Count("pk",filter=v) for k,v in predicates.items()})
    if status=="attention": qs=qs.filter(completed_at__isnull=True)
    elif status: qs=qs.filter(predicates[status])
    q=request.GET.get("q","").strip()[:160]
    if q: qs=qs.annotate(_workspace=Cast("photographer_id",CharField()),_gallery=Cast("gallery_id",CharField())).filter(Q(_workspace__icontains=q)|Q(_gallery__icontains=q))
    rows,nav=window(request,qs.values("pk","photographer_id","gallery_id","storage_backend","attempts","last_attempt_at","completed_at","created_at"),("-created_at","-pk"),key="cursor_deletion")
    for row in rows:
        row["workspace"]=workspace_label(row["photographer_id"]) if row["photographer_id"] else "Unavailable"
        row["status"]="Completed" if row["completed_at"] else "Exhausted" if row["attempts"]>=max_attempts else "Retry" if row["attempts"] else "Pending"
    return {"storage_state":status,"storage_states":(("attention","Needs attention"),*tuple((k,k.title()) for k in predicates)),"deletion_counts":counts,"deletion_rows":rows,"deletion_nav":nav}


def multipart_population():
    qs=consistent(GalleryMultipartUpload.objects.all()).filter(gallery_id__in=consistent(Gallery.objects.all()).values("pk"))
    cutoff=timezone.now()-timedelta(seconds=settings.B2_MULTIPART_STALE_AFTER_SECONDS)
    active=Q(completed_at__isnull=True,aborted_at__isnull=True)
    stale=active & (Q(last_activity_at__lt=cutoff)|Q(last_activity_at__isnull=True,created_at__lt=cutoff))
    predicates={"active":active,"stale":stale,"completed":Q(completed_at__isnull=False,aborted_at__isnull=True),
        "aborted":Q(aborted_at__isnull=False,completed_at__isnull=True),"conflict":Q(completed_at__isnull=False,aborted_at__isnull=False)}
    return qs,predicates,cutoff


def deletion_population():
    max_attempts=settings.GALLERY_STORAGE_DELETION_MAX_ATTEMPTS
    qs=GalleryStorageDeletion.objects.all()
    pending=Q(completed_at__isnull=True)
    predicates={"pending":pending & Q(attempts=0),"retry":pending & Q(attempts__gt=0,attempts__lt=max_attempts),
        "exhausted":pending & Q(attempts__gte=max_attempts),"completed":Q(completed_at__isnull=False)}
    return qs,predicates,max_attempts


def storage_health():
    """Two aggregate statements, same populations as the operational directories."""
    uploads,up,_=multipart_population()
    deletes,dp,_=deletion_population()
    u=uploads.aggregate(stale=Count("pk",filter=up["stale"]),conflict=Count("pk",filter=up["conflict"]),completed=Count("pk",filter=up["completed"]))
    d=deletes.aggregate(**{k:Count("pk",filter=dp[k]) for k in ("pending","retry","exhausted")})
    return {"stale":u["stale"],"conflict":u["conflict"],"completed_uploads":u["completed"],**d}


def capacity_presentation(row):
    """Presentation only: clamp bars, not the underlying quota utilization."""
    percent=row["capacity_percent"]
    row["bar_percent"]=max(0,min(100,percent)) if percent is not None else None
    row["tone"]={"Over quota":"danger","Near limit":"warning","Within quota":"normal"}.get(row["capacity_status"],"neutral")
    return row
