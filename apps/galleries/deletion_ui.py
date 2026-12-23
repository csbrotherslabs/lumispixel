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


def deletion_panel(gallery, user, *, studio=False):
    if (getattr(settings, "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED", False) is not True
            or getattr(settings, "GALLERY_DELETION_REQUESTS_ENABLED", False) is not True
            or not user.can_login or not user.email_verified or user.account_status != user.AccountStatus.ACTIVE):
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
        approvals = set(row.decisions.filter(choice="approve").values_list("owner_id", flat=True))
        panel.update(pk=row.pk, review=row.status == GalleryDeletionRequest.Status.REVIEW,
                     approved=user.pk in approvals, requester=user.pk == row.requester_id,
                     count=len(owners & approvals), progress=f"{len(owners & approvals)} of {len(owners)}",
                     opened=row.created_at)
        if studio and panel["review"]:
            from .deletion_review import _retained
            today = timezone.localdate()
            until = gallery.retention_until
            panel.update(
                can_date=gallery.retention_type in (Gallery.RetentionType.INDEFINITE, Gallery.RetentionType.UNTIL_DATE)
                         and gallery.scheduled_deletion_at is None,
                minimum=max(today, until or today).isoformat(), retained=_retained(gallery),
                execution=getattr(settings, "GALLERY_DELETION_EXECUTION_ENABLED", False) is True,
                orders=gallery.orders.exists(),
            )
    else:
        if row and (studio or (row.ownership_revision == gallery.ownership_revision
                               and str(user.pk) in row.owner_snapshot)):
            panel.update(last=row.get_status_display(), closed=row.closed_at)
        if not studio:
            panel["submission_id"] = str(uuid4())
    return panel


def browser_result(view):
    """Opt in via a native form. Preserve API receipts and authorization errors."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.POST.getlist("presentation") != ["ownership"]:
            return view(request, *args, **kwargs)
        try:
            response = view(request, *args, **kwargs)
        except Http404:
            return render(request, "galleries/deletion_result.html", {"unavailable": True}, status=404)
        if response.status_code not in (200, 409):
            return render(request, "galleries/deletion_result.html", {"unavailable": True}, status=response.status_code)
        data = json.loads(response.content)
        if data.get("status") == "executed":
            return redirect("galleries:deletion_receipt", request_id=data["request_id"])
        if "invitation_id" in kwargs:
            target = reverse("galleries:ownership_review", args=[kwargs["invitation_id"]])
        else:
            gallery_id = Gallery.objects.filter(public_id=kwargs["public_id"],
                photographer__user=request.user).values_list("pk", flat=True).first()
            if not gallery_id:
                return redirect("photographer_workspace:all_galleries")
            target = reverse("galleries:ownership_roster", args=[gallery_id])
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
    return render(request, "galleries/deletion_result.html", {"receipt": row.pk})
