from uuid import UUID

from django.conf import settings
from django.db.models import F, Subquery
from django.views.decorators.cache import never_cache
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q, Exists, OuterRef
from django.core.paginator import Paginator
from django.http import Http404
from django.contrib import messages
from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.models import ClientProfile
from apps.accounts.onboarding import get_client_onboarding_resume_url
from apps.galleries.account_views import available_invitations_for_user
from apps.notifications.models import Notification

from .forms import ClientOnboardingProfileForm
from .models import ClientGalleryArchive
from apps.galleries.models import GalleryClientOwner, GalleryDeletionRequest, GalleryPermission
from apps.galleries.deletion_ui import deletion_review_enabled
from apps.galleries.ownership_flags import management_enabled

CLIENT_DESTINATION_ROUTE = "clients:dashboard"
CLIENT_TOTAL_STEPS = 3

def _client_profile(user):
    profile, _ = ClientProfile.objects.get_or_create(user=user)
    return profile

def _completed_client_destination(profile):
    if profile.onboarding_completed:
        return redirect(CLIENT_DESTINATION_ROUTE)
    return None

def _client_onboarding_profile_or_response(request):
    if not request.user.has_client_profile:
        raise PermissionDenied("A client profile is required to complete client onboarding.")
    profile = _client_profile(request.user)
    completed_response = _completed_client_destination(profile)
    if completed_response:
        return None, completed_response
    return profile, None

def _set_client_step(profile, step):
    if profile.onboarding_step != step:
        profile.onboarding_step = step
        profile.save(update_fields=["onboarding_step", "updated_at"])

@login_required
@require_GET
def setup_dashboard(request):
    if not request.user.has_client_profile:
        return redirect("photographers:setup-dashboard" if request.user.has_photographer_profile else "accounts:post-login-redirect")
    profile = _client_profile(request.user)
    if profile.onboarding_completed:
        return redirect(CLIENT_DESTINATION_ROUTE)
    step = profile.onboarding_step if profile.onboarding_step in range(1, CLIENT_TOTAL_STEPS + 1) else 1
    context = {"setup_role":"client","profile":profile,"current_step":step,"total_steps":CLIENT_TOTAL_STEPS,"progress_percent":round((step-1)/CLIENT_TOTAL_STEPS*100),"continue_url":get_client_onboarding_resume_url(profile),"review_url":reverse("clients:onboarding-welcome"),"feature_cards":["Find My Photos","Upload Selfie","Enter Event Code","Saved Photos","Purchases"]}
    return render(request,"clients/client_setup_dashboard.html",context)

@login_required
@require_GET
def onboarding_welcome(request):
    profile,response=_client_onboarding_profile_or_response(request)
    if response:return response
    return render(request,"clients/onboarding_welcome.html",{"current_step":1,"title_id":"client-onboarding-welcome-title"})

@login_required
@require_http_methods(["GET","POST"])
def onboarding_profile(request):
    profile,response=_client_onboarding_profile_or_response(request)
    if response:return response
    form=ClientOnboardingProfileForm(request.POST or None,request.FILES or None,instance=profile,user=request.user)
    if request.method=="POST" and form.is_valid():
        profile=form.save();_set_client_step(profile,3);return redirect("clients:onboarding-how-it-works")
    return render(request,"clients/onboarding_profile.html",{"form":form,"profile":profile,"current_step":2,"title_id":"client-onboarding-profile-title"})

@login_required
@require_http_methods(["GET","POST"])
def onboarding_how_it_works(request):
    profile,response=_client_onboarding_profile_or_response(request)
    if response:return response
    if request.method=="POST":
        profile.onboarding_completed=True;profile.onboarding_step=CLIENT_TOTAL_STEPS;profile.save(update_fields=["onboarding_completed","onboarding_step","updated_at"]);return redirect(CLIENT_DESTINATION_ROUTE)
    return render(request,"clients/onboarding_how_it_works.html",{"current_step":3,"title_id":"client-onboarding-how-title"})

@login_required
@require_GET
def skip_onboarding(request):
    if not request.user.has_client_profile:return redirect("accounts:post-login-redirect")
    _client_profile(request.user);return redirect("clients:setup-dashboard")

