"""Role-scoped presentation for the existing deletion commands."""
import json
from functools import wraps
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import Gallery, GalleryDeletionRequest
from .ownership import owner_ids


def deletion_review_enabled(user):
    return (getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False) is True
            and getattr(settings, "GALLERY_DELETION_REQUESTS_ENABLED", False) is True
            and user.can_login and user.email_verified and user.account_status == user.AccountStatus.ACTIVE)


def _removal_previews(gallery, photos, *, studio):
    """Only issue short-lived display variants for an authorized, bounded selection."""
    from django.core.exceptions import ImproperlyConfigured
    from apps.dashboard.tenant_integrity import consistent
    from .asset_removal import eligible
    from .models import GalleryPermission

    if not photos or (not studio and GalleryPermission.objects.filter(gallery=gallery, view_gallery=False).exists()):
        return
    allowed = set(consistent(eligible(gallery, "photos")).filter(
        pk__in=[photo.pk for photo in photos]).values_list("pk", flat=True))
    for photo in photos:
        if photo.pk in allowed:
            photo.gallery = gallery
            try:
                photo.removal_thumbnail = photo.thumbnail_url
                photo.removal_preview = photo.delivery_url
            except ImproperlyConfigured:
                photo.removal_thumbnail = photo.removal_preview = ""


def deletion_panel(gallery, user, *, studio=False, params=None):
    from django.core.paginator import Paginator
    from .asset_removal import LIMIT, eligible, enabled, fingerprint, resolve
    if not deletion_review_enabled(user):
        return None
    owners = owner_ids(gallery)
    if studio:
        if gallery.photographer.user_id != user.pk or user.pk in owners:
            return None
    elif user.pk not in owners:
        return None
    row = gallery.deletion_requests.order_by("-created_at", "-pk").first()
    if not owners and not row:
        return None
    panel = {"studio": studio, "total": len(owners), "revision": gallery.ownership_revision}
    if row and row.status in GalleryDeletionRequest.OPEN_STATES:
        if (not owners or row.owner_snapshot != sorted(map(str, owners))
                or row.gallery_public_id != gallery.public_id or row.studio_id != gallery.photographer_id
                or row.ownership_revision != gallery.ownership_revision or row.requester_id not in owners):
            return {**panel, "stale": True}
        if studio:
            panel["requested_by"] = row.requester_id
        approvals = set(row.decisions.filter(choice="approve").values_list("owner_id", flat=True))
        panel.update(pk=row.pk, review=row.status == GalleryDeletionRequest.Status.REVIEW,
                     approved=user.pk in approvals, requester=user.pk == row.requester_id,
                     remaining=len(owners - approvals), count=len(owners & approvals), progress=f"{len(owners & approvals)} of {len(owners)}",
                     opened=row.created_at)
        if row.asset_scope is not None:
            panel["asset_kind"] = row.asset_scope["kind"]
            panel["asset_token"] = fingerprint(row.asset_scope)
            try:
                if not enabled():
                    raise Http404
                panel["selection"] = resolve(gallery, row.asset_scope, lock=False)
            except Http404:
                panel["unavailable"] = True
        if studio and panel["review"] and not panel.get("unavailable"):
            from .deletion_review import _privacy_hold, _retained
            today = timezone.localdate()
            until = gallery.retention_until
            panel.update(
                can_date=gallery.retention_type in (Gallery.RetentionType.INDEFINITE, Gallery.RetentionType.UNTIL_DATE)
                         and gallery.scheduled_deletion_at is None,
                minimum=max(today, until or today).isoformat(), retained=_retained(gallery),
                execution=getattr(settings, "GALLERY_DELETION_EXECUTION_ENABLED", False) is True,
                orders=gallery.orders.exists(),
                blocked=_privacy_hold(gallery, owners | {user.pk}),
            )
    else:
        if row and (studio or (row.ownership_revision == gallery.ownership_revision
                               and str(user.pk) in row.owner_snapshot)):
            label = row.get_status_display()
            if row.asset_scope is not None:
                label = "Selection removed" if row.status == "executed" else "Asset removal · " + label
            panel.update(last=label, closed=row.closed_at)
            if studio and row.studio_id == gallery.photographer_id and row.gallery_public_id == gallery.public_id:
                if row.status == "executed" and row.asset_scope:
                    panel.update(removed_kind=row.asset_scope["kind"], removed_count=len(row.asset_scope["ids"]))
                panel.update(last_id=row.pk, requested_by=row.requester_id, outcome=row.status)
        if not studio:
            panel["submission_id"] = str(uuid4())
            if enabled():
                for kind in ("photos", "albums"):
                    rows = eligible(gallery, kind).order_by("pk")
                    panel[kind] = Paginator(rows, LIMIT).get_page((params or {}).get(kind))
    if panel.get("photos"):
        _removal_previews(gallery, panel["photos"], studio=studio)
    elif panel.get("asset_kind") == "photos" and panel.get("selection"):
        _removal_previews(gallery, panel["selection"], studio=studio)
    return panel


