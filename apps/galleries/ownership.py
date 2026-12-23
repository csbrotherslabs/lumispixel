"""Read-only ownership policy foundation; mutation and approval workflows follow."""
from .models import GalleryClientOwner


def owner_ids(gallery):
    """Return the complete quorum, including unavailable or unverified owners."""
    return frozenset(GalleryClientOwner.objects.filter(gallery=gallery).values_list("user_id", flat=True))


def is_verified_client_owner(gallery, user):
    """Ownership is explicit and does not imply permission to view gallery media."""
    if not user.is_authenticated or not user.email_verified or not user.has_client_profile:
        return False
    return GalleryClientOwner.objects.filter(gallery=gallery, user=user).exists()


def relinquishment_eligible(gallery, user):
    """A conservative preflight, not authorization to mutate the roster."""
    owners = owner_ids(gallery)
    return user.pk in owners and len(owners) > 1
