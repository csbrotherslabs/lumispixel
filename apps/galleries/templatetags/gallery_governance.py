from django import template
from apps.galleries.ownership_flags import management_enabled

register = template.Library()
register.simple_tag(management_enabled)


@register.simple_tag
def invitation_reviews(request, gallery, invitations):
    """Attach display state only. The locked POST handler decides eligibility again."""
    from django.utils import timezone
    from apps.accounts.erasure import account_erasure_under_review
    from apps.galleries.ownership import ownership_access_available

    reviewer = getattr(request, "user", None)
    if (not management_enabled() or not reviewer or not reviewer.is_authenticated
            or gallery.photographer.user_id != reviewer.pk or not reviewer.can_login):
        return {}

    by_email = {}
    for invite in invitations:
        invite.reviews = []
        by_email.setdefault(invite.email.lower(), invite)
    owners = {row.user_id: row.user for row in gallery.client_owners.select_related("user", "user__client_profile")}
    for owner in owners.values():
        invite = by_email.get(owner.email.lower())
        if invite:
            invite.registered_owner = True

    records = gallery.ownership_relinquishments.select_related(
        "user", "transfer", "transfer__replacement", "transfer__replacement__client_profile")
    pending = list(records.filter(status="pending").order_by("-created_at", "-pk"))
    focused = request.GET.get("review", "")
    items = pending.copy()
    if focused.isascii() and focused.isdigit() and len(focused) <= 18:
        closed = records.filter(pk=int(focused)).exclude(status="pending").first()
        if closed:
            items.append(closed)

    eligible = set()
    if pending:
        eligible = {pk for pk, owner in owners.items() if ownership_access_available(gallery, owner)}
    unmatched = []
    for item in items:
        invite = by_email.get(item.user.email.lower())
        transfer = getattr(item, "transfer", None)
        item.focused = str(item.pk) == focused
        if item.status == "pending":
            item.can_review = reviewer.pk not in owners and reviewer.pk != item.user_id and (
                not transfer or reviewer.pk != transfer.replacement_id)
            if not item.can_review:
                item.reason = "An independent photographer must review this request."
            elif item.ownership_revision != gallery.ownership_revision:
                item.reason = "Ownership has changed. Reject this request so the client can submit a new one."
            elif item.user_id not in eligible:
                item.reason = "The requesting owner is no longer eligible."
            elif transfer:
                if transfer.status == "pending":
                    item.waiting = True
                    item.reason = "Waiting for the replacement to accept ownership."
                elif transfer.status != "accepted" or not transfer.responded_at:
                    item.reason = "Replacement consent is missing. Reject this request to close it."
                elif (transfer.replacement_id in owners or
                      not ownership_access_available(gallery, transfer.replacement) or
                      account_erasure_under_review(transfer.replacement_id)):
                    item.reason = "The replacement is no longer eligible."
            elif not eligible.difference({item.user_id}):
                item.reason = "An eligible owner must remain. The client can propose a replacement for this request."
            if invite and getattr(invite, "signal", None) != "attention":
                invite.signal = "waiting" if getattr(item, "waiting", False) else "attention"
        elif (invite and not getattr(invite, "signal", None) and item.closed_by_id == reviewer.pk
              and item.closed_at and (timezone.now() - item.closed_at).total_seconds() < 30):
            invite.signal = "complete"
        if invite:
            invite.reviews.append(item)
            if item.focused:
                invite.focused = True
        else:
            unmatched.append(item)
    summary = {"count": len(pending), "owners": len(owners), "unmatched": unmatched,
               "attention": any(not getattr(item, "waiting", False) for item in pending)}
    _attach_removal(request, gallery, by_email, owners, summary)
    return summary


def _attach_removal(request, gallery, by_email, owners, summary):
    from django.utils import timezone
    from apps.galleries.deletion_ui import deletion_panel, deletion_review_enabled

    if deletion_review_enabled(request.user) and request.user.pk not in owners:
        summary["show_retention"] = True
    panel = deletion_panel(gallery, request.user, studio=True)
    if not panel:
        return
    focused = request.GET.get("removal")
    current = panel.get("pk")
    recent = (panel.get("outcome") in ("declined", "executed") and panel.get("closed")
              and (timezone.now() - panel["closed"]).total_seconds() < 30)
    if panel.get("removed_kind") and focused != str(panel["last_id"]):
        return
    if not current and not panel.get("stale") and not recent:
        if focused:
            summary["closed_link"] = True
        return
    summary["has_removal"] = True
    owner = owners.get(panel.get("requested_by"))
    invite = by_email.get(owner.email.lower()) if owner else None
    if current or panel.get("stale"):
        summary["count"] += 1
        attention = bool(panel.get("review") and not panel.get("retained") and not panel.get("unavailable"))
        summary["attention"] |= attention
        if invite:
            if attention or getattr(invite, "signal", None) != "attention":
                invite.signal = "attention" if attention else "waiting"
            invite.removal = panel
        else:
            summary["unmatched_removal"] = panel
    elif invite:
        if not getattr(invite, "signal", None):
            invite.signal = "complete"
        invite.removal = panel
    elif panel.get("removed_kind"):
        summary["unmatched_removal"] = panel
    if focused and focused == str(current or panel.get("last_id")) and invite:
        invite.focused = True
    elif focused and not panel.get("removed_kind"):
        summary["closed_link"] = True


@register.simple_tag
def gallery_attention(request, gallery):
    """Other tabs only need an indicator. Never generate media URLs here."""
    from apps.galleries.deletion_ui import deletion_review_enabled
    from apps.galleries.deletion_review import _retained
    from apps.galleries.models import GalleryDeletionRequest

    user = getattr(request, "user", None)
    if (not management_enabled() or not user or not user.is_authenticated
            or gallery.photographer.user_id != user.pk or not user.can_login):
        return False
    for item in gallery.ownership_relinquishments.filter(status="pending").select_related("transfer"):
        transfer = getattr(item, "transfer", None)
        if not transfer or transfer.status != "pending" or item.ownership_revision != gallery.ownership_revision:
            return True
    return (deletion_review_enabled(user) and not _retained(gallery)
            and gallery.deletion_requests.filter(status=GalleryDeletionRequest.Status.REVIEW,
                studio_id=gallery.photographer_id, gallery_public_id=gallery.public_id,
                ownership_revision=gallery.ownership_revision).exists()
            and not gallery.client_owners.filter(user=user).exists())
