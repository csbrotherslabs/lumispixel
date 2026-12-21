"""Persisted, studio-scoped setup progress for workspace owners."""
from django.db.models import Exists
from apps.accounts.models import PhotographerProfile
from apps.dashboard.workspace_links import reverse

from apps.clients.models import Client, ClientSession
from apps.galleries.models import GalleryActivity, GalleryPhoto


def build_onboarding(access):
    if access.membership is not None:
        return None
    studio = access.studio
    # Four independent existence checks share one database round trip.
    # Preserve the original predicates (including historical share events).
    flags = PhotographerProfile.objects.filter(pk=studio.pk).annotate(
        has_client=Exists(Client.objects.filter(photographer=studio)),
        has_booking=Exists(ClientSession.objects.filter(photographer=studio)),
        has_photo=Exists(GalleryPhoto.objects.filter(gallery__photographer=studio,
            status=GalleryPhoto.Status.COMPLETED)),
        has_shared=Exists(GalleryActivity.objects.filter(photographer=studio,
            event_type__in=[GalleryActivity.EventType.GALLERY_SHARED,
                            GalleryActivity.EventType.CLIENT_INVITED])),
    ).values("has_client", "has_booking", "has_photo", "has_shared").get()
    definitions = [
        ("Add a client", "Keep their details in one place.", "bi-person-plus",
         "add_client", flags["has_client"]),
        ("Create a booking", "Plan your first session.", "bi-calendar-plus",
         "bookings", flags["has_booking"]),
        ("Upload photos", "Build your first gallery.", "bi-cloud-arrow-up",
         "gallery_upload_queue", flags["has_photo"]),
        ("Share a gallery", "Deliver photos to your client.", "bi-share",
         "galleries", flags["has_shared"]),
    ]
    steps = [
        {"title": title, "description": description, "icon": icon,
         "url": reverse(f"photographer_workspace:{route}"), "complete": complete}
        for title, description, icon, route, complete in definitions
    ]
    next_step = next((step for step in steps if not step["complete"]), None)
    if next_step:
        next_step["current"] = True
    return {"steps": steps, "completed": sum(step["complete"] for step in steps),
            "next_step": next_step, "complete": next_step is None,
            "storage_key": f"lp-onboarding-dismissed:{studio.pk}"}
