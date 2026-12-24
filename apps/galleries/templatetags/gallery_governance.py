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
    return {"count": len(pending), "owners": len(owners), "unmatched": unmatched}