@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def dashboard(request):
    user=request.user
    if not user.has_client_profile:return redirect("accounts:post-login-redirect")
    # has_client_profile already resolved and cached the reverse one-to-one.
    profile=user.client_profile
    if not profile.onboarding_completed:return redirect("clients:setup-dashboard")
    display_name=profile.display_name or user.first_name or user.display_name
    notifications=Notification.objects.filter(recipient=user)
    available = _client_gallery_queryset(user)
    code_error = False
    if request.method == "POST":
        # An identifier locates an existing invitation. It never grants access.
        code = request.POST.get("event_code", "").strip()
        if 0 < len(code) <= 220 and "\x00" not in code:
            lookup = Q(gallery__slug__iexact=code)
            try:
                lookup |= Q(gallery__public_id=UUID(code))
            except ValueError:
                pass
            matches = list(available.filter(lookup).values_list("pk", flat=True)[:2])
            if len(matches) == 1:
                return redirect("galleries:client_account_gallery_access", invitation_id=matches[0])
        code_error = True

    from apps.dashboard.tenant_integrity import consistent
    from apps.galleries.models import GalleryAnalyticsEvent, GalleryPhoto
    kinds = GalleryAnalyticsEvent.EventType
    events = consistent(GalleryAnalyticsEvent.objects.filter(
        authenticated_user=user, gallery_id__in=available.order_by().values("gallery_id"),
        photographer_id=F("gallery__photographer_id"),
    ))
    saved = Q(event_type=kinds.FAVORITE, related_photo__is_visible=True,
              related_photo__status=GalleryPhoto.Status.COMPLETED,
              related_photo__gallery_id=F("gallery_id"),
              related_photo__photographer_id=F("photographer_id")) & ~Q(gallery__permissions__favorite_photos=False)
    downloads = Q(event_type__in=[kinds.DOWNLOAD, kinds.GALLERY_DOWNLOAD])
    activity_counts = events.filter(saved | downloads).aggregate(
        saved=Count("related_photo_id", distinct=True, filter=saved),
        downloads=Count("pk", filter=downloads))
    activity = request.GET.get("activity") if request.method == "GET" else None
    activity_page = None
    if activity in ("saved", "downloads"):
        selected = events.filter(saved if activity == "saved" else downloads)
        if activity == "saved":
            rows = consistent(GalleryPhoto.objects.filter(pk__in=selected.order_by().values("related_photo_id"))
                              ).select_related("gallery").order_by("-pk")
        else:
            rows = selected.select_related("gallery").order_by("-occurred_at", "-pk")
        rows = rows.annotate(invitation_pk=Subquery(
            available.filter(gallery_id=OuterRef("gallery_id")).values("pk")[:1]))
        activity_page = Paginator(rows, 12).get_page(request.GET.get("page"))

    selfie_enabled = all(getattr(settings, key, False) for key in (
        "VISUAL_SEARCH_FACE_INDEXING_ENABLED", "VISUAL_SEARCH_SELFIE_API_ENABLED",
        "VISUAL_SEARCH_SELFIE_RATE_LIMIT_SHARED_CACHE"))
    selfie_permitted = False
    if selfie_enabled:
        from apps.visual_search.client_permissions import active_client_permission
        selfie_permitted = active_client_permission(user)
    invited_galleries = _prepare_gallery_cards(available.filter(is_archived=False)[:6])
    counts = notifications.aggregate(total=Count("pk"), unread=Count("pk", filter=Q(is_read=False)))
    request._notification_unread = (user.pk, counts["unread"])
    return render(request,"clients/dashboard.html",{
        "client_dashboard_shell":True,
        "client_profile":profile,
        "display_name":display_name,
        "find_photos_url":reverse("accounts:find-photos-placeholder"),
        "saved_photos_url":"?activity=saved#activity",
        "activity_counts":activity_counts, "activity":activity, "activity_page":activity_page,
        "code_error":code_error, "selfie_enabled":selfie_enabled, "selfie_permitted":selfie_permitted,
        "notification_count":counts["total"],
        "unread_notification_count":counts["unread"],
        "ownership_enabled": management_enabled(), "deletion_enabled": deletion_review_enabled(user),
        "invited_galleries":invited_galleries,
        "invited_gallery_count":available.count(),
    })

@login_required
@require_GET
def account_settings(request):
    """Backward-compatible client URL; personal settings now live at account level."""
    return redirect("accounts:account-settings")