def invitation_review_url(gallery_id, request_id):
    path = reverse("photographer_workspace:gallery_workspace", args=[gallery_id])
    return f"{path}?tab=client-access&removal={request_id}#gallery-deletion"


def browser_result(view):
    """Opt in via a native form. Preserve API receipts and authorization errors."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        inline = "public_id" in kwargs and request.POST.getlist("presentation") == ["invitations"]
        if not inline and request.POST.getlist("presentation") != ["ownership"]:
            return view(request, *args, **kwargs)
        try:
            response = view(request, *args, **kwargs)
        except Http404:
            return render(request, "galleries/deletion_result.html", {"unavailable": True}, status=404)
        if response.status_code not in (200, 409):
            return render(request, "galleries/deletion_result.html", {"unavailable": True}, status=response.status_code)
        data = json.loads(response.content)
        executed = data.get("status") == "executed"
        if executed and "public_id" in kwargs and "asset_kind" not in data:
            messages.success(request, "Gallery deleted. Media cleanup is queued.")
            return redirect("photographer_workspace:all_galleries")
        if executed and not (inline and data.get("asset_kind") in ("photos", "albums")):
            return redirect("galleries:deletion_receipt", request_id=data["request_id"])
        if "invitation_id" in kwargs:
            target = reverse("galleries:ownership_review", args=[kwargs["invitation_id"]])
        else:
            gallery_id = Gallery.objects.filter(public_id=kwargs["public_id"],
                photographer__user=request.user).values_list("pk", flat=True).first()
            if not gallery_id:
                return redirect("photographer_workspace:all_galleries")
            target = reverse("galleries:ownership_roster", args=[gallery_id])
        if executed:
            return redirect(invitation_review_url(gallery_id, data["request_id"]))
        if response.status_code == 409:
            messages.error(request, data["error"], extra_tags="gallery-deletion")
        else:
            feedback = {
                "declined": "Request declined. The gallery is unchanged.",
                "withdrawn": "Request withdrawn. The gallery is unchanged.",
                "rejected": "Deletion rejected. The request is closed.",
                "revoked": "Approval withdrawn. The request is closed.",
            }.get(data.get("status"), "Request updated.")
            if request.POST.get("action") == "set_retention":
                feedback = "Retention date saved."
            messages.success(request, feedback, extra_tags="gallery-deletion")
        if inline:
            return redirect(invitation_review_url(gallery_id, kwargs["request_id"]))
        return redirect(target + "#gallery-deletion")
    return wrapped


@login_required
@require_GET
@never_cache
def deletion_receipt(request, request_id):
    if (not request.user.can_login or not request.user.email_verified
            or request.user.account_status != request.user.AccountStatus.ACTIVE
            or not 0 < request_id < 2**63):
        raise Http404
    row = get_object_or_404(GalleryDeletionRequest, pk=request_id, status="executed",
                            events__kind="executed", events__actor_id=request.user.pk)
    return render(request, "galleries/deletion_result.html", {
        "receipt": row.pk, "asset_kind": (row.asset_scope or {}).get("kind"),
    })
