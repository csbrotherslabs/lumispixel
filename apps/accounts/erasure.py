"""Account-erasure interlocks, not authority to delete personal data.

Gallery assets and ownership records are independent of an account. A privacy
referral remains possible with unresolved dependencies; no assessment is an
authorization to erase data.
"""
from dataclasses import asdict, dataclass

from django.db.models import Q
from django.db.models.deletion import ProtectedError


@dataclass(frozen=True)
class ErasureDependencies:
    client_ownerships: int
    final_client_ownerships: int
    studio_galleries: int
    pending_ownership_requests: int
    ownership_history: int
    active_invitations: int
    unrevoked_tokens: int

    def as_counts(self):
        return asdict(self)


def assess_account_erasure(user, *, using="default"):
    """Minimized gallery dependency counts; never returns gallery or invite IDs."""
    from apps.galleries.models import (
        AccessToken, Gallery, GalleryClientOwner, GalleryInvitation,
        GalleryOwnershipRelinquishment,
    )
    from django.db.models import Count
    owned = GalleryClientOwner.objects.using(using).filter(user_id=user.pk)
    final = Gallery.objects.using(using).filter(pk__in=owned.values("gallery_id")).annotate(
        owner_count=Count("client_owners")).filter(owner_count=1).count()
    requests = GalleryOwnershipRelinquishment.objects.using(using).filter(
        Q(user_id=user.pk) | Q(transfer__replacement_id=user.pk))
    invites = GalleryInvitation.objects.using(using).filter(email__iexact=user.email) if user.email_verified else GalleryInvitation.objects.using(using).none()
    return ErasureDependencies(
        client_ownerships=owned.count(),
        final_client_ownerships=final,
        studio_galleries=Gallery.objects.using(using).filter(photographer__user_id=user.pk).count(),
        pending_ownership_requests=requests.filter(status=GalleryOwnershipRelinquishment.Status.PENDING).count(),
        ownership_history=requests.exclude(status=GalleryOwnershipRelinquishment.Status.PENDING).count(),
        active_invitations=invites.exclude(status=GalleryInvitation.Status.DISABLED).count(),
        unrevoked_tokens=AccessToken.objects.using(using).filter(invitation__in=invites, revoked_at__isnull=True).count(),
    )


def account_erasure_under_review(user_id):
    """Call while holding the prospective owner's user lock on acquisition."""
    from apps.internal_ops.iw13_models import GovernanceStatus, PrivacyRequest
    return PrivacyRequest.objects.filter(subject_id=user_id, kind=PrivacyRequest.Kind.ACCOUNT_ERASURE,
        status__in=(GovernanceStatus.OPEN, GovernanceStatus.REVIEW)).exists()


def guard_invited_account_delete(user, *, using):
    """Close the ORM deletion gap for invitations bound to an email, not a FK.

    Durable client-owner/history and studio-gallery relations use PROTECT.
    Non-governed hard deletion may not strand live email-based credentials.
    No implicit revocation or media cleanup is performed here.
    """
    from apps.galleries.models import AccessToken, GalleryInvitation
    invitations = GalleryInvitation.objects.using(using).filter(email__iexact=user.email)
    active = invitations.exclude(status=GalleryInvitation.Status.DISABLED)
    tokens = AccessToken.objects.using(using).filter(invitation__in=invitations, revoked_at__isnull=True)
    blocker = active.first() or tokens.first()
    if blocker is not None:
        raise ProtectedError("Account has unresolved gallery access; use the privacy review process.", [blocker])