def _client_gallery_queryset(user):
    denied = GalleryPermission.objects.filter(gallery_id=OuterRef("gallery_id"), view_gallery=False)
    archived = ClientGalleryArchive.objects.filter(user=user, gallery_id=OuterRef("gallery_id"))
    owners = GalleryClientOwner.objects.filter(user=user, gallery_id=OuterRef("gallery_id"))
    invitations = available_invitations_for_user(user)
    if deletion_review_enabled(user):
        pending = GalleryDeletionRequest.objects.filter(
            gallery_id=OuterRef("gallery_id"), status__in=GalleryDeletionRequest.OPEN_STATES)
        invitations = invitations.annotate(has_open_removal=Exists(pending))
    return invitations.annotate(
        is_gallery_owner=Exists(owners), is_archived=Exists(archived), view_denied=Exists(denied)
    ).filter(view_denied=False).order_by("-invited_at", "-pk")


def _prepare_gallery_cards(queryset):
    from django.db.models import F
    from apps.photographers.publishing import THEME_DEFINITIONS, publication_account_allowed

    invitations = list(queryset.annotate(
        published_theme=F("gallery__photographer__website_profile__theme_content___published_website__theme"),
        published_portrait=F("gallery__photographer__website_profile__theme_content___published_website__portrait"),
    ))
    for invitation in invitations:
        invitation.account_access_url = reverse("galleries:client_account_gallery_access", args=[invitation.pk])
        photographer = invitation.gallery.photographer
        invitation.studio_url = ""
        if (isinstance(invitation.published_theme, str) and invitation.published_theme in THEME_DEFINITIONS
                and publication_account_allowed(photographer.user)):
            invitation.studio_url = reverse("public-photographer-website", kwargs={"slug": photographer.slug})
        invitation.studio_name = photographer.business_name or photographer.display_name or photographer.user.display_name or "Photographer"
        invitation.studio_initials = "".join(part[0] for part in invitation.studio_name.split()[:2]).upper()
        invitation.studio_portrait_url = ""
        # Never display a newer draft portrait on a client card.
        if (invitation.studio_url and photographer.profile_photo
                and photographer.profile_photo.name == invitation.published_portrait):
            invitation.studio_portrait_url = photographer.profile_photo.url
    return invitations


@login_required
@require_GET
def gallery_library(request):
    user = request.user
    if not user.has_client_profile:
        return redirect("accounts:post-login-redirect")
    if not user.client_profile.onboarding_completed:
        return redirect("clients:setup-dashboard")
    galleries = _client_gallery_queryset(user)
    scope = request.GET.get("scope", "all")
    if scope not in ("all", "active", "archived"):
        scope = "all"
    query = request.GET.get("q", "").strip()[:200]
    sort = request.GET.get("sort", "recent")
    ordering = {"recent": ("-invited_at", "-pk"), "oldest": ("invited_at", "pk"), "name": ("gallery__name", "pk")}
    if sort not in ordering:
        sort = "recent"
    counts = galleries.aggregate(total=Count("pk"), archived=Count("pk", filter=Q(is_archived=True)))
    if scope != "all":
        galleries = galleries.filter(is_archived=scope == "archived")
    if query:
        galleries = galleries.filter(Q(gallery__name__icontains=query) |
            Q(gallery__photographer__display_name__icontains=query) |
            Q(gallery__photographer__business_name__icontains=query))
    page = Paginator(galleries.order_by(*ordering[sort]), 12).get_page(request.GET.get("page"))
    return render(request, "clients/gallery_library.html", {
        "client_dashboard_shell": True, "ownership_enabled": management_enabled(), "deletion_enabled": deletion_review_enabled(user),
        "invited_galleries": _prepare_gallery_cards(page.object_list),
        "page_obj": page, "scope": scope, "query": query, "sort": sort,
        "total_count": counts["total"], "archived_count": counts["archived"],
        "active_count": counts["total"] - counts["archived"], "library": True,
    })


@login_required
@require_POST
def gallery_archive(request, invitation_id):
    user = request.user
    if not user.has_client_profile or not user.client_profile.onboarding_completed:
        raise Http404
    invitation = get_object_or_404(_client_gallery_queryset(user), pk=invitation_id)
    action = request.POST.get("action")
    if action == "archive":
        ClientGalleryArchive.objects.get_or_create(user=user, gallery_id=invitation.gallery_id)
        messages.success(request, "Gallery archived. You can restore it from All galleries.")
    elif action == "restore":
        ClientGalleryArchive.objects.filter(user=user, gallery_id=invitation.gallery_id).delete()
        messages.success(request, "Gallery restored to your active collection.")
    else:
        raise Http404
    return redirect("clients:gallery-library" if request.POST.get("source") == "library" else "clients:dashboard")
