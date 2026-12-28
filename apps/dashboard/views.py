from decimal import Decimal
from calendar import Calendar
from datetime import date, datetime, timedelta
import csv
import io
import os
import mimetypes
import zipfile
import secrets
import json
from urllib.parse import urlencode

from django.apps import apps
from apps.dashboard.workspace_links import reverse, redirect
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.db import DatabaseError, transaction
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, OuterRef, Prefetch, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, Concat
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string

from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from PIL import Image, UnidentifiedImageError
from PIL.Image import DecompressionBombError

from apps.accounts.models import PhotographerProfile, User
from apps.dashboard.identity import personal_photo_url
from apps.clients.models import (Client, ClientActivity, ClientInvoice, ClientNote, ClientSession, ClientTask,
                                Contract, ContractEvent, ContractTemplate, SignedContractDocument,
                                InvoiceActivity, InvoiceCredit, InvoiceLineItem, InvoicePayment, Lead,
                                MiniSession, MiniSessionSlot, MiniSessionSlotBooking, PaymentRefund)
from apps.clients.forms import ClientTaskForm, CrmClientForm, LeadForm
from apps.clients.services import DuplicateClientError, convert_lead_to_client, create_client_note
from apps.galleries.card_derivatives import card_photo_candidates, queue_card_refresh
from apps.galleries.storage_quota import storage_limit as _storage_limit_bytes, storage_quota
from apps.clients.contracts import (DEFAULT_SIGNATURE_CONSENT, ContractDeliveryError, PhotographerSignatureForm,
                                   contract_preview_content, create_contract_from_template,
                                   send_contract_for_review, sign_contract_as_photographer,
                                   validate_contract_for_email)
from apps.galleries.forms import AlbumForm, DiscountCodeForm, GalleryForm, GallerySettingsForm, StoreProductForm, StoreSettingsForm
from apps.galleries.activity import log_gallery_activity
from apps.galleries.deletion_guard import delete_studio_photos, require_legacy_selection
from apps.galleries.storage_cleanup import require_pending_cleanup, dispatch_storage_cleanup_after_commit, enqueue_gallery_storage_cleanup, enqueue_storage_deletions
from apps.galleries.analytics import gallery_analytics_report, gallery_metrics
from apps.galleries.models import AccessToken, Album, AlbumPhoto, DiscountCode, Gallery, GalleryActivity, GalleryAnalyticsEvent, GalleryArchivePolicy, GalleryInvitation, GalleryMultipartUpload, GalleryOrder, GalleryPermission, GalleryPhoto, GalleryPhotoComment, GalleryPhotoCommentReaction, GalleryStorageDeletion, GallerySettings, GalleryStore, ProductVariant, StoreProduct
from apps.galleries.multipart_uploads import (ALLOWED_CONTENT_TYPES, abort as abort_multipart,
    complete as complete_multipart, delete_object as delete_multipart_object,
    get_object_stream as get_multipart_object_stream, initiate as initiate_multipart,
    multipart_object_key, sign_part, list_parts as list_multipart_parts)
from apps.visual_search.services import schedule_face_indexing
from apps.ai_engine.models import AIJob, AIProcessingStatus
from apps.dashboard.financial import financial_summary, format_currency
from apps.dashboard.financial_analytics import financial_analytics
from apps.dashboard.financial_operations import financial_operations
from apps.dashboard.financial_activity import TYPE_MAP, financial_activity
from apps.dashboard.financial_transactions import transaction_records
from apps.dashboard.financial_bulk import (EXPORT_COLUMNS, available_actions, csv_bytes, invoice_zip,
                                           run_bulk_action, selected_objects)
from apps.dashboard.financial_record_detail import financial_record_detail
from apps.dashboard.growth_analytics import (booking_value_by_source, growth_summary, lead_funnel,
                                             growth_opportunities, lead_source_performance, recent_growth_activity,
                                             referral_summary, reputation_summary, retention_summary, service_performance)
from apps.dashboard.financial_actions import add_credit, issue_refund, record_payment
from apps.dashboard.invoices import next_invoice_number, save_invoice
from apps.dashboard.contracts import ContractCreateForm, ContractCustomizeForm, ContractTemplateForm
from apps.dashboard.contract_starters import serialized_contract_starters
from apps.clients.contracts import MERGE_FIELDS
from apps.clients.payment_terms import parse_payment_terms, payment_clause, payment_snapshot, validate_saved_payment_terms
from apps.clients.contracts import _content_hash
from apps.clients.contract_pdfs import generate_signed_contract_pdf
from apps.dashboard.analytics_overview import analytics_overview as build_analytics_overview
from apps.dashboard.scheduling import availability_for, parse_local_datetime, studio_timezone
from apps.dashboard.dashboard_data import build_dashboard
from apps.dashboard.onboarding import build_onboarding
from apps.dashboard.storage_summary import build_storage_summary
from apps.dashboard.crm_overview import build_crm_overview
from apps.dashboard.models import (GrowthCampaign, ReferralLink, ReviewRequest, StudioInvitationEvent,
                                   ScheduleConstraint, StudioMembership, StudioMembershipEvent)
from apps.dashboard.access import StudioAccess, ROLE_PERMISSIONS, ROLE_SUMMARIES as ACCESS_SUMMARIES, access_for, scope_assigned, scope_leads, scope_client_tasks
from apps.dashboard.team_invitations import (INVITATION_RESEND_COOLDOWN, InvitationForm,
                                             ROLE_SUMMARIES, find_valid_invitation,
                                             issue_token, record, send_invitation)
from apps.dashboard.team_summary import authorized_studio, parse_team_filters, sessions_overlap, studio_sessions
from apps.dashboard.team_performance import (INSIGHT_RULES, _comparison_dates, build_member_insights,
                                             calculate_period_metrics, team_performance_report)

WORKSPACE_MODULES = [
    {"key": "dashboard", "url_name": "dashboard", "icon": "bi-grid-1x2", "title": "Dashboard", "description": "Your business command center.", "coming_soon": False},
    {"key": "galleries", "url_name": "galleries", "icon": "bi-grid", "title": "Galleries", "description": "Organize, publish, and deliver photography collections.", "coming_soon": False},
    {"key": "all_galleries", "url_name": "all_galleries", "icon": "bi-images", "title": "All Galleries", "description": "Browse every photography collection.", "coming_soon": False},
    {"key": "gallery_archive", "url_name": "gallery_archive", "icon": "bi-archive", "title": "Gallery Archive", "description": "Recover inactive galleries and manage retention.", "coming_soon": False},
    {"key": "gallery_upload_queue", "url_name": "gallery_upload_queue", "icon": "bi-cloud-arrow-up", "title": "Upload Queue", "description": "Review gallery uploads and processing.", "coming_soon": False},
    {"key": "ai_processing", "url_name": "ai_processing", "icon": "bi-cpu", "title": "AI Processing", "description": "Monitor and manage gallery AI tasks.", "coming_soon": False},
    {"key": "clients", "url_name": "clients", "icon": "bi-people", "title": "Clients", "description": "Manage client relationships, invitations, and gallery access.", "coming_soon": True, "planned": ["Client records", "Invitations", "Gallery access"]},
    {"key": "events", "url_name": "events", "icon": "bi-calendar-event", "title": "Events", "description": "Manage photography events and event-code photo discovery.", "coming_soon": True, "planned": ["Event setup", "Event codes", "Photo discovery"]},
    {"key": "ai", "url_name": "ai", "icon": "bi-stars", "title": "AI Workspace", "description": "Future home for culling, editing assistance, search, tagging, and face recognition.", "coming_soon": True, "planned": ["Face recognition", "Image quality scoring", "Duplicate detection", "Blur detection", "Semantic search", "Auto-tagging", "AI editing assistance", "Watermark generation"]},
    {"key": "website", "url_name": "website", "icon": "bi-window", "title": "Client Website", "description": "Manage the photographer’s customer-facing homepage and branding.", "coming_soon": True, "planned": ["Brand preview", "Homepage sections", "Theme settings"]},
    {"key": "marketplace", "url_name": "marketplace", "icon": "bi-shop", "title": "Marketplace", "description": "Discover and sell products, services, or photography-related offerings.", "coming_soon": True, "planned": ["Offer listings", "Product discovery", "Sales channels"]},
    {"key": "orders", "url_name": "orders", "icon": "bi-bag-check", "title": "Orders", "description": "Track downloads, print purchases, and customer orders.", "coming_soon": True, "planned": ["Order history", "Print purchases", "Download tracking"]},
    {"key": "billing", "url_name": "billing", "icon": "bi-credit-card", "title": "Billing", "description": "Manage LumisPixel subscription and payment configuration.", "coming_soon": True, "planned": ["Subscription settings", "Payment configuration", "Invoices"]},
    {"key": "analytics", "url_name": "analytics", "icon": "bi-graph-up-arrow", "title": "Analytics", "description": "Review gallery activity, client engagement, sales, and business performance.", "coming_soon": False},
    {"key": "marketing", "url_name": "marketing", "icon": "bi-megaphone", "title": "Marketing", "description": "Manage promotions, outreach, and future campaign tools.", "coming_soon": True, "planned": ["Promotions", "Outreach", "Campaign tools"]},
    {"key": "profile", "url_name": "profile", "icon": "bi-person-badge", "title": "Profile", "description": "Review photographer and business information.", "coming_soon": False, "planned": ["Business details", "Contact information", "Specialties"]},
    {"key": "settings", "url_name": "settings", "icon": "bi-sliders", "title": "Settings", "description": "Manage workspace preferences, branding, notifications, and future theme switching.", "coming_soon": True, "planned": ["Workspace preferences", "Branding", "Notifications", "Future theme switching"]},
]
WORKSPACE_MODULES += [
    {"key": key, "url_name": key, "icon": "", "title": title, "description": f"{title} tools for your photography business are being prepared.", "coming_soon": True}
    for key, title in [
        ("crm", "CRM"), ("leads", "Leads"), ("ai_search", "AI Search"), ("albums", "Albums"),
        ("calendar", "Schedule"), ("bookings", "Bookings"), ("contracts", "Contracts"),
        ("financial_overview", "Financial Overview"), ("transactions", "Transactions"), ("growth", "Growth Overview"),
        ("invoices", "Invoices"), ("payments", "Payments"), ("revenue", "Revenue"),
        ("reviews", "Reviews"), ("referrals", "Referrals"), ("workflows", "Workflows"),
        ("ai_assistant", "AI Assistant"), ("team_overview", "Team Overview"),
        ("team_members", "Team Members"), ("team_performance", "Team Performance"), ("equipment", "Equipment"),
        ("tasks", "Tasks"), ("notifications", "Notifications"), ("help", "Help"),
    ]
]
next(module for module in WORKSPACE_MODULES if module["key"] == "calendar")["url_name"] = "schedule"
next(module for module in WORKSPACE_MODULES if module["key"] == "growth")["coming_soon"] = False
MODULE_BY_KEY = {m["key"]: m for m in WORKSPACE_MODULES}

NAVIGATION = [
    {"title": "", "icon": "bi-speedometer2", "items": [("dashboard", "Dashboard", "bi-grid-1x2")]},
    {"title": "Clients", "icon": "bi-people", "items": [("crm", "CRM", "bi-person-lines-fill"), ("leads", "Leads", "bi-funnel"), ("clients", "Clients", "bi-people-fill")]},
    {"title": "Bookings", "icon": "bi-calendar-check", "items": [("bookings", "Overview", "bi-grid-1x2"), ("calendar", "Schedule", "bi-calendar3")]},
    {"title": "Galleries", "icon": "bi-images", "items": [("galleries", "Dashboard", "bi-grid"), ("all_galleries", "Galleries", "bi-images")]},
    {"title": "Financial", "icon": "bi-wallet2", "items": [("financial_overview", "Overview", "bi-pie-chart"), ("transactions", "Transactions", "bi-arrow-left-right")]},
    {"title": "Growth", "icon": "bi-rocket-takeoff", "items": [("growth", "Overview", "bi-graph-up-arrow")]},
    {"title": "", "icon": "bi-bar-chart", "items": [("analytics", "Analytics", "bi-bar-chart-line")]},
    {"title": "Team", "icon": "bi-people", "items": [
        ("team_overview", "Overview", "bi-grid-1x2"),
        ("team_members", "Members", "bi-person-badge"),
        ("team_performance", "Performance", "bi-graph-up-arrow"),
    ]},
    {"title": "", "icon": "bi-gear", "items": [("settings", "Settings", "bi-gear")]},
]

# Legacy pages remain directly addressable, but highlight their consolidated workspace.
NAV_ACTIVE_ALIASES = {
    "invoices": "financial_overview", "revenue": "financial_overview",
    "payments": "transactions", "marketing": "growth", "reviews": "growth", "referrals": "growth",
    "schedule": "calendar",
    "gallery_archive": "all_galleries", "gallery_upload_queue": "all_galleries",
    "ai_processing": "all_galleries", "ai_search": "all_galleries", "albums": "all_galleries",
}
THEMES = {
    PhotographerProfile.WebsiteTheme.ELEGANT: ("Elegant", "A refined visual direction for weddings, portraits, family, and fine-art work.", "elegant"),
    PhotographerProfile.WebsiteTheme.MODERN_STUDIO: ("Modern Studio", "A clean studio presentation for commercial, branding, product, and headshot work.", "modern"),
    PhotographerProfile.WebsiteTheme.SPORTS_EVENTS: ("Sports & Events", "A high-energy direction for sports, schools, events, and high-volume photography.", "sports"),
}


def _reverse_module(module):
    return reverse(f"photographer_workspace:{module['url_name']}")


NAV_PERMISSIONS = {"crm": "clients", "leads": "clients", "clients": "clients",
    "bookings": "bookings", "calendar": "schedule", "galleries": "galleries",
    "all_galleries": "galleries", "financial_overview": "financials", "transactions": "financials",
    "growth": "growth", "analytics": "analytics", "team_overview": "team",
    "team_members": "manage_members", "team_performance": "team", "settings": "settings"}


def _workspace_nav(active_key, access=None):
    active_key = NAV_ACTIVE_ALIASES.get(active_key, active_key)
    groups = []
    for index, group in enumerate(NAVIGATION):
        items = []
        for key, title, icon in group["items"]:
            if access and key == "leads" and access.scope("clients") != "all":
                continue
            if access and key == "analytics" and not access.allows_view("financials"):
                continue
            if access and key == "team_members" and not access.allows_view("team"):
                continue
            if access and key in NAV_PERMISSIONS and not access.allows(NAV_PERMISSIONS[key]):
                continue
            if access and key in NAV_PERMISSIONS:
                permission = NAV_PERMISSIONS[key] + ".view"
                from .permission_catalog import ACTIONS
                if permission in ACTIONS and not access.allows_action(permission):
                    continue
            module = MODULE_BY_KEY[key]
            items.append({"key": key, "title": title, "icon": icon, "url": _reverse_module(module), "active": key == active_key})
        if group["title"] == "Galleries" and (access is None or access.membership is None) and getattr(settings, "VISUAL_SEARCH_PRIVATE_ACCESS_REQUESTS_ENABLED", False):
            items.append({"key": "private_gallery_requests", "title": "Access requests", "icon": "bi-person-check", "url": reverse("photographer_workspace:private_gallery_requests"), "active": active_key == "private_gallery_requests"})
        if not items:
            continue
        groups.append({"title": group["title"], "icon": group["icon"], "id": f"nav-group-{index}", "items": items, "expanded": not group["title"] or any(item["active"] for item in items), "active": any(item["active"] for item in items)})
    return groups


def _photographer_workspace_response(request):
    user = request.user
    if not user.is_authenticated:
        return redirect(f"{reverse('accounts:login')}?next={request.path}")
    from apps.dashboard.access import studio_account_eligible
    if not studio_account_eligible(user):
        raise PermissionDenied
    try:
        from apps.dashboard.access import request_studio_access
        access = request_studio_access(request)
    except PermissionDenied:
        if user.primary_role == User.PrimaryRole.CLIENT:
            return redirect("clients:dashboard")
        return redirect("accounts:post-login-redirect")
    request.studio_access = access
    request.studio = access.studio
    # Booking wall times are entered and displayed in the studio's configured
    # zone while Django continues to persist aware datetimes in UTC.
    timezone.activate(studio_timezone(access.studio))
    if access.membership is None and not access.studio.onboarding_completed:
        return redirect("photographers:setup-dashboard")
    return None


def photographer_workspace_required(view_func):
    @login_required
    def wrapped(request, *args, **kwargs):
        response = _photographer_workspace_response(request)
        if response:
            return response
        name = request.resolver_match.url_name if request.resolver_match else ""
        from apps.dashboard.route_permissions import require_route
        require_route(request.studio_access, name, request.method)
        return view_func(request, *args, **kwargs)
    return wrapped


def _identity(profile, user):
    name = user.full_name or profile.display_name or user.email
    initials = "".join(part[:1] for part in name.split()[:2]).upper() or "LP"
    photo = personal_photo_url(user)
    return {"name": name, "initials": initials, "image_url": photo, "image_alt": f"{name} profile photo" if photo else ""}


def _theme(profile):
    name, description, preview = THEMES.get(profile.website_theme, THEMES[PhotographerProfile.WebsiteTheme.ELEGANT])
    return {"name": name, "description": description, "preview_class": preview}


def _count_model(app_label, model_name, filters=None):
    try:
        model = apps.get_model(app_label, model_name)
    except LookupError:
        return 0, False
    if not model:
        return 0, False
    try:
        return model.objects.filter(**(filters or {})).count(), True
    except Exception:
        return 0, False


def _business_overview(profile):
    galleries, galleries_real = _count_model("galleries", "Gallery", {"photographer": profile})
    photos, photos_real = _count_model("galleries", "Photo", {"gallery__photographer": profile})
    orders, orders_real = _count_model("marketplace", "Order", {"photographer": profile})
    return [
        {"icon": "bi-images", "metric": galleries, "label": "Total Galleries", "note": "No gallery model data yet." if not galleries_real else "From gallery records.", "url": reverse("photographer_workspace:galleries")},
        {"icon": "bi-camera", "metric": photos, "label": "Total Photos", "note": "No photo model data yet." if not photos_real else "From photo records.", "url": reverse("photographer_workspace:galleries")},
        {"icon": "bi-people", "metric": 0, "label": "Clients", "note": "No photographer-client relationship model yet.", "url": reverse("photographer_workspace:clients")},
        {"icon": "bi-bag-check", "metric": orders, "label": "Orders", "note": "No order model data yet." if not orders_real else "From order records.", "url": reverse("photographer_workspace:orders")},
        {"icon": "bi-currency-dollar", "metric": f"{profile.default_currency} {Decimal('0.00')}", "label": "Revenue", "note": "Revenue tracking is not connected yet.", "url": reverse("photographer_workspace:billing")},
    ]


def _dashboard_summary(profile):
    return [
        {"icon": "bi-graph-up-arrow", "metric": f"{profile.default_currency} {Decimal('0.00')}", "label": "Revenue This Month", "note": "No revenue recorded", "url": reverse("photographer_workspace:revenue")},
        {"icon": "bi-calendar-check", "metric": 0, "label": "Upcoming Bookings", "note": "No bookings scheduled", "url": reverse("photographer_workspace:bookings")},
        {"icon": "bi-people", "metric": 0, "label": "Active Clients", "note": "No active clients", "url": reverse("photographer_workspace:clients")},
        {"icon": "bi-hourglass-split", "metric": f"{profile.default_currency} {Decimal('0.00')}", "label": "Pending Payments", "note": "Nothing outstanding", "url": reverse("photographer_workspace:payments")},
    ]


def _dashboard_tools():
    groups = []
    for group in NAVIGATION[1:]:
        groups.append({
            "title": group["title"],
            "icon": group["icon"],
            "items": [
                {"title": title, "icon": icon, "url": _reverse_module(MODULE_BY_KEY[key])}
                for key, title, icon in group["items"]
            ],
        })
    return groups


def _dashboard_context(request, active_key="dashboard", title="Dashboard"):
    profile = request.studio
    access = request.studio_access
    # These legacy cards are not rendered by the audited modern shells.
    # For other owner pages keep the existing context contract; members
    # never need to calculate studio-wide data that is discarded below.
    route = getattr(getattr(request, "resolver_match", None), "view_name", "")
    legacy_cards = access.membership is None and route not in {
        "photographer_workspace:dashboard", "photographer_workspace:galleries",
        "photographer_workspace:all_galleries", "photographer_workspace:gallery_workspace",
        "photographer_workspace:clients", "photographer_workspace:schedule",
    }
    contract_workspace_url = ""
    if legacy_cards:
        contract_booking = scope_assigned(ClientSession.objects.all(), access).order_by("-starts_at").first()
        contract_workspace_url = (
            f'{reverse("photographer_workspace:booking_detail", args=[contract_booking.pk])}?tab=contract#contract'
            if contract_booking else reverse("photographer_workspace:bookings")
        )
    hour = timezone.localtime().hour
    greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    modules = [m | {"url": _reverse_module(m)} for m in WORKSPACE_MODULES if m["key"] != "dashboard"]
    context = {
        "active_key": active_key, "page_title": title, "workspace_nav": _workspace_nav(active_key, request.studio_access),
        "can_view_financials": access.allows_view("financials"),
        "photographer_profile": profile, "identity": _identity(profile, request.user), "greeting": greeting,
        "welcome_name": request.user.first_name or (request.user.full_name.split()[0] if request.user.full_name else "Photographer"),
        "summary_cards": _dashboard_summary(profile),
        "schedule_items": [], "activity_items": [],
        "quick_actions": [
            {"label": "Upload Photos", "icon": "bi-cloud-arrow-up", "url": reverse("photographer_workspace:galleries")},
            {"label": "Create Gallery", "icon": "bi-images", "url": reverse("photographer_workspace:galleries")},
            {"label": "Add Client", "icon": "bi-person-plus", "url": reverse("photographer_workspace:clients")},
            {"label": "Create Booking", "icon": "bi-calendar-plus", "url": reverse("photographer_workspace:bookings")},
            {"label": "Send Invoice", "icon": "bi-send", "url": reverse("photographer_workspace:invoices")},
        ],
        "business_snapshot": [
            {"label": "New Leads", "count": 0, "icon": "bi-person-plus", "summary": "No new inquiries to review.", "action": "View leads", "url": reverse("photographer_workspace:leads")},
            {"label": "Recent Galleries", "count": _count_model("galleries", "Gallery", {"photographer": profile})[0], "icon": "bi-images", "summary": "Your latest client galleries appear here.", "action": "View galleries", "url": reverse("photographer_workspace:galleries")},
            {"label": "Outstanding Invoices", "count": 0, "icon": "bi-receipt", "summary": "You’re all caught up.", "action": "View invoices", "url": reverse("photographer_workspace:invoices")},
            {"label": "Pending Contracts", "count": 0, "icon": "bi-file-earmark-check", "summary": "No contracts await signatures.", "action": "View booking contract", "url": contract_workspace_url},
        ] if legacy_cards else [],
        "tool_groups": _dashboard_tools(),
        "modules": modules, "theme_preview": _theme(profile), "overview_cards": _business_overview(profile) if legacy_cards else [],
        "getting_started": [
            {"label": "Business profile completed", "done": bool(profile.business_name or profile.display_name), "url": reverse("photographer_workspace:profile")},
            {"label": "Client website theme selected", "done": profile.website_theme in THEMES, "url": reverse("photographer_workspace:website")},
            {"label": "Upload first photos", "done": False, "url": reverse("photographer_workspace:galleries")},
            {"label": "Create first gallery", "done": False, "url": reverse("photographer_workspace:galleries")},
            {"label": "Invite first client", "done": False, "url": reverse("photographer_workspace:clients")},
            {"label": "Connect payments", "done": False, "url": reverse("photographer_workspace:billing")},
        ],
    }
    if access.membership is not None:
        # These legacy cards aggregate studio-wide data, not member-scoped
        # records. Do not expose them through shared page contexts.
        for key in ("summary_cards", "business_snapshot", "overview_cards",
                    "tool_groups", "getting_started", "quick_actions"):
            context[key] = []
        from .route_permissions import route_permission
        context["modules"] = [
            module for module in modules
            if (permission := route_permission(module["url_name"]))
            and (permission == "workspace" or access.allows_view(permission))
        ]

    return context


@photographer_workspace_required
@require_GET
def photographer_dashboard(request):
    context = _dashboard_context(request)
    try:
        from apps.billing.services import ensure_subscription
        from apps.core.public_performance import public_phase
        # Request-local display snapshot only; authoritative billing actions
        # continue to resolve their own subscription and allowance.
        with public_phase(request, "dashboard_subscription"):
            subscription = ensure_subscription(request.studio)
        with public_phase(request, "dashboard_data"):
            context.update(build_dashboard(request.studio_access, subscription=subscription))
        with public_phase(request, "dashboard_onboarding"):
            context["onboarding"] = build_onboarding(request.studio_access)
        with public_phase(request, "dashboard_storage"):
            context["hero_storage"] = build_storage_summary(request.studio_access, subscription=subscription)
    except DatabaseError:
        # Contain aggregation outages and never expose exception details or
        # synthetic business values in the response.
        context.update({
            "dashboard_error": True,
            "day_summary": "Your workspace summary is temporarily unavailable.",
            "today": timezone.localdate(),
            "attention_items": [], "kpis": [], "schedule_items": [],
            "gallery_queue": [], "activity_items": [], "performance_chart": [],
            "can_view_financials": request.studio_access.allows_view("financials"),
            "storage_bytes": 0, "insight": None, "has_business_data": False,
        })
    context["quick_actions"] = [
        {"permission": "galleries.update", "label": "Upload Photos", "icon": "bi-cloud-arrow-up", "url": reverse("photographer_workspace:galleries"), "emphasis": True},
        {"permission": "galleries.create", "label": "Create Gallery", "icon": "bi-images", "url": reverse("photographer_workspace:create_gallery"), "emphasis": True},
        {"permission": "clients.create", "label": "Add Client", "icon": "bi-person-plus", "url": reverse("photographer_workspace:add_client")},
        {"permission": "bookings.create", "label": "Create Booking", "icon": "bi-calendar-plus", "url": reverse("photographer_workspace:bookings")},
        *([{"permission": "financials.create", "label": "Send Invoice", "icon": "bi-send", "url": reverse("photographer_workspace:invoice_create")}]
          if request.studio_access.allows_view("financials") else []),
        {"permission": "schedule.create", "label": "Block Time", "icon": "bi-calendar-x", "url": reverse("photographer_workspace:schedule")},
    ]
    context["quick_actions"] = [item for item in context["quick_actions"]
        if item.get("permission") and request.studio_access.allows_action(item["permission"])]
    return render(request, "photographer_workspace/dashboard.html", context)


@photographer_workspace_required
@require_GET
def clients_crm(request):
    context = _dashboard_context(request, "crm", "Client CRM")
    context.update(build_crm_overview(request.studio_access))
    return render(request, "photographer_workspace/clients_crm.html", context)


def _crm_form_page(request, form_class, title, success_message, activity_type=None):
    profile = request.studio
    model = form_class._meta.model
    kwargs = {"instance": model(photographer=profile)}
    if form_class is ClientTaskForm:
        kwargs["photographer"] = profile
        kwargs["access"] = request.studio_access
    if form_class is LeadForm and request.studio_access.scope("clients") != "all":
        raise PermissionDenied
    if form_class is CrmClientForm:
        kwargs["photographer"] = profile
    form = form_class(request.POST or None, request.FILES or None, **kwargs)
    is_add_lead = form_class is LeadForm and title == "Add Lead"
    is_add_client = form_class is CrmClientForm and title == "Add Client"
    if is_add_lead:
        for field_name, label in {
            "event_type": "Event Type",
            "event_date": "Event Date",
            "lead_source": "Lead Source",
            "estimated_value": "Estimated Value",
            "next_follow_up": "Next Follow Up",
        }.items():
            form.fields[field_name].label = label
        form.fields["notes"].widget.attrs["placeholder"] = (
            "Preferences, budget, follow-up context, or other useful details…"
        )
    if request.method == "POST" and form.is_valid():
        # Persist the record and its existing CRM activity as one operation. The
        # studio always comes from the authenticated access context, never POST.
        with transaction.atomic():
            record = form.save(commit=False)
            record.photographer = profile
            record.full_clean()
            record.save()
            from apps.internal_ops.iw14_events import capture_creation
            if is_add_lead or is_add_client:
                capture_creation("crm.lead_created" if is_add_lead else "crm.client_created",
                                 source_id=record.pk, workspace_id=profile.pk)
            if isinstance(form, CrmClientForm) and form.cleaned_data.get("notes"):
                create_client_note(
                    client=record,
                    content=form.cleaned_data["notes"],
                    actor=request.user,
                )
            if activity_type:
                ClientActivity.objects.create(
                    photographer=profile,
                    actor=request.user,
                    lead=record,
                    event_type=activity_type,
                    description=f"Lead {record} was created.",
                )
        messages.success(request, success_message)
        if is_add_lead:
            return redirect(_lead_destination(request))
        return redirect("photographer_workspace:crm")
    if is_add_lead:
        for field_name, field in form.fields.items():
            described_by = []
            if field.help_text:
                described_by.append(f"id_{field_name}-help")
            if field_name in form.errors:
                field.widget.attrs["aria-invalid"] = "true"
                described_by.append(f"id_{field_name}-error")
            if described_by:
                field.widget.attrs["aria-describedby"] = " ".join(described_by)
    context = _dashboard_context(request, "crm", title)
    context.update({
        "form": form,
        "form_title": title,
        "is_client_form": form_class is CrmClientForm,
        "is_lead_form": form_class is LeadForm,
        "is_add_lead": is_add_lead,
        "is_add_client": is_add_client,
        "hide_topbar_heading": is_add_lead or is_add_client,
        "form_next": (
            reverse("photographer_workspace:leads")
            if is_add_lead and (request.POST.get("next") or request.GET.get("next")) == reverse("photographer_workspace:leads")
            else ""
        ),
    })
    return render(request, "photographer_workspace/crm_form.html", context)


def _lead_destination(request):
    """Only allow redirects back to known workspace pages."""
    return "photographer_workspace:leads" if request.POST.get("next") == reverse("photographer_workspace:leads") else "photographer_workspace:crm"


def _log_lead(profile, lead, event_type, description, metadata=None, client=None, actor=None):
    return ClientActivity.objects.create(
        photographer=profile, lead=lead, client=client, event_type=event_type,
        description=description, metadata=metadata or {}, actor=actor,
    )


def _record_stage_change(profile, lead, previous_status, *, actor, event_type=None, metadata=None, client=None):
    """Record one auditable event for an actual persisted stage transition."""
    if previous_status == lead.status:
        return None
    old_label = Lead.Status(previous_status).label
    new_label = lead.get_status_display()
    details = {"from": previous_status, "to": lead.status}
    details.update(metadata or {})
    return _log_lead(
        profile,
        lead,
        event_type or ClientActivity.EventType.STAGE_CHANGED,
        f"Lead stage changed from {old_label} to {new_label}.",
        details,
        client=client,
        actor=actor,
    )


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def add_lead(request):
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    return _crm_form_page(request, LeadForm, "Add Lead", "Lead created.", ClientActivity.EventType.LEAD_CREATED)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def edit_lead(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    lead = get_object_or_404(scope_leads(Lead.objects.all(), request.studio_access), pk=pk, archived_at__isnull=True)
    form = LeadForm(request.POST or None, instance=lead)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            # Re-read under a lock so a repeated/stale submission cannot produce
            # duplicate activity or overwrite a change committed just before it.
            current = get_object_or_404(
                scope_leads(Lead.objects.all(), request.studio_access).select_for_update(),
                pk=pk,
                archived_at__isnull=True,
            )
            original_values = {
                field: getattr(current, field) for field in LeadForm._meta.fields
            }
            locked_form = LeadForm(request.POST, instance=current)
            if not locked_form.is_valid():
                form = locked_form
            else:
                changed_fields = locked_form.changed_data
                changes = {
                    field: {
                        "old": str(original_values[field] or ""),
                        "new": str(locked_form.cleaned_data.get(field) or ""),
                    }
                    for field in changed_fields
                }
                updated = locked_form.save(commit=False)
                updated.photographer = profile
                updated.full_clean()
                if changes:
                    updated.save()
                    labels = [
                        locked_form.fields[field].label or field.replace("_", " ").title()
                        for field in changed_fields
                    ]
                    _log_lead(
                        profile,
                        updated,
                        ClientActivity.EventType.LEAD_UPDATED,
                        f"Lead {updated} was updated: {', '.join(labels)}.",
                        {"changes": changes},
                        actor=request.user,
                    )
                    if "status" in changed_fields:
                        if updated.status == Lead.Status.BOOKED:
                            convert_lead_to_client(lead=updated, actor=request.user)
                        else:
                            _record_stage_change(
                                profile, updated, original_values["status"], actor=request.user
                            )
                messages.success(request, "Lead updated successfully.")
                return redirect("photographer_workspace:leads")
    context = _dashboard_context(request, "leads", "Edit Lead")
    converted_client = Client.objects.for_photographer(profile).filter(converted_lead=lead).first()
    conversion_activity = ClientActivity.objects.for_photographer(profile).filter(
        lead=lead, event_type=ClientActivity.EventType.LEAD_CONVERTED
    ).select_related("actor").first()
    context.update({
        "form": form,
        "form_title": "Edit Lead",
        "is_lead_form": True,
        "editing_lead": lead,
        "converted_client": converted_client,
        "conversion_activity": conversion_activity,
    })
    return render(request, "photographer_workspace/crm_form.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def add_client(request):
    return _crm_form_page(request, CrmClientForm, "Add Client", "Client added successfully.")


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def create_task(request):
    return _crm_form_page(request, ClientTaskForm, "Create Task", "Task created successfully.")


@photographer_workspace_required
@require_POST
def complete_task(request, pk):
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    task = get_object_or_404(scope_client_tasks(ClientTask.objects.all(), request.studio_access), pk=pk)
    if task.client_id:
        get_object_or_404(
            scope_assigned(Client.objects.all(), request.studio_access), pk=task.client_id
        )
    task.status = ClientTask.Status.COMPLETED
    task.save(update_fields=["status", "updated_at"])
    messages.success(request, "Task marked complete.")
    return redirect("photographer_workspace:leads" if task.lead_id else "photographer_workspace:crm")


@photographer_workspace_required
@require_POST
def update_lead_status(request, pk):
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    lead = get_object_or_404(
        scope_leads(Lead.objects.all(), request.studio_access), pk=pk, archived_at__isnull=True
    )
    status = request.POST.get("status")
    if status not in Lead.Status.values:
        messages.error(request, "Select a valid lead status.")
    elif status == Lead.Status.LOST:
        messages.error(request, "Use Mark lost so a loss reason can be recorded.")
    elif status == lead.status:
        messages.info(request, "Lead is already in that stage.")
    elif Client.objects.filter(converted_lead=lead).exists():
        messages.error(request, "A converted lead must remain booked.")
    elif status == Lead.Status.BOOKED:
        try:
            convert_lead_to_client(lead=lead, actor=request.user)
        except DuplicateClientError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, "Lead booked and converted to a client.")
    else:
        previous_status = lead.status
        lead.status = status
        if status != Lead.Status.LOST:
            lead.lost_reason = ""
        lead.save(update_fields=["status", "lost_reason", "updated_at"])
        _record_stage_change(request.studio, lead, previous_status, actor=request.user)
        messages.success(request, "Lead status updated.")
    destination = "photographer_workspace:leads" if request.POST.get("next") == reverse("photographer_workspace:leads") else "photographer_workspace:crm"
    return redirect(destination)


@photographer_workspace_required
@require_GET
def leads_workspace(request):
    """Render the photographer-scoped lead pipeline in board or list form."""
    profile = request.studio
    base = scope_leads(Lead.objects.all(), request.studio_access).filter(archived_at__isnull=True)
    leads = base.select_related("converted_client").annotate(last_activity_at=Max("activities__occurred_at"))
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    source = request.GET.get("source", "").strip()
    event_type = request.GET.get("event_type", "").strip()
    follow_up = request.GET.get("follow_up", "").strip()
    created_from = request.GET.get("created_from", "").strip()
    created_to = request.GET.get("created_to", "").strip()
    terminal = request.GET.get("terminal", "recent").strip()
    today = timezone.localdate()
    if terminal != "all" and not status:
        cutoff = timezone.now() - timedelta(days=90)
        leads = leads.exclude(Q(status__in=[Lead.Status.BOOKED, Lead.Status.LOST]) & Q(updated_at__lt=cutoff))
    if query:
        leads = leads.filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query) |
            Q(email__icontains=query) | Q(event_type__icontains=query)
        )
    if status in Lead.Status.values:
        leads = leads.filter(status=status)
    if source == "__unknown__":
        leads = leads.filter(Q(lead_source="") | Q(lead_source__isnull=True))
    elif source:
        leads = leads.filter(lead_source=source)
    if event_type:
        leads = leads.filter(event_type=event_type)
    if follow_up == "due":
        leads = leads.filter(next_follow_up__lte=today).exclude(status__in=[Lead.Status.BOOKED, Lead.Status.LOST])
    elif follow_up == "overdue":
        leads = leads.filter(next_follow_up__lt=today).exclude(status__in=[Lead.Status.BOOKED, Lead.Status.LOST])
    elif follow_up == "today":
        leads = leads.filter(next_follow_up=today).exclude(status__in=[Lead.Status.BOOKED, Lead.Status.LOST])
    elif follow_up == "upcoming":
        leads = leads.filter(next_follow_up__gt=today).exclude(status__in=[Lead.Status.BOOKED, Lead.Status.LOST])
    elif follow_up == "unscheduled":
        leads = leads.filter(next_follow_up__isnull=True).exclude(status__in=[Lead.Status.BOOKED, Lead.Status.LOST])
    try:
        if created_from:
            leads = leads.filter(created_at__date__gte=date.fromisoformat(created_from))
        if created_to:
            leads = leads.filter(created_at__date__lte=date.fromisoformat(created_to))
    except ValueError:
        created_from = created_to = ""

    allowed_sorts = {
        "newest": "-created_at", "oldest": "created_at", "name": "first_name",
        "event_date": F("event_date").asc(nulls_last=True),
        "value_high": F("estimated_value").desc(nulls_last=True),
        "value_low": F("estimated_value").asc(nulls_last=True),
    }
    sort = request.GET.get("sort", "newest")
    leads = leads.order_by(allowed_sorts.get(sort, "-created_at"))
    all_leads = base
    booked = all_leads.filter(status=Lead.Status.BOOKED).count()
    total = all_leads.count()
    summary = [
        {"label": "New Leads", "value": all_leads.filter(status=Lead.Status.NEW).count(), "icon": "bi-person-plus", "note": "Awaiting first contact"},
        {"label": "Follow-ups Due", "value": all_leads.overdue_followups(today).count(), "icon": "bi-clock-history", "note": "Need your attention"},
        {"label": "Active Pipeline Value", "value": f"{profile.default_currency} {all_leads.exclude(status__in=[Lead.Status.BOOKED, Lead.Status.LOST]).pipeline_value():,.0f}", "icon": "bi-cash-stack", "note": "Estimated value of open leads"},
        {"label": "Lead-to-Booking Conversion", "value": f"{(booked / total * 100) if total else 0:.1f}%", "icon": "bi-graph-up-arrow", "note": f"{booked} of {total} unarchived leads booked" if total else "No leads to measure yet"},
    ]
    filtered_leads = list(leads)
    stage_records = {key: [] for key, _ in Lead.Status.choices}
    for lead in filtered_leads:
        stage_records[lead.status].append(lead)
    stages = []
    for key, label in Lead.Status.choices:
        records = stage_records[key]
        stages.append({"key": key, "label": label,
                       "leads": records, "count": len(records),
                       "value": sum((item.estimated_value or Decimal("0")) for item in records)})
    paginator = Paginator(leads, 10)
    page = paginator.get_page(request.GET.get("page"))
    retained = request.GET.copy()
    retained.pop("page", None)
    sources = scope_leads(Lead.objects.all(), request.studio_access).exclude(lead_source="").values_list("lead_source", flat=True).distinct().order_by("lead_source")
    event_types = scope_leads(Lead.objects.all(), request.studio_access).exclude(event_type="").values_list("event_type", flat=True).distinct().order_by("event_type")
    tasks_due = scope_client_tasks(ClientTask.objects.all(), request.studio_access).filter(lead__in=all_leads, status__in=[ClientTask.Status.OPEN, ClientTask.Status.IN_PROGRESS]).select_related("lead").order_by(F("due_date").asc(nulls_last=True), "-priority")[:6]
    recent_activity = ClientActivity.objects.filter(photographer=profile, lead__in=all_leads).select_related("lead").order_by("-occurred_at")[:5]
    source_rows = list(all_leads.exclude(lead_source="").values("lead_source").annotate(
        count=Count("id"), booked=Count("id", filter=Q(status=Lead.Status.BOOKED)),
        pipeline_value=Coalesce(Sum("estimated_value", filter=~Q(status__in=[Lead.Status.BOOKED, Lead.Status.LOST])), Value(Decimal("0")), output_field=DecimalField())
    ).order_by("-booked", "-count")[:5])
    for row in source_rows:
        row["conversion"] = row["booked"] / row["count"] * 100 if row["count"] else 0
    context = _dashboard_context(request, "leads", "Leads")
    context.update({"lead_summary": summary, "lead_stages": stages, "lead_page": page,
                    "add_lead_url": f'{reverse("photographer_workspace:add_lead")}?{urlencode({"next": reverse("photographer_workspace:leads")})}',
                    "lead_sources": sources, "lead_query": query, "selected_status": status,
                    "selected_source": source, "selected_event_type": event_type, "event_types": event_types,
                    "selected_sort": sort, "today": today, "tasks_due": tasks_due,
                    "recent_activity": recent_activity, "source_rows": source_rows,
                    "lead_status_choices": Lead.Status.choices, "result_count": len(filtered_leads),
                    "selected_follow_up": follow_up, "created_from": created_from, "created_to": created_to,
                    "terminal": terminal, "retained_query": retained.urlencode(),
                    "has_filters": any([query, status, source, event_type, follow_up, created_from, created_to, terminal == "all"])})
    return render(request, "photographer_workspace/leads.html", context)


@photographer_workspace_required
@require_GET
def clients_workspace(request):
    """Render the searchable, photographer-scoped client directory."""
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    profile = request.studio
    now = timezone.now()
    from apps.clients.financial_ledger import ISSUED, with_balances
    upcoming = scope_assigned(ClientSession.objects.all(), request.studio_access).filter(
        client=OuterRef("pk"), starts_at__gte=now,
    ).exclude(status=ClientSession.Status.CANCELLED).order_by("starts_at")
    can_view_financials = request.studio_access.allows_view("financials")
    invoices = ClientInvoice.objects.for_photographer(profile).filter(
        client=OuterRef("pk"),
    ) if can_view_financials else ClientInvoice.objects.none()
    invoices = with_balances(invoices.filter(status__in=ISSUED, currency=profile.default_currency)).order_by().values("client").annotate(
        due=Sum("balance_due")
    )
    activity = ClientActivity.objects.for_photographer(profile).filter(
        client=OuterRef("pk")
    ).order_by("-occurred_at")
    all_clients = scope_assigned(Client.objects.all(), request.studio_access)
    clients = all_clients.annotate(
        next_session_at=Subquery(upcoming.values("starts_at")[:1]),
        next_session_type=Subquery(upcoming.values("session_type")[:1]),
        outstanding_balance=Coalesce(Subquery(invoices.values("due")[:1]), Value(Decimal("0.00")), output_field=DecimalField()),
        last_activity_at=Subquery(activity.values("occurred_at")[:1]),
        last_activity_label=Subquery(activity.values("description")[:1]),
    )
    # Keep directory parameters bounded and allowlisted before they reach the
    # queryset.  The form advertises "name", which includes the persisted full
    # name rather than only either name component in isolation.
    query = request.GET.get("q", "").strip()[:200]
    status = request.GET.get("status", "").strip()
    client_type = request.GET.get("client_type", "").strip()
    tag = request.GET.get("tag", "").strip()[:50]
    has_session = request.GET.get("upcoming", "").strip()
    has_balance = request.GET.get("balance", "").strip()
    status = status if status in Client.Status.values else ""
    client_type = client_type if client_type in Client.ClientType.values else ""
    has_session = has_session if has_session in {"yes", "no"} else ""
    has_balance = has_balance if has_balance in {"yes", "no"} else ""
    if query:
        clients = clients.annotate(
            search_full_name=Concat("first_name", Value(" "), "last_name")
        ).filter(Q(first_name__icontains=query) | Q(last_name__icontains=query) |
                 Q(search_full_name__icontains=query) | Q(email__icontains=query) |
                 Q(phone__icontains=query) | Q(company__icontains=query))
    if status:
        clients = clients.filter(status=status)
    if client_type:
        clients = clients.filter(client_type=client_type)
    tags = sorted({str(item) for values in all_clients.values_list("tags", flat=True)
                   for item in (values or [])}, key=str.casefold)
    canonical_tag = next((item for item in tags if item.casefold() == tag.casefold()), None) if tag else None
    if tag:
        if canonical_tag is None:
            clients = clients.none()
        else:
            # JSON containment is not portable to every supported test database.
            # Keep this scoped projection small (only id/tags) and never load a
            # global client collection into application memory.
            matching_ids = [client.pk for client in clients.only("pk", "tags")
                            if canonical_tag.casefold() in {str(item).casefold() for item in client.tags}]
            clients = clients.filter(pk__in=matching_ids)
    if has_session == "yes":
        clients = clients.filter(next_session_at__isnull=False)
    elif has_session == "no":
        clients = clients.filter(next_session_at__isnull=True)
    if has_balance == "yes":
        clients = clients.filter(outstanding_balance__gt=0)
    elif has_balance == "no":
        clients = clients.filter(outstanding_balance=0)
    clients = clients.order_by("last_name", "first_name")

    outstanding_total = (all_clients.outstanding_balances().filter(currency=profile.default_currency).aggregate(
        total=Coalesce(Sum("balance_due"), Value(Decimal("0.00")), output_field=DecimalField())
    )["total"] if can_view_financials else Decimal("0.00"))
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    client_counts = all_clients.aggregate(
        total=Count("pk"), active=Count("pk", filter=Q(status=Client.Status.ACTIVE)),
        new=Count("pk", filter=Q(created_at__gte=month_start)),
    )
    summary = [
        {"label": "Total Clients", "value": client_counts["total"], "icon": "bi-people", "note": "All client relationships"},
        {"label": "Active Clients", "value": client_counts["active"], "icon": "bi-person-check", "note": "Currently active"},
        {"label": "New This Month", "value": client_counts["new"], "icon": "bi-person-plus", "note": "Added since the start of the month"},
    ]
    if can_view_financials:
        summary.append({"label": "Outstanding Balance", "value": f"{profile.default_currency} {outstanding_total:,.2f}", "icon": "bi-wallet2", "note": "Open invoices in " + profile.default_currency})
    paginator = Paginator(clients, 12)
    page = paginator.get_page(request.GET.get("page"))
    retained = request.GET.copy()
    for key, value in (("q", query), ("status", status), ("client_type", client_type),
                       ("tag", canonical_tag or tag), ("upcoming", has_session),
                       ("balance", has_balance)):
        if value:
            retained[key] = value
        else:
            retained.pop(key, None)
    retained.pop("page", None)
    context = _dashboard_context(request, "clients", "Clients")
    context.update({
        "client_summary": summary, "client_page": page, "client_query": query,
        "selected_status": status, "selected_client_type": client_type, "selected_tag": canonical_tag or tag,
        "selected_upcoming": has_session, "selected_balance": has_balance, "client_tags": tags,
        "client_status_choices": Client.Status.choices, "client_type_choices": Client.ClientType.choices,
        "retained_query": retained.urlencode(), "result_count": paginator.count,
        "has_filters": any([query, status, client_type, tag, has_session, has_balance]),
    })
    return render(request, "photographer_workspace/clients.html", context)


def _storage_state(photographer, storage_used):
    limit = _storage_limit_bytes(photographer)
    if limit is None:
        return {
            "limit_bytes": None,
            "available_bytes": None,
            "percent": 0,
            "limit_label": "Custom",
            "available_label": "Custom",
        }
    available = max(limit - storage_used, 0)
    percent = min(round(storage_used / limit * 100), 100) if limit else 100
    return {
        "limit_bytes": limit,
        "available_bytes": available,
        "percent": percent,
        "limit_label": _format_storage(limit),
        "available_label": _format_storage(available),
    }


def _format_storage(byte_count):
    """Return a compact, presentation-ready storage value."""
    if byte_count >= 1024**3:
        return f"{byte_count / 1024**3:.1f} GB"
    if byte_count >= 1024**2:
        return f"{byte_count / 1024**2:.1f} MB"
    return f"{byte_count / 1024:.1f} KB" if byte_count else "0 GB"


def _gallery_summary(pipeline_counts, storage_used, storage_state):
    storage_percent = storage_state["percent"]
    return [
        {"label": "Total Galleries", "value": sum(pipeline_counts.values()), "icon": "bi-images", "note": "Across every workflow stage"},
        {"label": "Active Galleries", "value": sum(count for status, count in pipeline_counts.items() if status not in {Gallery.Status.ARCHIVED, Gallery.Status.EXPIRED, Gallery.Status.DELIVERED}), "icon": "bi-activity", "note": "Currently in your workflow"},
        {"label": "Ready to Deliver", "value": pipeline_counts.get(Gallery.Status.READY, 0), "icon": "bi-send-check", "note": "Awaiting your delivery"},
        {"label": "Storage Used", "value": _format_storage(storage_used), "icon": "bi-device-ssd", "note": f"{_format_storage(storage_used)} of {storage_state['limit_label']}", "percent": storage_percent},
    ]


@photographer_workspace_required
@require_GET
def galleries_dashboard(request):
    galleries = _accessible_galleries(request).select_related("client")
    now = timezone.now()
    storage_used = galleries.aggregate(total=Coalesce(Sum("storage_used"), Value(0), output_field=DecimalField()))["total"]
    storage_state = _storage_state(request.studio, storage_used)
    pipeline_counts = {row["status"]: row["count"] for row in galleries.order_by().values("status").annotate(count=Count("id"))}
    gallery_total = sum(pipeline_counts.values())
    pipeline = [
        {"key": key, "label": label, "count": pipeline_counts.get(key, 0), "percent": round(pipeline_counts.get(key, 0) / max(gallery_total, 1) * 100)}
        for key, label in Gallery.Status.choices
        if key not in {Gallery.Status.ARCHIVED, Gallery.Status.EXPIRED}
    ]
    activity_icons = {
        GalleryActivity.EventType.CLIENT_VIEWED: "bi-eye",
        GalleryActivity.EventType.CLIENT_FAVORITED: "bi-heart",
        GalleryActivity.EventType.PHOTO_DOWNLOADED: "bi-download",
        GalleryActivity.EventType.GALLERY_DOWNLOADED: "bi-download",
        GalleryActivity.EventType.GALLERY_SHARED: "bi-share",
    }
    client_activity = _accessible_gallery_activity(request).filter(
        actor_type=GalleryActivity.ActorType.CLIENT,
        event_type__in=activity_icons,
    ).select_related("gallery")[:6]
    activity = [{"icon": activity_icons[item.event_type], "action": item.title or item.get_event_type_display(),
                 "gallery": item.gallery.name, "time": item.created_at, "url": reverse("photographer_workspace:gallery_workspace", args=[item.gallery_id])}
                for item in client_activity]
    deadlines = []
    for gallery in galleries.filter(Q(expires_at__gte=now) | Q(event_date__gte=timezone.localdate())).order_by("expires_at", "event_date")[:6]:
        if gallery.expires_at:
            days = (gallery.expires_at.date() - timezone.localdate()).days
            deadlines.append({"gallery": gallery, "type": "Expires", "date": gallery.expires_at, "urgency": "Urgent" if days <= 3 else "Soon", "urgent": days <= 3})
        elif gallery.event_date:
            days = (gallery.event_date - timezone.localdate()).days
            deadlines.append({"gallery": gallery, "type": "Delivery target", "date": gallery.event_date, "urgency": "Urgent" if days <= 3 else "Upcoming", "urgent": days <= 3})
    attention = []
    failed_jobs = AIJob.objects.for_photographer(request.studio).filter(gallery__in=galleries, status=AIJob.Status.FAILED).count() if request.studio_access.allows_view("ai") else 0
    if failed_jobs:
        attention.append({"icon": "bi-exclamation-triangle", "title": f"{failed_jobs} processing job{'s' if failed_jobs != 1 else ''} failed", "description": "Review the failure details and retry when ready.", "url": reverse("photographer_workspace:ai_processing"), "action": "Review failures", "tone": "danger"})
    ready_count = pipeline_counts.get(Gallery.Status.READY, 0)
    if ready_count:
        attention.append({"icon": "bi-send-check", "title": f"{ready_count} {'galleries are' if ready_count != 1 else 'gallery is'} ready to deliver", "description": "Open the gallery to complete client delivery.", "url": reverse("photographer_workspace:all_galleries") + "?status=ready", "action": "View ready", "tone": "warning"})
    if storage_state["limit_bytes"] is not None and storage_state["percent"] >= 80:
        attention.append({"icon": "bi-device-ssd", "title": "Storage is approaching its limit", "description": f"{_format_storage(storage_used)} of {storage_state['limit_label']} is in use.", "url": reverse("photographer_workspace:gallery_upload_queue"), "action": "Manage storage", "tone": "warning"})
    recent_galleries = list(galleries.prefetch_related(Prefetch(
        "assigned_members", queryset=_gallery_card_members(request.studio), to_attr="card_members",
    ))[:6])
    for gallery in recent_galleries:
        _set_gallery_card_photographer(gallery, request.studio)
        gallery.delivery_label = "Delivered" if gallery.status == Gallery.Status.DELIVERED else "Published" if gallery.status == Gallery.Status.PUBLISHED else "Not delivered"
        gallery.badge_variant = "success" if gallery.status in {Gallery.Status.READY, Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED} else "warning" if gallery.status in {Gallery.Status.UPLOADING, Gallery.Status.PROCESSING, Gallery.Status.REVIEW} else "neutral"
    context = _dashboard_context(request, "galleries", "Galleries")
    context.update({
        "has_galleries": bool(gallery_total),
        "gallery_summary": _gallery_summary(pipeline_counts, storage_used, storage_state), "recent_galleries": recent_galleries,
        "delivery_pipeline": pipeline, "recent_client_activity": activity, "gallery_attention": attention[:5],
        "storage": {"used": _format_storage(storage_used), "available": storage_state["available_label"], "available_bytes": storage_state["available_bytes"], "limit": storage_state["limit_label"], "percent": storage_state["percent"], "percent_display": f"{storage_state['percent']}%"},
        "gallery_deadlines": deadlines,
    })
    return render(request, "photographer_workspace/galleries/dashboard.html", context)


def _accessible_galleries(request):
    """Return galleries visible to this workspace access context."""
    return scope_assigned(Gallery.objects.all(), request.studio_access)


def _accessible_photos(request):
    return GalleryPhoto.objects.for_photographer(request.studio).filter(gallery__in=_accessible_galleries(request)).distinct()


def _accessible_albums(request):
    return Album.objects.for_photographer(request.studio).filter(gallery__in=_accessible_galleries(request)).distinct()


def _accessible_gallery_activity(request):
    return GalleryActivity.objects.for_photographer(request.studio).filter(gallery__in=_accessible_galleries(request)).distinct()


def _unique_gallery_slug(profile, name, exclude_pk=None):
    base = slugify(name)[:200] or "gallery"
    slug, suffix = base, 2
    matches = Gallery.objects.for_photographer(profile)
    if exclude_pk:
        matches = matches.exclude(pk=exclude_pk)
    while matches.filter(slug=slug).exists():
        slug = f"{base[:210-len(str(suffix))]}-{suffix}"
        suffix += 1
    return slug


AI_TASK_ICONS = {
    AIJob.TaskType.FACE_DETECTION: "bi-person-bounding-box", AIJob.TaskType.FACE_CLUSTERING: "bi-people",
    AIJob.TaskType.DUPLICATE_DETECTION: "bi-copy", AIJob.TaskType.BLUR_DETECTION: "bi-droplet-half",
    AIJob.TaskType.CLOSED_EYES_DETECTION: "bi-eye-slash", AIJob.TaskType.IMAGE_QUALITY_SCORING: "bi-stars",
    AIJob.TaskType.SCENE_RECOGNITION: "bi-image", AIJob.TaskType.OBJECT_DETECTION: "bi-bounding-box-circles",
    AIJob.TaskType.COLOR_DETECTION: "bi-palette", AIJob.TaskType.KEYWORD_GENERATION: "bi-tags",
    AIJob.TaskType.SEARCH_INDEXING: "bi-search",
}


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def ai_processing_center(request):
    profile = request.studio
    galleries = _accessible_galleries(request).order_by("name")
    if request.method == "POST":
        gallery_ids = request.POST.getlist("gallery_ids")
        task_types = request.POST.getlist("task_types")
        selected_galleries = galleries.filter(pk__in=gallery_ids)
        if selected_galleries.count() != len(set(gallery_ids)):
            raise PermissionDenied
        valid_tasks = [task for task in task_types if task in AIJob.TaskType.values]
        created = 0
        with transaction.atomic():
            for gallery in selected_galleries:
                for task_type in valid_tasks:
                    if AIJob.objects.filter(gallery=gallery, task_type=task_type, status__in=[AIJob.Status.QUEUED, AIJob.Status.RUNNING]).exists():
                        continue
                    job = AIJob.objects.create(photographer=profile, gallery=gallery, task_type=task_type, estimated_seconds=max(gallery.image_count * 2, 60))
                    AIProcessingStatus.objects.create(job=job, total_images=gallery.image_count)
                    created += 1
        if created:
            messages.success(request, f"{created} AI processing job{'s' if created != 1 else ''} added to the queue.")
        else:
            messages.warning(request, "Select at least one gallery and AI task, or choose work that is not already active.")
        return redirect("photographer_workspace:ai_processing")

    jobs = AIJob.objects.for_photographer(profile).filter(gallery__in=_accessible_galleries(request)).select_related("gallery", "gallery__client", "progress")
    active_jobs = list(jobs.active().order_by("queued_at"))
    completed_jobs = list(jobs.filter(status=AIJob.Status.COMPLETED)[:10])
    failed_jobs = list(jobs.filter(status=AIJob.Status.FAILED)[:8])
    capabilities = []
    for task_type, label in AIJob.TaskType.choices:
        latest = jobs.filter(task_type=task_type).first()
        capabilities.append({"key": task_type, "label": label, "icon": AI_TASK_ICONS[task_type], "job": latest})
    context = _dashboard_context(request, "ai_processing", "AI Processing")
    context.update({
        "galleries": galleries, "task_choices": AIJob.TaskType.choices, "queue_jobs": active_jobs,
        "completed_jobs": completed_jobs, "failed_jobs": failed_jobs, "capabilities": capabilities,
        "ai_summary": [
            {"label": "Galleries Processing", "value": jobs.filter(status=AIJob.Status.RUNNING).values("gallery").distinct().count(), "icon": "bi-images", "tone": "purple"},
            {"label": "Images Processed", "value": sum(getattr(job, "progress", None).completed_images for job in jobs.filter(status=AIJob.Status.COMPLETED) if getattr(job, "progress", None)), "icon": "bi-check2-circle", "tone": "green"},
            {"label": "Pending Jobs", "value": jobs.filter(status=AIJob.Status.QUEUED).count(), "icon": "bi-clock", "tone": "amber"},
            {"label": "Failed Jobs", "value": jobs.filter(status=AIJob.Status.FAILED).count(), "icon": "bi-exclamation-triangle", "tone": "red"},
        ],
    })
    return render(request, "photographer_workspace/galleries/ai_processing.html", context)


@photographer_workspace_required
@require_POST
def ai_job_action(request, pk):
    job = get_object_or_404(AIJob.objects.for_photographer(request.studio).filter(gallery__in=_accessible_galleries(request)), pk=pk)
    action = request.POST.get("action")
    if action == "retry" and job.status == AIJob.Status.FAILED:
        job.status, job.error_summary, job.error_details = AIJob.Status.QUEUED, "", ""
        job.started_at, job.completed_at = None, None
        job.save(update_fields=["status", "error_summary", "error_details", "started_at", "completed_at", "updated_at"])
        AIProcessingStatus.objects.update_or_create(job=job, defaults={"total_images": job.gallery.image_count, "completed_images": 0, "failed_images": 0, "current_stage": ""})
        messages.success(request, "The AI job was returned to the queue.")
    elif action == "cancel" and job.status in {AIJob.Status.QUEUED, AIJob.Status.RUNNING, AIJob.Status.FAILED}:
        job.status, job.completed_at = AIJob.Status.CANCELLED, timezone.now()
        job.save(update_fields=["status", "completed_at", "updated_at"])
        messages.success(request, "The AI job was cancelled.")
    return redirect("photographer_workspace:ai_processing")


def _gallery_card_members(profile):
    """Bounded, tenant-filtered assignment metadata; never expose member emails."""
    return StudioMembership.objects.filter(
        studio=profile, status=StudioMembership.Status.ACTIVE, user__isnull=False,
    ).select_related("user").order_by("user__first_name", "user__last_name", "pk")


def _set_gallery_card_photographer(gallery, profile):
    names = [member.user.full_name or "Team member" for member in gallery.card_members]
    if not names and profile.business_type == PhotographerProfile.BusinessType.INDIVIDUAL:
        names = [profile.user.full_name or profile.display_name or "Photographer"]
    gallery.card_photographer = ", ".join(names) if names else "Unassigned"
    gallery.card_photographer_initials = "".join(
        word[0].upper() for word in names[0].split()[:2]
    ) if names else ""


def _set_gallery_card_clients(galleries, access):
    """At most three client previews per page card; count unique eligible invitees in SQL."""
    from django.db.models import Window
    from django.db.models.functions import Lower, RowNumber, Trim

    if not galleries:
        return
    gallery_ids = [gallery.pk for gallery in galleries]
    eligible = GalleryInvitation.objects.filter(
        gallery_id__in=gallery_ids,
        status__in=(GalleryInvitation.Status.NOT_SENT, GalleryInvitation.Status.PENDING,
                    GalleryInvitation.Status.ACTIVE),
    ).annotate(identity=Lower(Trim("email"))).exclude(identity="")
    primary_emails = Q()
    for gallery in galleries:
        if gallery.client_id and gallery.client.email.strip():
            primary_emails |= Q(gallery_id=gallery.pk, identity=gallery.client.email.strip().lower())
    if primary_emails:
        eligible = eligible.exclude(primary_emails)

    totals = dict(eligible.order_by().values("gallery_id").annotate(
        total=Count("identity", distinct=True)
    ).values_list("gallery_id", "total"))
    # The oldest eligible invitation represents each normalized email. Partition
    # the representatives by gallery and fetch only the first three, not every invite.
    representative = eligible.filter(
        gallery_id=OuterRef("gallery_id"), identity=OuterRef("identity")
    ).order_by("pk").values("pk")[:1]
    previews = eligible.filter(pk=Subquery(representative)).annotate(
        card_row=Window(expression=RowNumber(), partition_by=[F("gallery_id")], order_by=F("pk").asc())
    ).filter(card_row__lte=3).order_by("gallery_id", "pk")
    by_gallery = {}
    for invitation in previews:
        by_gallery.setdefault(invitation.gallery_id, []).append(invitation)

    # A gallery grant already permits viewing the primary client and its invitations.
    # CRM photos, however, must independently respect the CRM record scope.
    client_ids = {gallery.client_id for gallery in galleries if gallery.client_id}
    invite_emails = {invitation.identity for invitations in by_gallery.values() for invitation in invitations}
    photo_candidates = scope_assigned(Client.objects.all(), access).annotate(
        identity=Lower(Trim("email"))
    ).filter(Q(pk__in=client_ids) | Q(identity__in=invite_emails)).only("id", "email", "profile_photo")
    photos_by_id = {}
    photos_by_email = {}
    for client in photo_candidates:
        photos_by_id[client.pk] = client.profile_photo
        photos_by_email.setdefault(client.identity, []).append(client.profile_photo)

    def avatar(name, status, photo):
        initials = "".join(word[0].upper() for word in name.split()[:2])
        return {"name": name, "status": status, "initials": initials, "photo_url": photo.url if photo else ""}

    for gallery in galleries:
        people = []
        if gallery.client_id:
            people.append(avatar(str(gallery.client) or "Client", "Primary client",
                                 photos_by_id.get(gallery.client_id)))
        for invitation in by_gallery.get(gallery.pk, []):
            if len(people) == 3:
                break
            matches = photos_by_email.get(invitation.identity, [])
            people.append(avatar(invitation.client_name.strip() or "Invited client",
                                 invitation.get_status_display(), matches[0] if len(matches) == 1 else None))
        gallery.card_client_preview = people
        gallery.card_client_count = int(bool(gallery.client_id)) + totals.get(gallery.pk, 0)
        gallery.card_client_overflow = max(0, gallery.card_client_count - len(people))


@photographer_workspace_required
@require_GET
def all_galleries(request):
    profile = request.studio
    card_photos = card_photo_candidates(GalleryPhoto.objects.for_photographer(profile).filter(
        gallery__in=_accessible_galleries(request), gallery_id=OuterRef("pk")
    ))
    # Cards only use the first eligible photo ID; do not fetch every photo
    # from each gallery on the page. Preserve the original scoped queryset.
    all_records = _accessible_galleries(request).active()
    active_members = _gallery_card_members(profile)
    galleries = all_records.select_related("client").prefetch_related(
        Prefetch("assigned_members", queryset=active_members, to_attr="card_members")
    ).annotate(
        card_photo_id=Subquery(card_photos.values("pk")[:1]),
        card_photo_file=Subquery(card_photos.values("file")[:1]),
    )
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "").strip()
    client = request.GET.get("client", "").strip()
    event_date = request.GET.get("event_date", "").strip()
    photographer_filter = request.GET.get("photographer", "").strip()
    # Only offer team members assigned to records visible in this workspace.
    member_choices = list(active_members.filter(
        assigned_galleries__in=all_records
    ).distinct())
    member_ids = {str(member.pk): member.pk for member in member_choices}
    if photographer_filter == "unassigned":
        galleries = galleries.exclude(assigned_members__in=active_members)
    elif photographer_filter:
        galleries = galleries.filter(assigned_members__pk=member_ids[photographer_filter]) if photographer_filter in member_ids else galleries.none()
    sort = request.GET.get("sort", "updated").strip()
    if query:
        galleries = galleries.filter(Q(name__icontains=query) | Q(description__icontains=query) | Q(client__first_name__icontains=query) | Q(client__last_name__icontains=query))
    if status in Gallery.Status.values:
        galleries = galleries.filter(status__in=[Gallery.Status.UPLOADING, Gallery.Status.PROCESSING]) if status == Gallery.Status.PROCESSING else galleries.filter(status=status)
    if client.isdigit():
        galleries = galleries.filter(client_id=client)
    if event_date:
        galleries = galleries.filter(event_date=event_date)
    ordering = {"updated": "-updated_at", "newest": "-created_at", "name": "name", "event_soon": "event_date", "images": "-image_count"}
    galleries = galleries.order_by(ordering.get(sort, "-updated_at"))
    paginator = Paginator(galleries, 12)
    page = paginator.get_page(request.GET.get("page"))
    page.object_list = list(page.object_list)
    _set_gallery_card_clients(page.object_list, request.studio_access)
    for gallery in page.object_list:
        _set_gallery_card_photographer(gallery, profile)
        gallery.card_thumbnail_url = ""
        if settings.GALLERY_STORAGE_BACKEND == "b2":
            if gallery.cover_image:
                gallery.card_thumbnail_url = gallery.cover_mobile_url
            elif gallery.card_photo_id and gallery.card_photo_file:
                photo = GalleryPhoto(pk=gallery.card_photo_id, gallery=gallery,
                                     photographer_id=gallery.photographer_id, file=gallery.card_photo_file)
                gallery.card_thumbnail_url = photo.card_thumbnail_url
        elif gallery.cover_image or gallery.card_photo_id:
            gallery.card_thumbnail_url = reverse("photographer_workspace:gallery_card_thumbnail", args=[gallery.pk])
    retained = request.GET.copy()
    retained.pop("page", None)
    counts = all_records.aggregate(
        total=Count("pk"),
        draft=Count("pk", filter=Q(status=Gallery.Status.DRAFT)),
        processing=Count("pk", filter=Q(status__in=[Gallery.Status.UPLOADING, Gallery.Status.PROCESSING])),
        ready=Count("pk", filter=Q(status=Gallery.Status.READY)),
        published=Count("pk", filter=Q(status=Gallery.Status.PUBLISHED)),
    )
    summary = [
        {"label": "All Galleries", "value": counts["total"], "status": ""},
        {"label": "Draft", "value": counts["draft"], "status": Gallery.Status.DRAFT},
        {"label": "Processing", "value": counts["processing"], "status": Gallery.Status.PROCESSING},
        {"label": "Ready", "value": counts["ready"], "status": Gallery.Status.READY},
        {"label": "Published", "value": counts["published"], "status": Gallery.Status.PUBLISHED},
    ]
    context = _dashboard_context(request, "all_galleries", "All Galleries")
    access = request.studio_access
    can_update = access.allows_action("galleries.update")
    context.update({
        "gallery_can_update": can_update,
        "gallery_can_create": access.allows_action("galleries.create"),
        "gallery_can_delete": access.allows_action("galleries.delete"),
        "gallery_can_assign": can_update and (access.membership is None or (
            access.scope("galleries") == "all" and access.allows("assignments")
        )),
        "gallery_photographer_choices": member_choices,
        "gallery_show_unassigned": profile.business_type == PhotographerProfile.BusinessType.STUDIO,
        "selected_photographer": photographer_filter,
        "gallery_page": page, "gallery_query": query, "selected_status": status,
        "selected_client": client, "selected_event_date": event_date, "selected_sort": sort,
        "gallery_status_choices": Gallery.Status.choices, "gallery_clients": Client.objects.for_photographer(profile).order_by("first_name", "last_name"),
        "gallery_summary_strip": summary, "retained_query": retained.urlencode(), "has_filters": any([query, status, client, event_date, photographer_filter])})
    return render(request, "photographer_workspace/galleries/all.html", context)


@photographer_workspace_required
@require_GET
def gallery_archive(request):
    profile = request.studio
    records = _accessible_galleries(request).archived().select_related("client", "archived_by").prefetch_related(
        Prefetch("assigned_members", queryset=_gallery_card_members(profile), to_attr="card_members")
    )
    query = request.GET.get("q", "").strip()
    reason, retention = request.GET.get("reason", ""), request.GET.get("retention", "")
    date_from, date_to = request.GET.get("date_from", ""), request.GET.get("date_to", "")
    storage, sort = request.GET.get("storage", ""), request.GET.get("sort", "recent")
    if query:
        records = records.filter(Q(name__icontains=query) | Q(client__first_name__icontains=query) | Q(client__last_name__icontains=query))
    if reason in Gallery.ArchiveReason.values:
        records = records.filter(archive_reason=reason)
    if retention in Gallery.RetentionType.values:
        records = records.filter(retention_type=retention)
    if date_from:
        records = records.filter(archived_at__date__gte=date_from)
    if date_to:
        records = records.filter(archived_at__date__lte=date_to)
    size_filters = {"small": (0, 1024**3), "medium": (1024**3, 10 * 1024**3), "large": (10 * 1024**3, None)}
    if storage in size_filters:
        low, high = size_filters[storage]
        records = records.filter(storage_used__gte=low)
        if high:
            records = records.filter(storage_used__lt=high)
    ordering = {"recent": "-archived_at", "oldest": "archived_at", "name": "name", "storage": "-storage_used", "deletion": "scheduled_deletion_at"}
    records = records.order_by(ordering.get(sort, "-archived_at"))
    page = Paginator(records, 10).get_page(request.GET.get("page"))
    page.object_list = list(page.object_list)
    for gallery in page.object_list:
        _set_gallery_card_photographer(gallery, profile)
    retained_query = request.GET.copy(); retained_query.pop("page", None)
    all_archived = _accessible_galleries(request).archived()
    policy, _ = GalleryArchivePolicy.objects.get_or_create(photographer=profile)
    context = _dashboard_context(request, "gallery_archive", "Gallery Archive")
    context.update({
        "archive_page": page, "archive_query": query, "selected_reason": reason, "selected_retention": retention,
        "selected_date_from": date_from, "selected_date_to": date_to, "selected_storage": storage, "selected_sort": sort,
        "archive_reasons": Gallery.ArchiveReason.choices, "retention_choices": Gallery.RetentionType.choices,
        "active_galleries": _accessible_galleries(request).active().order_by("name"), "policy": policy,
        "retained_query": retained_query.urlencode(), "has_filters": any([query, reason, retention, date_from, date_to, storage]),
        "archive_metrics": [
            ("Archived Galleries", all_archived.count(), "bi-archive", "Available to restore"),
            ("Archived Photos", all_archived.aggregate(total=Coalesce(Sum("image_count"), 0))["total"], "bi-images", "Relationships preserved"),
            ("Storage Used", all_archived.aggregate(total=Coalesce(Sum("storage_used"), 0))["total"], "bi-device-ssd", "bytes"),
            ("Scheduled for Deletion", all_archived.filter(retention_type__in=[Gallery.RetentionType.SCHEDULED, Gallery.RetentionType.DELETION_PENDING]).count(), "bi-clock-history", "Review before removal"),
        ],
    })
    return render(request, "photographer_workspace/galleries/archive.html", context)


@photographer_workspace_required
@require_POST
def gallery_archive_actions(request):
    if request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "galleries", request.POST.get("action"), {"save_policy":"update","download":"view","archive":"update","restore":"update","retention":"update","permanent_delete":"delete"})
    profile = request.studio
    ids = request.POST.getlist("gallery_ids")
    records = _accessible_galleries(request).filter(pk__in=ids, deleted_at__isnull=True)
    action = request.POST.get("action")
    if action == "save_policy":
        if request.studio_access.membership is not None:
            raise PermissionDenied
        policy, _ = GalleryArchivePolicy.objects.get_or_create(photographer=profile)
        policy.archive_delivered = bool(request.POST.get("archive_delivered"))
        policy.archive_after_expiration = bool(request.POST.get("archive_after_expiration"))
        policy.warn_before_deletion = bool(request.POST.get("warn_before_deletion"))
        policy.inactivity_days = int(request.POST["inactivity_days"]) if request.POST.get("inactivity_days", "").isdigit() else None
        policy.default_retention_days = int(request.POST.get("default_retention_days", 365))
        policy.save()
        messages.success(request, "Archive policies saved.")
        return redirect("photographer_workspace:gallery_archive")
    if ids and records.count() != len(set(ids)):
        raise Http404("Gallery not found")
    if not ids:
        messages.error(request, "Select at least one gallery.")
        return redirect("photographer_workspace:gallery_archive")
    now = timezone.now()
    if action == "download":
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for gallery in records.archived().prefetch_related("photos"):
                manifest = f"Gallery: {gallery.name}\nPhotos: {gallery.image_count}\nArchived: {gallery.archived_at}\nReason: {gallery.get_archive_reason_display()}\n"
                bundle.writestr(f"{slugify(gallery.name)}/archive-info.txt", manifest)
                for photo in gallery.photos.all():
                    if photo.file:
                        with photo.open_owned_file("rb") as source:
                            bundle.writestr(f"{slugify(gallery.name)}/photos/{photo.original_name}", source.read())
        archive.seek(0)
        return FileResponse(archive, as_attachment=True, filename="lumispixel-gallery-archive.zip", content_type="application/zip")
    if action == "archive" and request.POST.get("confirm_archive"):
        reason = request.POST.get("archive_reason")
        if reason not in Gallery.ArchiveReason.values:
            messages.error(request, "Choose an archive reason.")
            return redirect("photographer_workspace:gallery_archive")
        days = int(request.POST.get("retention_days", 365))
        for gallery in records:
            gallery.previous_status = gallery.status
            gallery.status, gallery.archived_at, gallery.archived_by = Gallery.Status.ARCHIVED, now, request.user
            gallery.archive_reason = reason
            gallery.visibility = Gallery.Visibility.PRIVATE if request.POST.get("disable_public_access") else gallery.visibility
            gallery.retention_type = Gallery.RetentionType.INDEFINITE if days == 0 else Gallery.RetentionType.UNTIL_DATE
            gallery.retention_until = None if days == 0 else (now + timedelta(days=days)).date()
            gallery.save()
            log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_ARCHIVED, description="Gallery archived; albums, photos, and history were preserved.", actor=request.user)
        messages.success(request, f"Archived {records.count()} gallery records.")
    elif action == "restore":
        for gallery in records.archived():
            restored_status = gallery.previous_status if gallery.previous_status and gallery.previous_status != Gallery.Status.PUBLISHED else Gallery.Status.DRAFT
            gallery.status, gallery.archived_at, gallery.scheduled_deletion_at = restored_status, None, None
            gallery.archived_by, gallery.archive_reason, gallery.retention_until = None, "", None
            gallery.visibility = Gallery.Visibility.PRIVATE
            gallery.save()
            log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_UPDATED, title="Gallery restored", description="Restored without publishing. Visibility and expiration settings require review.", actor=request.user)
        messages.success(request, "Gallery restored privately. Review visibility and expiration before publishing.")
    elif action == "retention":
        retention_type = request.POST.get("retention_type")
        if retention_type not in Gallery.RetentionType.values:
            messages.error(request, "Choose a valid retention status.")
            return redirect("photographer_workspace:gallery_archive")
        until = request.POST.get("retention_until") or None
        with transaction.atomic():
            archived = list(records.archived().select_for_update(of=("self",)).order_by("pk"))
            require_legacy_selection(archived)
            scheduled = retention_type in [Gallery.RetentionType.SCHEDULED, Gallery.RetentionType.DELETION_PENDING]
            Gallery.objects.filter(pk__in=[item.pk for item in archived]).update(
                retention_type=retention_type, retention_until=until,
                scheduled_deletion_at=timezone.make_aware(timezone.datetime.fromisoformat(until))
                if until and scheduled else None,
            )
        messages.success(request, "Retention settings updated.")
    elif action == "permanent_delete":
        gallery = records.archived().first()
        if not gallery or len(ids) != 1 or request.POST.get("gallery_name") != gallery.name or not request.POST.get("acknowledge_delete"):
            messages.error(request, "Permanent deletion requires the exact gallery name and explicit acknowledgment.")
        else:
            with transaction.atomic():
                gallery = get_object_or_404(records.archived().select_for_update(of=("self",)), pk=gallery.pk)
                require_legacy_selection([gallery])
                if request.POST.get("gallery_name") != gallery.name:
                    raise PermissionDenied
                if gallery.orders.exists():
                    gallery.deleted_at = now
                    gallery.save(update_fields=["deleted_at", "updated_at"])
                    messages.warning(request, "Gallery access was removed, but required financial transaction history was retained.")
                    return redirect("photographer_workspace:gallery_archive")
                enqueue_gallery_storage_cleanup([gallery])
                gallery.deleted_at = now
                gallery.save(update_fields=["deleted_at", "updated_at"])
                gallery.delete()
            messages.success(request, "Gallery and associated non-financial records permanently deleted.")
    return redirect("photographer_workspace:gallery_archive")


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def create_gallery(request):
    profile = request.studio
    initial = {}
    requested_design = request.GET.get("design")
    valid_designs = {choice.value for choice in Gallery.DesignTemplate}
    if request.method == "GET" and requested_design in valid_designs:
        initial["design_template"] = requested_design
    if request.method == "GET" and request.GET.get("booking"):
        booking_id = request.GET["booking"]
        if not booking_id.isascii() or not booking_id.isdecimal() or len(booking_id) > 18:
            raise Http404("Booking not found")
        booking = get_object_or_404(scope_assigned(ClientSession.objects.all(), request.studio_access).filter(event_kind=ClientSession.EventKind.BOOKING), pk=booking_id)
        initial.update({"booking": booking.pk, "client": booking.client_id, "event_date": timezone.localtime(booking.starts_at).date()})
    form = GalleryForm(request.POST or None, request.FILES or None, photographer=profile, access=request.studio_access, initial=initial)
    form.fields["description"].widget.attrs["rows"] = 3
    form.fields["cover_image"].widget.attrs["accept"] = "image/jpeg,image/png,image/webp"
    form.fields["name"].widget.attrs["placeholder"] = "e.g. Maya & Rowan"
    if request.method == "POST" and form.is_valid():
        gallery = form.save(commit=False)
        gallery.photographer = profile
        gallery.slug = _unique_gallery_slug(profile, gallery.name)
        gallery.full_clean()
        with transaction.atomic():
            gallery.save()
            from apps.internal_ops.iw14_events import capture_creation
            capture_creation("gallery.created", source_id=gallery.pk, workspace_id=profile.pk)
        # Semantic authorization is separate and gated; facial search remains off.
        if request.POST.get("semantic_search_enabled") == "on":
            from apps.visual_search.models import GallerySemanticSearchPolicy
            from apps.visual_search.semantic import semantic_enabled
            if semantic_enabled() and getattr(settings, "VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED", False):
                GallerySemanticSearchPolicy.objects.update_or_create(
                    gallery=gallery, defaults={"processing_authorized": True}
                )
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_CREATED,
                             description=f"{gallery.name} was created and its workspace is ready.", actor=request.user)
        messages.success(request, "Gallery created. Your workspace is ready.")
        return redirect("photographer_workspace:gallery_workspace", pk=gallery.pk)
    if request.method == "POST":
        for field_name in form.errors:
            if field_name in form.fields:
                field = form.fields[field_name]
                field.widget.attrs["aria-invalid"] = "true"
                field.widget.attrs["aria-describedby"] = f"{field.widget.attrs.get('id', f'id_{field_name}')}-error"
    context = _dashboard_context(request, "all_galleries", "Create Gallery")
    context["semantic_create_available"] = bool(getattr(settings, "VISUAL_SEARCH_SEMANTIC_ENABLED", False) and getattr(settings, "VISUAL_SEARCH_SEMANTIC_POLICY_APPROVED", False))
    context.update({"form": form, "form_title": "Create Gallery", "form_subtitle": "Set up the gallery now. Add photos and delivery settings next.", "submit_label": "Create Gallery", "is_create_gallery": True, "hide_topbar_heading": True})
    return render(request, "photographer_workspace/galleries/form.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def edit_gallery(request, pk):
    profile = request.studio
    gallery = get_object_or_404(_accessible_galleries(request), pk=pk)
    # Resolve the persisted cover before bound ModelForm validation can mutate
    # its instance. Match the library's cover selection and private delivery.
    current_cover_url = ""
    if gallery.cover_image:
        current_cover_url = gallery.cover_mobile_url if settings.GALLERY_STORAGE_BACKEND == "b2" else reverse(
            "photographer_workspace:gallery_card_thumbnail", args=[gallery.pk]
        )
    else:
        photo = card_photo_candidates(_accessible_photos(request).filter(gallery=gallery)).first()
        if photo:
            current_cover_url = photo.card_thumbnail_url if settings.GALLERY_STORAGE_BACKEND == "b2" else reverse(
                "photographer_workspace:gallery_card_thumbnail", args=[gallery.pk]
            )
    form = GalleryForm(request.POST or None, request.FILES or None, instance=gallery, photographer=profile, access=request.studio_access)
    if request.method == "POST" and form.is_valid():
        previous = {"name": gallery.name, "status": gallery.status, "visibility": gallery.visibility, "design_template": gallery.design_template}
        gallery = form.save(commit=False)
        gallery.slug = _unique_gallery_slug(profile, gallery.name, gallery.pk)
        gallery.full_clean()
        gallery.save()
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_UPDATED,
                             description="Gallery details were updated.", actor=request.user,
                             metadata={"previous_value": previous, "new_value": {"name": gallery.name, "status": gallery.status, "visibility": gallery.visibility, "design_template": gallery.design_template}})
        messages.success(request, "Gallery updated.")
        return redirect("photographer_workspace:all_galleries")
    context = _dashboard_context(request, "all_galleries", "Edit Gallery")
    context.update({"form": form, "gallery": gallery, "current_cover_url": current_cover_url, "form_title": "Edit Gallery", "form_subtitle": "Update gallery details, access, and availability.", "submit_label": "Save Changes"})
    return render(request, "photographer_workspace/galleries/form.html", context)


@photographer_workspace_required
@require_POST
def gallery_actions(request):
    profile = request.studio
    raw_ids = request.POST.getlist("gallery_ids")
    if any(not value.isascii() or not value.isdecimal() or len(value) > 19 for value in raw_ids):
        raise PermissionDenied
    ids = [int(value) for value in raw_ids]
    if any(not 0 < value <= 9223372036854775807 for value in ids):
        raise PermissionDenied
    records = _accessible_galleries(request).filter(pk__in=ids)
    action = request.POST.get("action")
    if ids and records.count() != len(set(ids)):
        # A timed-out delete may have committed before the browser retried.
        # Only an owner with durable, tenant-matched deletion evidence can
        # acknowledge a fully removed selection. Never authorize live or
        # foreign galleries here, and never bypass member assignment checks.
        if (action == "delete" and request.studio_access.membership is None
                and not Gallery.objects.filter(pk__in=ids).exists()
                and set(GalleryStorageDeletion.objects.filter(
                    photographer_id=profile.pk, gallery_id__in=ids,
                ).values_list("gallery_id", flat=True)) == set(ids)):
            messages.success(request, "Selected galleries were already deleted.")
            return redirect("photographer_workspace:all_galleries")
        raise PermissionDenied
    from .route_permissions import require_dispatch_action
    if request.studio_access.membership is not None and action in {"delete":"delete","archive":"update","publish":"update","unpublish":"update","status":"update","duplicate":"create"}:
        require_dispatch_action(request.studio_access, "galleries", action, {"delete":"delete","archive":"update","publish":"update","unpublish":"update","status":"update","duplicate":"create"})
    if not ids:
        messages.error(request, "Select at least one gallery.")
    elif action == "delete":
        with transaction.atomic():
            galleries = list(records.select_for_update(of=("self",)).order_by("pk").prefetch_related("photos"))
            if len(galleries) != len(set(ids)):
                raise PermissionDenied
            count = len(galleries)
            require_legacy_selection(galleries)
            enqueue_gallery_storage_cleanup(galleries)
            Gallery.objects.filter(pk__in=[gallery.pk for gallery in galleries]).delete()
        messages.success(request, f"Deleted {count} {'gallery' if count == 1 else 'galleries'}.")
    elif action == "archive":
        now = timezone.now()
        for gallery in records:
            gallery.previous_status = gallery.status
            gallery.status = Gallery.Status.ARCHIVED
            gallery.archived_at = now
            gallery.archived_by = request.user
            gallery.archive_reason = Gallery.ArchiveReason.OTHER
            gallery.visibility = Gallery.Visibility.PRIVATE
            gallery.save()
            log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_ARCHIVED,
                                 description="Gallery archived from the gallery list.", actor=request.user)
        messages.success(request, "Selected galleries archived.")
    elif action == "publish":
        with transaction.atomic():
            for gallery in records.select_for_update(of=("self",)):
                gallery.status = Gallery.Status.PUBLISHED
                gallery.published_at = timezone.now()
                gallery.save(update_fields=["status", "published_at", "updated_at"])
        messages.success(request, "Selected galleries published.")
    elif action == "unpublish":
        with transaction.atomic():
            for gallery in records.active().filter(status=Gallery.Status.PUBLISHED).select_for_update(of=("self",)):
                gallery.status = Gallery.Status.DRAFT
                gallery.published_at = None
                gallery.save(update_fields=["status", "published_at", "updated_at"])
        messages.success(request, "Selected published galleries moved to draft.")
    elif action == "status" and request.POST.get("status") in Gallery.Status.values:
        with transaction.atomic():
            for gallery in records.select_for_update(of=("self",)):
                gallery.status = request.POST["status"]
                gallery.save(update_fields=["status", "updated_at"])
        messages.success(request, "Gallery status updated.")
    elif action == "duplicate" and len(ids) == 1:
        with transaction.atomic():
            PhotographerProfile.objects.select_for_update().get(pk=profile.pk)
            original = records.get()
            name = f"{original.name[:195]} Copy"
            duplicate = Gallery.objects.create(
                photographer=profile, name=name, slug=_unique_gallery_slug(profile, name),
                description=original.description, event_date=original.event_date,
                design_template=original.design_template, cover_height=original.cover_height,
                cover_fit=original.cover_fit, story_title=original.story_title,
                story_description=original.story_description, story_quote=original.story_quote,
            )
            if request.studio_access.scope("galleries") == "assigned":
                duplicate.assigned_members.add(request.studio_access.membership)
        messages.success(request, "Gallery duplicated as an empty private draft.")
    else:
        messages.error(request, "Choose a valid gallery action.")
    return redirect("photographer_workspace:all_galleries")



MAX_IMAGE_PIXELS = int(os.getenv("MAX_GALLERY_IMAGE_PIXELS", "100000000"))


def _validate_image_bytes(content, expected_content_type):
    """Verify decoded image bytes and require the detected format to match declared MIME."""
    expected_formats = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
    expected_format = expected_formats.get(expected_content_type)
    if not expected_format:
        return False
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.format != expected_format:
                return False
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                return False
            image.verify()
        return True
    except (DecompressionBombError, UnidentifiedImageError, OSError, ValueError):
        return False


def _validate_image_file(file_obj, expected_content_type, *, expected_size=None):
    """Validate an image from a seekable file/stream without copying it into a bytes object."""
    expected_formats = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
    expected_format = expected_formats.get(expected_content_type)
    if not expected_format:
        return False
    try:
        if expected_size is not None:
            file_obj.seek(0, 2)
            if file_obj.tell() != expected_size:
                return False
            file_obj.seek(0)
        with Image.open(file_obj) as image:
            if image.format != expected_format:
                return False
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                return False
            image.verify()
        return True
    except (DecompressionBombError, UnidentifiedImageError, OSError, ValueError):
        return False


def _json_body(request):
    try:
        return json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _multipart_session(request, upload_uuid, *, lock=False):
    sessions = GalleryMultipartUpload.objects.select_related("gallery").filter(
        gallery__in=_accessible_galleries(request)
    )
    if lock:
        sessions = sessions.select_for_update(of=("self",))
    session = get_object_or_404(
        sessions,
        pk=upload_uuid,
        photographer=request.studio,
    )
    from apps.galleries.object_keys import validate_gallery_record_key
    validate_gallery_record_key(session.object_key, photographer_id=session.photographer_id, gallery_id=session.gallery_id)
    return session


@photographer_workspace_required
@require_POST
@transaction.atomic
def gallery_multipart_initiate(request):
    data = _json_body(request)
    if not isinstance(data, dict):
        return JsonResponse({"error": "Invalid JSON body."}, status=400)
    gallery = get_object_or_404(_accessible_galleries(request), pk=data.get("gallery"))
    name = str(data.get("name") or "")[:255]
    content_type = str(data.get("content_type") or "")
    try:
        size = int(data.get("size"))
    except (TypeError, ValueError):
        size = 0
    if not name or content_type not in ALLOWED_CONTENT_TYPES or size <= 0 or size > settings.MAX_GALLERY_UPLOAD_BYTES:
        return JsonResponse({"error": "Use a JPG, PNG, or WebP image within the configured upload limit."}, status=400)
    quota = storage_quota(request.studio, lock=True)
    if not quota.permits(size):
        return JsonResponse({"error": "Not enough storage to upload this file."}, status=400)
    key = multipart_object_key(
        photographer_id=request.studio.pk, gallery_id=gallery.pk,
        original_name=name, content_type=content_type,
    )
    try:
        upload_id = initiate_multipart(key=key, content_type=content_type)
    except Exception:
        return JsonResponse({"error": "Could not start direct upload."}, status=502)
    try:
        with transaction.atomic():
            session = GalleryMultipartUpload.objects.create(
                gallery=gallery, photographer=request.studio, object_key=key, upload_id=upload_id,
                original_name=name, content_type=content_type, file_size=size,
            )
    except Exception:
        # B2 accepted the multipart upload but Django could not persist its
        # recovery record. Abort immediately so the provider cannot retain an
        # untracked multipart upload.
        try:
            abort_multipart(key=key, upload_id=upload_id)
        except Exception:
            pass
        return JsonResponse({"error": "Could not persist direct upload state."}, status=500)
    return JsonResponse({
        "upload": str(session.pk), "part_size": settings.B2_MULTIPART_MIN_PART_BYTES,
        "max_parts": settings.B2_MULTIPART_MAX_PARTS,
    }, status=201)


@photographer_workspace_required
@require_POST
@transaction.atomic
def gallery_multipart_resume(request, upload_uuid):
    session = _multipart_session(request, upload_uuid, lock=True)
    if session.completed_at or session.aborted_at:
        return JsonResponse({"error": "Upload is no longer active."}, status=409)
    try:
        parts = list_multipart_parts(key=session.object_key, upload_id=session.upload_id)
    except Exception:
        return JsonResponse({"error": "Could not inspect direct upload."}, status=502)
    session.last_activity_at = timezone.now()
    session.save(update_fields=["last_activity_at"])
    return JsonResponse({
        "upload": str(session.pk),
        "gallery": session.gallery_id,
        "name": session.original_name,
        "content_type": session.content_type,
        "size": session.file_size,
        "part_size": settings.B2_MULTIPART_MIN_PART_BYTES,
        "max_parts": settings.B2_MULTIPART_MAX_PARTS,
        "parts": parts,
    })


@photographer_workspace_required
@require_POST
@transaction.atomic
def gallery_multipart_sign_part(request, upload_uuid):
    session = _multipart_session(request, upload_uuid, lock=True)
    if session.completed_at:
        photo = GalleryPhoto.objects.filter(multipart_upload=session).first()
        if photo:
            return JsonResponse({"photo": {"id": photo.pk, "name": photo.original_name, "size": photo.file_size, "status": photo.status}, "idempotent": True}, status=200)
        return JsonResponse({"error": "Upload completion state is inconsistent."}, status=409)
    if session.aborted_at:
        return JsonResponse({"error": "Upload is no longer active."}, status=409)
    data = _json_body(request)
    try:
        part_number = int((data or {}).get("part_number"))
    except (TypeError, ValueError):
        part_number = 0
    if not 1 <= part_number <= settings.B2_MULTIPART_MAX_PARTS:
        return JsonResponse({"error": "Invalid part number."}, status=400)
    try:
        url = sign_part(key=session.object_key, upload_id=session.upload_id, part_number=part_number)
    except Exception:
        return JsonResponse({"error": "Could not authorize upload part."}, status=502)
    session.last_activity_at = timezone.now()
    session.save(update_fields=["last_activity_at"])
    return JsonResponse({"part_number": part_number, "url": url})


@photographer_workspace_required
@require_POST
@transaction.atomic
def gallery_multipart_complete(request, upload_uuid):
    session = _multipart_session(request, upload_uuid, lock=True)
    if session.completed_at:
        photo = GalleryPhoto.objects.filter(multipart_upload=session).first()
        if photo:
            return JsonResponse({"photo": {"id": photo.pk, "name": photo.original_name, "size": photo.file_size, "status": photo.status}, "idempotent": True}, status=200)
        return JsonResponse({"error": "Upload completion state is inconsistent."}, status=409)
    if session.aborted_at:
        return JsonResponse({"error": "Upload is no longer active."}, status=409)
    data = _json_body(request)
    parts = (data or {}).get("parts")
    if not isinstance(parts, list) or not parts:
        return JsonResponse({"error": "Completed parts are required."}, status=400)
    normalized = []
    try:
        for item in parts:
            normalized.append({"PartNumber": int(item["part_number"]), "ETag": str(item["etag"])})
    except (KeyError, TypeError, ValueError):
        return JsonResponse({"error": "Invalid completed parts."}, status=400)
    numbers = [item["PartNumber"] for item in normalized]
    if numbers != sorted(set(numbers)) or numbers[0] != 1 or numbers[-1] > settings.B2_MULTIPART_MAX_PARTS:
        return JsonResponse({"error": "Parts must be unique and ordered from part 1."}, status=400)
    try:
        complete_multipart(key=session.object_key, upload_id=session.upload_id, parts=normalized)
    except Exception:
        return JsonResponse({"error": "Could not complete direct upload."}, status=502)
    try:
        object_stream = get_multipart_object_stream(key=session.object_key)
        try:
            valid_image = _validate_image_file(object_stream, session.content_type, expected_size=session.file_size)
        finally:
            object_stream.close()
    except Exception:
        try:
            delete_multipart_object(key=session.object_key)
        except Exception:
            pass
        session.aborted_at = timezone.now()
        session.save(update_fields=["aborted_at"])
        return JsonResponse({"error": "Could not validate the uploaded image."}, status=502)
    if not valid_image:
        try:
            delete_multipart_object(key=session.object_key)
        except Exception:
            pass
        session.aborted_at = timezone.now()
        session.save(update_fields=["aborted_at"])
        return JsonResponse({"error": "The uploaded file is not a valid image."}, status=400)
    expected_prefix = (
        f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/galleries/"
        f"{request.studio.pk}/{session.gallery_id}/originals/"
    )
    object_name = session.object_key[len(expected_prefix):] if session.object_key.startswith(expected_prefix) else ""
    if (
        not object_name
        or "/" in object_name
        or "\\\\" in object_name
        or object_name in {".", ".."}
        or not object_name.endswith(ALLOWED_CONTENT_TYPES[session.content_type])
    ):
        try:
            delete_multipart_object(key=session.object_key)
        except Exception:
            pass
        session.aborted_at = timezone.now()
        session.save(update_fields=["aborted_at"])
        return JsonResponse({"error": "Invalid object key."}, status=400)
    relative_name = session.object_key[len(f"private/{settings.GALLERY_STORAGE_ENVIRONMENT}/"): ]
    with transaction.atomic():
        # The upload has been locked since before the provider call. Retain
        # the idempotent state check before persisting photo and accounting.
        locked_session = GalleryMultipartUpload.objects.select_for_update().get(pk=session.pk)
        if locked_session.completed_at:
            photo = GalleryPhoto.objects.filter(multipart_upload=locked_session).first()
            if photo:
                return JsonResponse({"photo": {"id": photo.pk, "name": photo.original_name, "size": photo.file_size, "status": photo.status}, "idempotent": True}, status=200)
            return JsonResponse({"error": "Upload completion state is inconsistent."}, status=409)
        if locked_session.aborted_at:
            return JsonResponse({"error": "Upload is no longer active."}, status=409)
        photo = GalleryPhoto.objects.create(
            gallery=locked_session.gallery, photographer=request.studio, multipart_upload=locked_session, file=relative_name,
            original_name=locked_session.original_name, file_size=locked_session.file_size,
            status=GalleryPhoto.Status.COMPLETED,
        )
        schedule_face_indexing(photo.pk)
        Gallery.objects.filter(pk=locked_session.gallery_id).update(
            image_count=F("image_count") + 1, storage_used=F("storage_used") + locked_session.file_size
        )
        locked_session.completed_at = timezone.now()
        locked_session.save(update_fields=["completed_at"])
        from apps.internal_ops.iw14_events import capture_creation
        capture_creation("gallery.upload_finalized", source_id=photo.pk, workspace_id=request.studio.pk)
        log_gallery_activity(
            gallery=locked_session.gallery, event_type=GalleryActivity.EventType.PHOTOS_UPLOADED,
            description="1 photo uploaded successfully via direct multipart upload.",
            actor=request.user, metadata={"count": 1, "files": [locked_session.original_name]},
        )
    return JsonResponse({"photo": {"id": photo.pk, "name": photo.original_name, "size": photo.file_size, "status": photo.status}}, status=201)


@photographer_workspace_required
@require_POST
@transaction.atomic
def gallery_multipart_abort(request, upload_uuid):
    session = _multipart_session(request, upload_uuid, lock=True)
    if session.completed_at:
        return JsonResponse({"error": "Completed uploads cannot be aborted."}, status=409)
    if not session.aborted_at:
        try:
            abort_multipart(key=session.object_key, upload_id=session.upload_id)
        except Exception:
            return JsonResponse({"error": "Could not abort direct upload."}, status=502)
        session.aborted_at = timezone.now()
        session.save(update_fields=["aborted_at"])
    return JsonResponse({"aborted": True})


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def gallery_upload_queue(request):
    profile = request.studio
    galleries = _accessible_galleries(request).select_related("client")
    if request.method == "POST":
        with transaction.atomic():
            gallery = get_object_or_404(galleries, pk=request.POST.get("gallery"))
            files = request.FILES.getlist("files")
            if not files:
                return JsonResponse({"error": "Choose at least one image."}, status=400)
            created, errors = [], []
            allowed = set(ALLOWED_CONTENT_TYPES)
            max_size = settings.MAX_GALLERY_UPLOAD_BYTES
            storage_remaining = storage_quota(profile, lock=True).remaining
            for upload in files:
                if upload.content_type not in allowed or upload.size > max_size:
                    errors.append({"name": upload.name, "error": "Use a JPG, PNG, or WebP image within the configured upload limit."})
                    continue
                if storage_remaining is not None and upload.size > storage_remaining:
                    errors.append({"name": upload.name, "error": "Not enough storage to upload these files."})
                    continue
                try:
                    valid_image = _validate_image_file(upload, upload.content_type, expected_size=upload.size)
                    upload.seek(0)
                except OSError:
                    valid_image = False
                if not valid_image:
                    errors.append({"name": upload.name, "error": "The file is not a valid image."})
                    continue
                photo = GalleryPhoto(gallery=gallery, photographer=profile, file=upload, original_name=upload.name[:255], file_size=upload.size, status=GalleryPhoto.Status.COMPLETED)
                try:
                    with transaction.atomic():
                        photo.full_clean()
                        photo.save()
                        from apps.internal_ops.iw14_events import capture_creation
                        capture_creation("gallery.upload_finalized", source_id=photo.pk, workspace_id=profile.pk)
                except Exception:
                    errors.append({"name": upload.name, "error": "The image could not be validated."})
                    continue
                schedule_face_indexing(photo.pk)
                created.append({"id": photo.pk, "name": photo.original_name, "size": photo.file_size, "status": photo.status})
                if storage_remaining is not None:
                    storage_remaining -= upload.size
            if created:
                Gallery.objects.filter(pk=gallery.pk).update(image_count=F("image_count") + len(created), storage_used=F("storage_used") + sum(item["size"] for item in created))
                log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PHOTOS_UPLOADED,
                                     description=f"{len(created)} photo{'s' if len(created) != 1 else ''} uploaded successfully.", actor=request.user,
                                     metadata={"count": len(created), "files": [item["name"] for item in created[:10]]})
            return JsonResponse({"uploads": created, "errors": errors}, status=201 if created else 400)
    upload_records = _accessible_photos(request)
    visible_upload_records = upload_records.filter(upload_queue_dismissed=False)
    counts = {status: visible_upload_records.filter(status=status).count() for status in GalleryPhoto.Status.values}
    uploads = visible_upload_records.select_related("gallery")[:100]
    quota = storage_quota(profile)
    storage_used = quota.used + quota.reserved
    storage_state = _storage_state(profile, storage_used)
    storage_percent = storage_state["percent"]
    selected_gallery = galleries.filter(pk=request.GET.get("gallery")).first() if request.GET.get("gallery") else None
    context = _dashboard_context(request, "gallery_upload_queue", "Upload Queue")
    context.update({"local_gallery_upload": settings.GALLERY_STORAGE_BACKEND == "local",
                    "gallery_choices": galleries, "uploads": uploads, "upload_counts": counts,
                    "selected_gallery": selected_gallery,
                    "max_upload_bytes": settings.MAX_GALLERY_UPLOAD_BYTES,
                    "max_upload_mb": settings.MAX_GALLERY_UPLOAD_BYTES / 1024**2,
                    "storage": {"used": _format_storage(quota.used),
                                "reserved": _format_storage(quota.reserved),
                                "committed": _format_storage(storage_used),
                                "available": storage_state["available_label"],
                                "available_bytes": storage_state["available_bytes"],
                                "limit": storage_state["limit_label"],
                                "percent": storage_percent}})
    return render(request, "photographer_workspace/galleries/upload_queue.html", context)


@photographer_workspace_required
@require_POST
def gallery_upload_queue_clear_completed(request):
    updated = _accessible_photos(request).filter(
        status=GalleryPhoto.Status.COMPLETED,
        upload_queue_dismissed=False,
    ).update(upload_queue_dismissed=True)
    return JsonResponse({"ok": True, "dismissed": updated})

@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def gallery_workspace(request, pk):
    gallery = get_object_or_404(
        _accessible_galleries(request).select_related("client"), pk=pk
    )
    from .assignment_events import member_allowed
    can_assign_gallery = (request.studio_access.membership is None or (
        request.studio_access.scope("galleries") == "all"
        and request.studio_access.allows("assignments")
        and request.studio_access.allows_view("galleries")
        and request.studio_access.allows_action("galleries.update")))
    if request.method == "POST" and request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "galleries", request.POST.get("action"), {
            "save_team_assignments": "update", "publish_gallery": "update", "save_store": "update",
            "configure_catalog": "update", "save_print_access": "update", "add_discount": "create", "toggle_store": "update", "save_settings": "update",
            "archive_gallery": "update", "duplicate_gallery": "create", "delete_gallery": "delete",
            "save_access": "update", "save_sharing": "update", "invite": "create", "resend": "update", "disable": "update", "remove": "delete"})
    if request.method == "POST" and request.POST.get("action") == "save_team_assignments":
        if not can_assign_gallery:
            raise PermissionDenied
        raw = request.POST.getlist("assigned_members")
        try:
            ids = {int(value) for value in raw}
            if any(not 0 < value <= 9223372036854775807 for value in ids):
                raise ValueError
        except (TypeError, ValueError):
            return HttpResponseBadRequest("Choose active team members.")
        with transaction.atomic():
            PhotographerProfile.objects.select_for_update().get(pk=request.studio.pk)
            gallery = get_object_or_404(_accessible_galleries(request).select_for_update(), pk=pk)
            candidates = StudioMembership.objects.filter(studio=request.studio, pk__in=ids,
                status=StudioMembership.Status.ACTIVE).select_related("user", "studio")
            allowed = {member.pk for member in candidates if member_allowed(member, gallery)}
            if allowed != ids:
                return HttpResponseBadRequest("Choose active team members with gallery access.")
            gallery.assigned_members.set(ids)
        messages.success(request, "Gallery assignments updated.")
        return redirect("photographer_workspace:gallery_workspace", pk=gallery.pk)
    can_view_commerce = request.studio_access.allows_view("financials")
    commerce_actions = {"save_store": "update", "configure_catalog": "update", "save_print_access": "update", "add_discount": "create", "toggle_store": "update"}
    if request.method == "POST" and request.POST.get("action") in commerce_actions:
        if not can_view_commerce or not request.studio_access.allows_action("financials." + commerce_actions[request.POST["action"]]):
            raise PermissionDenied
    tab = request.GET.get("tab", "overview")
    if tab == "store" and not can_view_commerce:
        raise PermissionDenied
    tabs = ("overview", "photos", "albums", "ai-tools", "client-access", "store", "downloads", "activity", "settings")
    if tab not in tabs:
        tab = "overview"
    if request.method == "GET" and tab == "overview" and request.GET.get("detail") == "delivery-activity":
        from django.utils.formats import date_format

        events = _accessible_gallery_activity(request).filter(gallery=gallery)
        if not can_view_commerce:
            events = events.exclude(event_type__in=("store_order_created", "payment_changed"))
        recent = events.only("event_type", "created_at").order_by("-created_at", "-pk")[:3]
        response = JsonResponse({
            "downloads": GallerySettings.objects.filter(gallery=gallery).values_list("allow_downloads", flat=True).first(),
            "activity": [
                {"label": event.get_event_type_display(),
                 "date": date_format(timezone.localtime(event.created_at), "M j, Y · g:i A")}
                for event in recent
            ],
        })
        response["Cache-Control"] = "private, no-store"
        return response
    context = _dashboard_context(request, "all_galleries", gallery.name)
    if tab == "client-access" and request.GET.get("section") == "sharing":
        from apps.social_previews.preferences import sharing_settings
        return sharing_settings(request, gallery, context, _accessible_galleries(request))
    if can_assign_gallery and tab == "overview":
        members = StudioMembership.objects.filter(studio=request.studio, status=StudioMembership.Status.ACTIVE,
            user__isnull=False).select_related("user", "studio")
        assigned_ids = set(gallery.assigned_members.values_list("pk", flat=True))
        context["gallery_team_choices"] = [{"id": member.pk, "name": member.user.display_name,
            "selected": member.pk in assigned_ids} for member in members if member_allowed(member, gallery)]
        context["can_assign_gallery"] = True
    from .tenant_integrity import consistent
    # A read never initializes persistent configuration. Save only the object
    # explicitly selected by an authorized mutation branch below.
    # Keep mutation prerequisites exactly as before. For GET, construct only
    # the forms/configuration consumed by the active tab.
    is_post = request.method == "POST"
    if is_post or tab == "client-access":
        permissions = GalleryPermission.objects.filter(gallery=gallery).first() or GalleryPermission(gallery=gallery)
    if is_post or tab == "settings":
        settings = GallerySettings.objects.filter(gallery=gallery).first() or GallerySettings(gallery=gallery, gallery_url=gallery.slug)
    if is_post or tab == "store":
        store = consistent(GalleryStore.objects.filter(gallery=gallery, photographer=request.studio)).first() if can_view_commerce else None
        if store is None:
            store = GalleryStore(gallery=gallery, photographer=request.studio, name=f"{gallery.name} Store")
        store_form = StoreSettingsForm(request.POST if is_post and request.POST.get("action") == "save_store" else None,
                                      instance=store, prefix="store")
        discount_form = DiscountCodeForm(request.POST if is_post and request.POST.get("action") == "add_discount" else None,
                                         prefix="discount")
    if is_post or tab == "settings":
        settings_form = GallerySettingsForm(request.POST or None, request.FILES or None, instance=settings,
                                            photographer=request.studio, prefix="settings")
        general_form = GalleryForm(request.POST or None, request.FILES or None, instance=gallery,
                                   photographer=request.studio, access=request.studio_access, prefix="general")
        general_form.fields["status"].choices = [(value, label) for value, label in Gallery.Status.choices
                                                   if value in {Gallery.Status.DRAFT, Gallery.Status.PUBLISHED, Gallery.Status.ARCHIVED}]
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "publish_gallery":
            if gallery.status in {Gallery.Status.ARCHIVED, Gallery.Status.EXPIRED}:
                messages.error(request, "Restore this gallery before publishing it.")
            else:
                was_published = gallery.status == Gallery.Status.PUBLISHED
                gallery.status = Gallery.Status.PUBLISHED
                if not gallery.published_at:
                    gallery.published_at = timezone.now()
                gallery.save(update_fields=["status", "published_at", "updated_at"])
                if not was_published:
                    log_gallery_activity(
                        gallery=gallery,
                        event_type=GalleryActivity.EventType.GALLERY_PUBLISHED,
                        title="Gallery published",
                        description="Gallery published from its workspace.",
                        actor=request.user,
                    )
                messages.success(request, "Gallery published and ready for client access. Saved invitations are not sent automatically; send them from Client Access.")
            return redirect("photographer_workspace:gallery_workspace", pk=gallery.pk)
        if action == "configure_catalog":
            from apps.galleries.gallery_commerce import save_catalog
            if not request.studio_access.allows_action("galleries.update"):
                raise PermissionDenied
            try:
                with transaction.atomic():
                    operation = save_catalog(gallery, request.studio, request.studio_access, request.POST)
                    notice = {"draft": "Catalog draft saved.", "publish": "Print catalog published.",
                              "pause": "Print catalog paused."}[operation]
                    log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.GALLERY_UPDATED,
                                         description=notice, actor=request.user)
                messages.success(request, notice)
            except ValidationError as error:
                messages.error(request, " ".join(error.messages))
            return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=store")
        if action == "save_print_access":
            values = request.POST.getlist("purchase_prints")
            if values not in (["0"], ["1"]):
                return HttpResponseBadRequest("Choose a print purchase permission.")
            enabled = values == ["1"]
            with transaction.atomic():
                policy, _ = GalleryPermission.objects.update_or_create(
                    gallery=gallery, defaults={"purchase_prints": enabled},
                )
                log_gallery_activity(
                    gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
                    description="Print purchase permission updated.", actor=request.user,
                    related_object=policy, metadata={"new_value": {"purchase_prints": enabled}},
                )
            messages.success(request, "Print purchase permission saved.")
            return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=store#store-print-access")
        if action in {"toggle_store", "save_store"} and (store.draft_catalog or store.published_catalog):
            return HttpResponseBadRequest("Use the catalog controls to update this store.")
        if action == "save_store":
            if store_form.is_valid():
                configured = store_form.save(commit=False); configured.photographer = request.studio; configured.gallery = gallery
                configured.full_clean(); configured.save(); messages.success(request, "Store settings saved.")
            else: messages.error(request, "Review the highlighted store settings.")
            tab = "store"
        elif action == "add_discount":
            if discount_form.is_valid():
                discount = discount_form.save(commit=False); discount.photographer = request.studio; discount.gallery = gallery
                discount.full_clean(); discount.save(); messages.success(request, "Discount code created.")
            else: messages.error(request, "Review the discount code details.")
            tab = "store"
        elif action == "toggle_store":
            store.enabled = not store.enabled
            store.full_clean()
            if store.pk:
                store.save(update_fields=["enabled", "updated_at"])
            else:
                store.save()
            messages.success(request, f"Store {'enabled' if store.enabled else 'disabled'}.")
            return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=store")
        elif action == "save_settings":
            if general_form.is_valid() and settings_form.is_valid():
                with transaction.atomic():
                    updated_gallery = general_form.save(commit=False)
                    updated_gallery.slug = _unique_gallery_slug(request.studio, updated_gallery.name, gallery.pk)
                    if updated_gallery.status == Gallery.Status.PUBLISHED and not updated_gallery.published_at:
                        updated_gallery.published_at = timezone.now()
                    updated_gallery.full_clean()
                    updated_gallery.save()
                    updated_settings = settings_form.save(commit=False)
                    updated_settings.gallery = updated_gallery
                    updated_settings.full_clean()
                    updated_settings.save()
                messages.success(request, "Gallery settings saved.")
                return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=settings")
            tab = "settings"
            messages.error(request, "Review the highlighted settings and try again.")
        elif action in {"archive_gallery", "duplicate_gallery", "delete_gallery"}:
            if action == "delete_gallery":
                with transaction.atomic():
                    gallery = get_object_or_404(_accessible_galleries(request).select_for_update(of=("self",)), pk=gallery.pk)
                    require_legacy_selection([gallery])
                    enqueue_gallery_storage_cleanup([gallery])
                    gallery.delete()
                messages.success(request, "Gallery permanently deleted.")
                return redirect("photographer_workspace:all_galleries")
            if action == "archive_gallery":
                gallery.status = Gallery.Status.ARCHIVED
                gallery.save(update_fields=["status", "updated_at"])
                messages.success(request, "Gallery archived.")
            else:
                with transaction.atomic():
                    duplicate = Gallery.objects.get(pk=gallery.pk)
                    duplicate.pk = None
                    duplicate.name = f"{gallery.name} Copy"
                    duplicate.slug = _unique_gallery_slug(request.studio, duplicate.name)
                    duplicate.status = Gallery.Status.DRAFT
                    duplicate.published_at = None
                    duplicate.save()
                    from copy import copy
                    copied_settings = copy(settings)
                    copied_settings.pk = None
                    copied_settings._state.adding = True
                    copied_settings.gallery = duplicate
                    copied_settings.gallery_url = duplicate.slug
                    copied_settings.save()
                messages.success(request, "Gallery duplicated as a draft.")
            return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=settings")
        elif action == "save_access":
            try:
                density = int(request.POST.get("watermark_density", permissions.watermark_density))
            except (ValueError, TypeError):
                return HttpResponseBadRequest("Choose a watermark density from 1 to 5.")
            if not 1 <= density <= 5:
                return HttpResponseBadRequest("Choose a watermark density from 1 to 5.")
            permissions.watermark_density = density
            visibility = request.POST.get("visibility")
            if visibility in Gallery.Visibility.values:
                gallery.visibility = visibility
            expiration = request.POST.get("expiration_date")
            gallery.expires_at = timezone.make_aware(timezone.datetime.fromisoformat(expiration)) if expiration else None
            gallery.save(update_fields=["visibility", "expires_at", "updated_at"])
            boolean_fields = ("view_gallery", "download_images", "download_originals", "favorite_photos", "comment", "share_gallery", "automatic_gallery_lock")
            for field in boolean_fields:
                setattr(permissions, field, field in request.POST)
            if not permissions.download_images:
                permissions.download_originals = False
            watermark = request.POST.get("watermark")
            if watermark in GalleryPermission.Watermark.values:
                permissions.watermark = watermark
            download_expiration = request.POST.get("download_expiration")
            permissions.download_expires_at = timezone.make_aware(timezone.datetime.fromisoformat(download_expiration)) if download_expiration else None
            # Store owns purchase_prints. Never overwrite it from a stale Access page.
            # An unchanged checkbox on an older Client Access page must not undo a sharing edit.
            if request.POST.get("original_share_gallery") == str(int(permissions.share_gallery)):
                boolean_fields = tuple(key for key in boolean_fields if key != "share_gallery")
            access_fields = (*boolean_fields, "watermark", "watermark_density", "download_expires_at")
            permissions, _ = GalleryPermission.objects.update_or_create(
                gallery=gallery, defaults={key: getattr(permissions, key) for key in access_fields},
            )
            log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.PERMISSION_CHANGED,
                                 description="Client access permissions were updated.", actor=request.user,
                                 related_object=permissions, metadata={"new_value": {"visibility": gallery.visibility, "watermark": permissions.watermark, "watermark_density": permissions.watermark_density}})
            messages.success(request, "Client access settings saved.")
        elif action == "invite":
            from apps.galleries.invitation_views import prepare_client_gallery_invitation
            return prepare_client_gallery_invitation(request, gallery.pk)
        elif action in {"resend", "disable", "remove"}:
            invitation = get_object_or_404(gallery.invitations, pk=request.POST.get("invitation_id"))
            if action == "remove":
                invitation.delete()
                messages.success(request, "Invitation removed.")
            elif action == "disable":
                invitation.status = GalleryInvitation.Status.DISABLED
                invitation.save(update_fields=["status"])
                invitation.access_tokens.filter(revoked_at__isnull=True).update(revoked_at=timezone.now())
                messages.success(request, "Client access disabled.")
            else:
                from apps.galleries.invitation_views import resend_client_gallery_invitation
                return resend_client_gallery_invitation(request, gallery.pk, invitation.pk)
        if action not in {"save_settings", "save_store", "add_discount"}:
            return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=client-access")
    # Rendering is server-side and only one tab is visible. Keep the common
    # context small; do not evaluate unrelated paginators or aggregates.
    context.update({"gallery": gallery, "active_tab": tab, "can_view_commerce": can_view_commerce,
                    "stable_gallery_url": request.build_absolute_uri(reverse("galleries:stable_gallery_access", args=[gallery.public_id])),
                    "storage_display": _format_storage(gallery.storage_used),
                    "upload_percent": 100 if gallery.image_count else 0})
    from .gallery_overview import hero_context, overview
    if tab == "overview":
        context["overview"] = overview(request, gallery, context.get("gallery_team_choices", ()))
        context["defer_overview_details"] = True
    else:
        context["overview"] = hero_context(request, gallery)
    if tab == "photos":
        all_photos = consistent(gallery.photos.all())
        photos = all_photos
        query = request.GET.get("q", "").strip()
        if query:
            photos = photos.filter(original_name__icontains=query)
        photos = photos.order_by("original_name", "pk") if request.GET.get("sort") == "name" else photos.order_by("-created_at", "-pk")
        if request.method == "GET" and request.GET.get("selection") == "ids":
            ids = list(photos.values_list("pk", flat=True)[:10001])
            if len(ids) > 10000:
                return JsonResponse({"error": "Select a narrower set of up to 10,000 photos."}, status=400)
            response = JsonResponse({"ids": [str(pk) for pk in ids]})
            response["Cache-Control"] = "private, no-store"
            return response
        # Paginate the base rows before counting interactions. Avoid a join
        # between two independent one-to-many relations for the entire gallery.
        photo_page = Paginator(photos, 60).get_page(request.GET.get("page"))
        photos = list(photo_page.object_list)
        from apps.dashboard.photo_management import prepare_photo_cards
        prepare_photo_cards(gallery, photos)
        retained = request.GET.copy()
        retained.pop("page", None)
        retained.pop("selection", None)
        context.update(photos=photos, photo_page=photo_page, photo_query=retained.urlencode(),
                       photo_total=all_photos.count() if query else photo_page.paginator.count,
                       photo_filter_q=query,
                       albums=consistent(gallery.albums.all()))
    elif tab == "albums":
        # Keep gallery-wide totals independent of the current listing filters.
        base_albums = consistent(gallery.albums.all())
        totals = base_albums.aggregate(
            total=Count("pk"),
            public=Count("pk", filter=Q(visibility=Album.Visibility.PUBLIC)),
            private=Count("pk", filter=Q(visibility=Album.Visibility.CLIENT_ONLY)),
            hidden=Count("pk", filter=Q(visibility=Album.Visibility.HIDDEN)),
        )
        album_q = request.GET.get("q", "").strip()[:200]
        album_visibility = request.GET.get("visibility", "")
        if album_visibility not in Album.Visibility.values:
            album_visibility = ""
        sort_options = {
            "newest": ("-updated_at", "-pk"),
            "oldest": ("updated_at", "pk"),
            "name": ("name", "pk"),
            "order": ("display_order", "pk"),
        }
        album_sort = request.GET.get("sort", "newest")
        if album_sort not in sort_options:
            album_sort = "newest"
        filtered = base_albums
        if album_q:
            filtered = filtered.filter(Q(name__icontains=album_q) | Q(description__icontains=album_q))
        if album_visibility:
            filtered = filtered.filter(visibility=album_visibility)
        # Only sign and render covers for a bounded page of albums. Fallbacks
        # must be completed, tenant-consistent members of the current album.
        safe_photos = consistent(gallery.photos.filter(photographer=request.studio))
        fallback = consistent(AlbumPhoto.objects.filter(
            album_id=OuterRef("pk"), photo_id__in=Subquery(safe_photos.filter(
                status=GalleryPhoto.Status.COMPLETED).exclude(file="").order_by().values("pk")),
        )).order_by("position", "pk").values("photo_id")[:1]
        listing = filtered.select_related("cover_photo__gallery").annotate(
            photo_count=Count("photos", filter=Q(photos__pk__in=Subquery(safe_photos.order_by().values("pk")))),
            fallback_photo_id=Subquery(fallback),
        ).order_by(*sort_options[album_sort])
        album_page = Paginator(listing, 24).get_page(request.GET.get("page"))
        albums = list(album_page.object_list)
        fallback_ids = {a.fallback_photo_id for a in albums if not a.cover_image and not a.cover_photo_id and a.fallback_photo_id}
        fallback_photos = safe_photos.in_bulk(fallback_ids) if fallback_ids else {}
        for album in albums:
            album.card_cover_url = ""
            if album.cover_image:
                album.card_cover_url = album.cover_image.url
            else:
                cover = album.cover_photo if album.cover_photo_id else fallback_photos.get(album.fallback_photo_id)
                if cover is not None:
                    cover.gallery = gallery
                    album.card_cover_url = cover.thumbnail_url
        album_query = urlencode({"tab": "albums", "q": album_q, "visibility": album_visibility, "sort": album_sort})
        context.update(albums=albums, album_page=album_page, album_query=album_query,
                       album_q=album_q, album_visibility=album_visibility, album_sort=album_sort,
                       album_summary=[
            {"label": "Total Albums", "value": totals["total"], "icon": "bi-collection", "kind": "total", "filter": ""},
            {"label": "Public Albums", "value": totals["public"], "icon": "bi-globe2", "kind": "public", "filter": "public"},
            {"label": "Client Only", "value": totals["private"], "icon": "bi-people", "kind": "client", "filter": "client_only"},
            {"label": "Hidden Albums", "value": totals["hidden"], "icon": "bi-eye-slash", "kind": "hidden", "filter": "hidden"},
        ], album_total=totals["total"])
    elif tab == "store":
        safe_orders = consistent(GalleryOrder.objects.filter(store_id=store.pk, gallery=gallery, photographer=request.studio)) if can_view_commerce and store.pk else GalleryOrder.objects.none()
        safe_products = consistent(StoreProduct.objects.filter(store_id=store.pk, gallery=gallery, photographer=request.studio)) if can_view_commerce and store.pk else StoreProduct.objects.none()
        from apps.galleries.gallery_commerce import editor_data, resolve
        from apps.galleries.print_photos import catalog_photos, photo_choices
        if not is_post and request.GET.get("catalog_photos") == "1":
            if not (request.studio_access.allows_action("financials.update")
                    and request.studio_access.allows_action("galleries.update")):
                raise PermissionDenied
            return photo_choices(request, gallery)
        permission = GalleryPermission.objects.filter(gallery=gallery, purchase_prints=True).exists()
        if not is_post and request.GET.get("preview") == "prints":
            plan = store.draft_catalog or store.published_catalog
            if plan and plan["list"] and request.studio_access.membership and request.studio_access.scope("financials") != "all":
                raise PermissionDenied
            if plan:
                store.message = plan["message"]
            response = render(request, "galleries/client_print_store.html", {
                "gallery": gallery, "store": store, "products": resolve(store, plan, preview=True), "studio_preview": True,
                "permissions": GalleryPermission.objects.filter(gallery=gallery).first() or GalleryPermission(gallery=gallery),
                **catalog_photos(request, gallery, plan),
            })
            response["Cache-Control"] = "private, no-store"
            return response
        context.update(editor_data(store, request.studio_access, _accessible_galleries(request), permission))
        context.update(
            can_edit_print_access=request.studio_access.allows_action("financials.update") and request.studio_access.allows_action("galleries.update"),
            print_permission=permission,
            store_expired=bool(store.expires_at and store.expires_at <= timezone.now()),
            gallery_published=gallery.status in (Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED) and not (gallery.expires_at and gallery.expires_at <= timezone.now()),
        )
        paid = Q(payment_status__in=[GalleryOrder.Status.PAID, GalleryOrder.Status.COMPLETED])
        totals = safe_orders.aggregate(
            revenue=Coalesce(Sum("total", filter=paid), Value(Decimal("0.00")), output_field=DecimalField(max_digits=10, decimal_places=2)),
            orders=Count("pk"), paid=Count("pk", filter=paid),
        )
        revenue = totals["revenue"]
        orders_page = Paginator(safe_orders.order_by("-created_at", "-pk"), 5).get_page(request.GET.get("orders_page"))
        context.update(store=store, store_form=store_form, discount_form=discount_form,
                       orders=orders_page,
                       discounts=consistent(gallery.discount_codes.filter(photographer=request.studio)) if can_view_commerce else gallery.discount_codes.none(),
                       store_summary={"revenue": revenue, "orders": totals["orders"],
                                      "average": revenue / totals["paid"] if totals["paid"] else Decimal("0.00"),
                                      "products": safe_products.filter(active=True).count()})
    elif tab == "client-access":
        invitations = list(gallery.invitations.all())
        context.update({"gallery_permissions": permissions, "invitations": invitations,
                        "unsent_invitation_count": sum(i.status == GalleryInvitation.Status.NOT_SENT for i in invitations),
                        "can_send_invitations": gallery.status in {Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED} and not gallery.deleted_at and not gallery.archived_at,
                        "access_summary": {"invited": sum(i.status != GalleryInvitation.Status.NOT_SENT for i in invitations),
                                           "sessions": sum(i.status == GalleryInvitation.Status.ACTIVE for i in invitations),
                                           "downloads": gallery.download_count, "shares": 0},
                    "permission_groups": [
                        {"title": title, "items": [(field, label, icon, getattr(permissions, field)) for field, label, icon in items]}
                        for title, items in [
                            ("Access & sharing", [("view_gallery", "View gallery", "eye"), ("share_gallery", "Share gallery", "share")]),
                            ("Downloads", [("download_images", "Download photos", "download"), ("download_originals", "Original files", "file-earmark")]),
                            ("Client feedback", [("favorite_photos", "Favorite photos", "heart"), ("comment", "Comments", "chat")]),
                        ]
                    ],
                    "permission_options": [(field, label, getattr(permissions, field)) for field, label in (
                        ("view_gallery", "View Gallery"), ("download_images", "Download Images"),
                        ("download_originals", "Download Originals"), ("favorite_photos", "Favorite Photos"),
                        ("comment", "Comment"), ("share_gallery", "Share Gallery"),
                    )], "watermark_options": GalleryPermission.Watermark.choices,
        })
    elif tab == "settings":
        context.update(general_form=general_form, settings_form=settings_form)
    elif tab == "activity":
        all_activity = _accessible_gallery_activity(request).filter(gallery=gallery)
        activity = all_activity.select_related("actor")
        activity_query, activity_type = request.GET.get("activity_q", "").strip(), request.GET.get("activity_type", "")
        activity_user, activity_source = request.GET.get("activity_user", ""), request.GET.get("activity_source", "")
        activity_start, activity_end = request.GET.get("activity_start", ""), request.GET.get("activity_end", "")
        if activity_query: activity = activity.filter(Q(title__icontains=activity_query) | Q(description__icontains=activity_query) | Q(related_object_type__icontains=activity_query))
        if activity_type in GalleryActivity.EventType.values: activity = activity.filter(event_type=activity_type)
        if activity_user == "system": activity = activity.filter(actor_type=GalleryActivity.ActorType.SYSTEM)
        elif activity_user.isdigit(): activity = activity.filter(actor_id=activity_user)
        if activity_source: activity = activity.filter(related_object_type__iexact=activity_source)
        if activity_start: activity = activity.filter(created_at__date__gte=activity_start)
        if activity_end: activity = activity.filter(created_at__date__lte=activity_end)
        if tab == "activity" and request.GET.get("export") == "csv":
            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = f'attachment; filename="{gallery.slug}-activity.csv"'
            writer = csv.writer(response); writer.writerow(["Date", "Event", "Description", "Actor", "Source", "Related record"])
            for event in activity.iterator(): writer.writerow([event.created_at.isoformat(), event.title, event.description, event.actor.full_name if event.actor else "System", event.actor_type, f"{event.related_object_type} {event.related_object_id}"])
            return response
        activity_page = Paginator(activity, 12).get_page(request.GET.get("activity_page"))
        from .gallery_timeline import activity_timeline
        grouped_activity = activity_timeline(activity_page)
        activity_summary = all_activity.aggregate(
            total=Count("pk"),
            clients=Count("pk", filter=Q(actor_type=GalleryActivity.ActorType.CLIENT)),
            downloads=Count("pk", filter=Q(event_type__in=[GalleryActivity.EventType.PHOTO_DOWNLOADED, GalleryActivity.EventType.GALLERY_DOWNLOADED])),
            store=Count("pk", filter=Q(event_type__in=[GalleryActivity.EventType.STORE_ORDER_CREATED, GalleryActivity.EventType.PAYMENT_CHANGED])),
        )
        context.update(activity_page=activity_page, grouped_activity=grouped_activity,
                       activity_types=GalleryActivity.EventType.choices,
                       activity_actors=all_activity.filter(actor__isnull=False).values("actor_id", "actor__first_name", "actor__last_name", "actor__email").distinct(),
                       activity_sources=all_activity.exclude(related_object_type="").values_list("related_object_type", flat=True).distinct().order_by("related_object_type"),
                       activity_summary=activity_summary,
                       activity_has_filters=any([activity_query, activity_type, activity_user, activity_source, activity_start, activity_end]))
    return render(request, "photographer_workspace/galleries/workspace.html", context)


@photographer_workspace_required
@require_GET
def standard_filterable_design_preview(request):
    """Preview the Standard Filterable client experience with representative demo content."""
    return render(request, "photographer_workspace/galleries/designs/standard_filterable_preview.html")


@photographer_workspace_required
@require_GET
def story_design_preview(request):
    """Preview the Story client experience with representative demo content."""
    return render(
        request,
        "photographer_workspace/galleries/designs/story_preview.html",
    )


@photographer_workspace_required
@require_GET
def masonry_design_preview(request):
    """Preview the Masonry client experience with representative demo content."""
    return render(request, "photographer_workspace/galleries/designs/masonry_preview.html")


@photographer_workspace_required
@require_GET
def cinematic_design_preview(request):
    """Preview the Cinematic client experience with representative demo content."""
    return render(request, "photographer_workspace/galleries/designs/cinematic_preview.html")


@photographer_workspace_required
@require_GET
def gallery_preview(request, pk):
    gallery = get_object_or_404(
        _accessible_galleries(request).active().select_related("client", "photographer"),
        pk=pk,
    )
    # Photographer Preview must use the same presentation resolver and prepared
    # content as client delivery. Access is intentionally simulated here; this
    # route remains private and does not publish the gallery or issue a token.
    from apps.galleries.views import _client_gallery_brand, _client_gallery_template, _prepare_client_gallery_content, _paginate_client_gallery_photos, _client_page_query, _client_thumbnail_refresh, _client_ready_photos

    from .tenant_integrity import consistent
    if request.GET.get("thumbnail_refresh") == "1":
        return _client_thumbnail_refresh(request, gallery)
    photo_page, photos = _paginate_client_gallery_photos(request, gallery)
    albums = list(
        consistent(gallery.albums.all()).exclude(visibility=Album.Visibility.HIDDEN)
        .order_by("display_order", "pk")
    )
    photos, albums = _prepare_client_gallery_content(gallery, photos, albums)
    permissions = GalleryPermission.objects.filter(gallery=gallery).first() or GalleryPermission(gallery=gallery)
    gallery_settings = GallerySettings.objects.filter(gallery=gallery).first() or GallerySettings(
        gallery=gallery, gallery_url=gallery.slug
    )
    store = consistent(GalleryStore.objects.filter(gallery=gallery, enabled=True)).first()
    context = {
        "gallery": gallery,
        "invitation": None,
        "photos": photos,
        "photo_page": photo_page,
        "gallery_photo_total": _client_ready_photos(gallery).count() if _client_page_query(request) else photo_page.paginator.count,
        "photo_query": _client_page_query(request),
        "gallery_filters_enabled": True,
        "albums": albums,
        "permissions": permissions,
        "gallery_settings": gallery_settings,
        "access_token": None,
        "can_favorite": permissions.favorite_photos,
        "can_download": permissions.download_images,
        "can_download_gallery": False,
        "can_download_originals": False,
        "can_comment": permissions.comment,
        "can_purchase_prints": bool(permissions.purchase_prints and store),
        "stable_gallery_url": request.build_absolute_uri(
            reverse("galleries:stable_gallery_access", args=[gallery.public_id])
        ),
        "can_share_gallery": permissions.share_gallery,
        "gallery_brand": _client_gallery_brand(gallery),
        "is_photographer_preview": True,
    }
    return render(request, _client_gallery_template(gallery), context)


@photographer_workspace_required
@require_GET
def gallery_analytics(request, pk):
    profile = request.studio
    gallery = get_object_or_404(_accessible_galleries(request), pk=pk)
    def parsed_date(name):
        try:
            return timezone.datetime.fromisoformat(request.GET.get(name, "")).date()
        except ValueError:
            return None
    period = request.GET.get("period", "custom" if "start" in request.GET or "end" in request.GET else "30")
    start, end = parsed_date("start"), parsed_date("end")
    if period in {"7", "30", "90"}:
        end = timezone.localdate()
        start = end - timedelta(days=int(period) - 1)
    else:
        period = "custom"
    report = gallery_analytics_report(
        gallery=gallery, start=start, end=end,
        compare=request.GET.get("compare") == "1" and request.GET.get("export") != "csv",
        album_id=request.GET.get("album") if request.GET.get("album", "").isdigit() else None,
        device=request.GET.get("device", ""), visitor_type=request.GET.get("visitor_type", "all"),
    )
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{gallery.slug}-analytics.csv"'
        writer = csv.writer(response)
        writer.writerow(["Date", "Gallery views", "Unique visitors", "Downloads", "Favorites"])
        for day in report["days"]:
            writer.writerow([day["date"], day["views"], day["visitors"], day["downloads"], day["favorites"]])
        return response
    context = _dashboard_context(request, "all_galleries", "Gallery Analytics")
    from .gallery_overview import hero_context
    context.update({"active_tab": "analytics", "overview": hero_context(request, gallery),
                    "storage_display": _format_storage(gallery.storage_used),
                    "can_view_commerce": request.studio_access.allows_view("financials")})
    context.update({"period": period, "metrics": list(gallery_metrics(report))})
    context.update({"gallery": gallery, "report": report, "albums": gallery.albums.only("id", "name"),
                    "device_choices": GalleryAnalyticsEvent.Device.choices})
    return render(request, "photographer_workspace/galleries/analytics.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def commerce_library(request):
    from apps.galleries.catalog_library import library_forms, create_entry
    from apps.galleries.models import StudioPriceList, StudioStorePreset, StudioPromotion
    if request.studio_access.membership is not None or not request.studio_access.allows_view("financials"):
        raise PermissionDenied
    forms = library_forms(request.studio, request.POST, request.FILES)
    if request.method == "POST":
        form = forms.get(request.POST.get("kind"))
        if form is None:
            return HttpResponseBadRequest("Unknown library action.")
        if form.is_valid():
            create_entry(form, request.studio)
            messages.success(request, "Added to your studio library.")
            return redirect("photographer_workspace:commerce_library")
    context = _dashboard_context(request, "all_galleries", "Studio commerce library")
    lists = StudioPriceList.objects.filter(photographer=request.studio)
    context.update(library_forms=forms, lists=lists.prefetch_related("prints"),
                   presets=StudioStorePreset.objects.filter(price_list__in=lists),
                   promotions=StudioPromotion.objects.filter(photographer=request.studio))
    return render(request, "photographer_workspace/commerce_library.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def store_product_form(request, gallery_pk, pk=None):
    profile = request.studio
    gallery = get_object_or_404(_accessible_galleries(request), pk=gallery_pk)
    from .tenant_integrity import consistent
    store = consistent(GalleryStore.objects.filter(gallery=gallery, photographer=profile)).first()
    product = get_object_or_404(consistent(StoreProduct.objects.filter(photographer=profile, gallery=gallery, store=store)), pk=pk) if pk else None
    form = StoreProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if store is None:
                store, _ = GalleryStore.objects.get_or_create(gallery=gallery, defaults={"photographer": profile, "name": f"{gallery.name} Store"})
                if store.photographer_id != profile.pk:
                    raise PermissionDenied
            product = form.save(commit=False); product.store=store; product.gallery=gallery; product.photographer=profile; product.full_clean(); product.save()
            product.variants.all().delete()
            ProductVariant.objects.bulk_create([ProductVariant(product=product, name=name.strip(), display_order=i) for i, name in enumerate(form.cleaned_data["variants"].splitlines()) if name.strip()])
        messages.success(request, "Product saved.")
        return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery.pk])}?tab=store")
    context = _dashboard_context(request, "all_galleries", "Edit Product" if product else "Add Product")
    context.update({"gallery":gallery, "product":product, "form":form})
    return render(request, "photographer_workspace/galleries/product_form.html", context)


@photographer_workspace_required
@require_POST
def store_product_action(request, pk):
    if request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "galleries", request.POST.get("action"), {"delete":"delete","toggle":"update","duplicate":"create"})
    from .tenant_integrity import consistent
    action = request.POST.get("action")
    if request.studio_access.membership is not None:
        require_dispatch_action(request.studio_access, "financials", action, {"delete":"delete","toggle":"update","duplicate":"create"})
    product = get_object_or_404(consistent(StoreProduct.objects.filter(photographer=request.studio, gallery__in=_accessible_galleries(request))), pk=pk)
    action = request.POST.get("action")
    if action == "delete": product.delete(); messages.success(request, "Product deleted.")
    elif action == "toggle": product.active=not product.active; product.save(update_fields=["active", "updated_at"])
    elif action == "duplicate":
        variants=list(product.variants.all()); product.pk=None; product.name += " Copy"; product.active=False; product.save()
        ProductVariant.objects.bulk_create([ProductVariant(product=product,name=v.name,price_adjustment=v.price_adjustment,display_order=v.display_order) for v in variants])
    return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[product.gallery_id])}?tab=store")


@photographer_workspace_required
def gallery_order_detail(request, pk):
    from .tenant_integrity import consistent
    from django.db.models import Prefetch
    from apps.galleries.models import GalleryOrderItem
    order = get_object_or_404(consistent(GalleryOrder.objects.filter(photographer=request.studio, gallery__in=_accessible_galleries(request))).select_related("gallery"), pk=pk)
    items = consistent(GalleryOrderItem.objects.filter(order=order)).select_related("variant").prefetch_related(Prefetch("selected_photos", queryset=consistent(GalleryPhoto.objects.filter(gallery_id=order.gallery_id, photographer=request.studio))))
    order.safe_items = list(items)
    context=_dashboard_context(request,"all_galleries",order.order_number); context["order"]=order
    return render(request,"photographer_workspace/galleries/order_detail.html",context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def create_album(request, gallery_pk):
    gallery = get_object_or_404(_accessible_galleries(request), pk=gallery_pk)
    form = AlbumForm(request.POST or None, request.FILES or None, gallery=gallery)
    if request.method == "POST" and form.is_valid():
        album = form.save(commit=False)
        album.gallery = gallery
        album.full_clean()
        album.save()
        log_gallery_activity(gallery=gallery, event_type=GalleryActivity.EventType.ALBUM_CREATED,
                             description=f"The album {album.name} was created.", actor=request.user, related_object=album)
        messages.success(request, "Album created. Add photos when you're ready.")
        return redirect("photographer_workspace:album_workspace", pk=album.pk)
    context = _dashboard_context(request, "all_galleries", "Create Album")
    context.update({"form": form, "gallery": gallery, "form_title": "Create Album", "submit_label": "Create Album"})
    return render(request, "photographer_workspace/galleries/album_form.html", context)


def _album_workspace_cover_url(album):
    if album.cover_image:
        return album.cover_image.url
    if album.cover_photo_id:
        album.cover_photo.gallery = album.gallery
        if settings.GALLERY_STORAGE_BACKEND == "b2":
            return album.cover_photo.thumbnail_url
        return reverse("photographer_workspace:gallery_photo_media", args=[album.cover_photo_id])
    return ""


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def edit_album(request, pk):
    album = get_object_or_404(_accessible_albums(request).select_related("gallery", "cover_photo"), pk=pk)
    drawer = request.GET.get("drawer") == "1"
    form = AlbumForm(request.POST if request.method == "POST" else None,
                     request.FILES if request.method == "POST" else None,
                     instance=album, gallery=album.gallery)
    valid = request.method == "POST" and form.is_valid()
    if valid and Album.objects.filter(gallery_id=album.gallery_id, name=form.cleaned_data["name"]).exclude(pk=album.pk).exists():
        form.add_error("name", "An album with this name already exists in this gallery.")
        valid = False
    if valid:
        form.save()
        log_gallery_activity(gallery=album.gallery, event_type=GalleryActivity.EventType.ALBUM_UPDATED,
                             description=f"The album {album.name} was updated.", actor=request.user, related_object=album)
        if drawer:
            return JsonResponse({"ok": True})
        messages.success(request, "Album updated.")
        return redirect("photographer_workspace:album_workspace", pk=album.pk)
    if drawer and request.method == "POST":
        return JsonResponse({"errors": form.errors.get_json_data()}, status=400)
    cover_url = _album_workspace_cover_url(album)
    if drawer:
        response = render(request, "photographer_workspace/galleries/components/album_details_form.html",
                          {"form": form, "album": album, "current_cover_url": cover_url})
        response["Cache-Control"] = "private, no-store"
        return response
    context = _dashboard_context(request, "all_galleries", "Edit Album")
    context.update({"form": form, "gallery": album.gallery, "album": album, "form_title": "Edit Album", "submit_label": "Save Changes", "current_cover_url": cover_url})
    return render(request, "photographer_workspace/galleries/album_form.html", context)


@photographer_workspace_required
@require_GET
def album_workspace(request, pk):
    album = get_object_or_404(_accessible_albums(request).select_related("gallery", "cover_photo"), pk=pk)
    from .tenant_integrity import consistent
    gallery = album.gallery
    can_manage_album = request.studio_access.allows_action("galleries.update")
    if request.GET.get("picker") == "1":
        if not can_manage_album:
            raise PermissionDenied
        return _album_picker_response(request, album)
    memberships = consistent(album.album_photos.all()).select_related("photo")
    all_memberships = memberships
    query = request.GET.get("q", "").strip()[:200]
    if query:
        memberships = memberships.filter(photo__original_name__icontains=query)
    if request.GET.get("selection") == "ids":
        if not can_manage_album:
            raise PermissionDenied
        ids = list(memberships.order_by("pk").values_list("photo_id", flat=True)[:901])
        if len(ids) > 900:
            response = JsonResponse({"error": "Choose up to 900 photos per operation; narrow your search."}, status=400)
        else:
            response = JsonResponse({"ids": [str(value) for value in ids]})
        response["Cache-Control"] = "private, no-store"
        return response
    ordering = {"newest": "-photo__created_at", "name": "photo__original_name", "order": "position"}
    sort = request.GET.get("sort", "order")
    if sort not in ordering:
        sort = "order"
    memberships = memberships.order_by(ordering[sort], "pk")
    photo_page = Paginator(memberships, 60).get_page(request.GET.get("page"))
    album_total = all_memberships.count() if query else photo_page.paginator.count
    memberships = list(photo_page.object_list)
    from apps.dashboard.photo_management import prepare_photo_cards
    prepare_photo_cards(gallery, [membership.photo for membership in memberships])
    for membership in memberships:
        membership.thumbnail_url = membership.photo.thumbnail_url if settings.GALLERY_STORAGE_BACKEND == "b2" else ""
    other_albums = list(consistent(album.gallery.albums.exclude(pk=album.pk)).annotate(photo_count=Count("photos"))) if can_manage_album else []
    album_header_cover = _album_workspace_cover_url(album)
    retained = urlencode({"q": query, "sort": sort})
    context = _dashboard_context(request, "all_galleries", album.name)
    context.update({"album": album, "gallery": album.gallery, "memberships": memberships, "other_albums": other_albums, "photo_page": photo_page, "photo_query": retained, "album_total": album_total, "album_header_cover": album_header_cover, "album_photo_q": query, "album_photo_sort": sort, "can_manage_album": can_manage_album})
    return render(request, "photographer_workspace/galleries/album_workspace.html", context)


@photographer_workspace_required
@require_POST
def album_action(request, pk):
    album = get_object_or_404(_accessible_albums(request).select_related("gallery"), pk=pk)
    action = request.POST.get("action")
    from .route_permissions import require_dispatch_action
    if request.studio_access.membership is not None and action in {"delete":"delete","duplicate":"create"}:
        require_dispatch_action(request.studio_access, "galleries", action, {"delete":"delete","duplicate":"create"})
    if action == "delete":
        gallery_pk = album.gallery_id
        with transaction.atomic():
            gallery = get_object_or_404(_accessible_galleries(request).select_for_update(of=("self",)), pk=gallery_pk)
            require_legacy_selection([gallery])
            scoped = _accessible_albums(request).filter(pk=pk, gallery=gallery).values("pk")
            album = get_object_or_404(Album.objects.select_for_update().filter(pk__in=scoped), pk=pk)
            album.delete()
        messages.success(request, "Album deleted. Your gallery photos were not removed.")
        return redirect(f"{reverse('photographer_workspace:gallery_workspace', args=[gallery_pk])}?tab=albums")
    if action == "duplicate":
        source_memberships = list(album.album_photos.all())
        original_name = album.name
        album.pk = None
        album.name = f"{original_name} Copy"
        album.cover_image = ""
        album.save()
        AlbumPhoto.objects.bulk_create([AlbumPhoto(album=album, photo_id=item.photo_id, position=item.position) for item in source_memberships])
        messages.success(request, "Album duplicated.")
        return redirect("photographer_workspace:album_workspace", pk=album.pk)
    return JsonResponse({"error": "Unsupported action."}, status=400)


def _album_picker_response(request, album):
    """Only fetch one page of eligible, not-yet-added photos on demand."""
    from django.db.models import Exists
    query = request.GET.get("q", "").strip()[:200]
    photos = _accessible_photos(request).filter(
        gallery_id=album.gallery_id, status=GalleryPhoto.Status.COMPLETED,
    ).exclude(file="").filter(~Exists(AlbumPhoto.objects.filter(
        album_id=album.pk, photo_id=OuterRef("pk"),
    )))
    if query:
        photos = photos.filter(original_name__icontains=query)
    page = Paginator(photos.order_by("original_name", "pk"), 60).get_page(request.GET.get("page"))
    rows = []
    for photo in page.object_list:
        photo.gallery = album.gallery
        url = photo.thumbnail_url if settings.GALLERY_STORAGE_BACKEND == "b2" else reverse(
            "photographer_workspace:gallery_photo_media", args=[photo.pk])
        rows.append({"id": str(photo.pk), "name": photo.original_name, "thumbnail": url})
    response = JsonResponse({"photos": rows, "page": page.number,
        "pages": page.paginator.num_pages, "total": page.paginator.count})
    response["Cache-Control"] = "private, no-store"
    return response


def _add_existing_album_photos(request, album):
    """Add memberships only; never change the source file or other albums."""
    from .route_permissions import require_dispatch_action
    require_dispatch_action(request.studio_access, "galleries", "add", {"add": "update"})
    raw_ids = request.POST.getlist("photo_ids")
    if not raw_ids or len(raw_ids) > 900:
        return JsonResponse({"error": "Choose between 1 and 900 photos."}, status=400)
    try:
        ids = list(dict.fromkeys(int(value) for value in raw_ids))
        if any(not 0 < value <= 9223372036854775807 for value in ids):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return JsonResponse({"error": "Invalid photo selection."}, status=400)
    with transaction.atomic():
        locked = get_object_or_404(Album.objects.filter(gallery_id=album.gallery_id).select_for_update(), pk=album.pk)
        photos = list(_accessible_photos(request).filter(gallery_id=album.gallery_id,
            pk__in=ids, status=GalleryPhoto.Status.COMPLETED).exclude(file="").order_by("pk"))
        if len(photos) != len(ids):
            return JsonResponse({"error": "One or more photos are unavailable."}, status=400)
        existing = set(AlbumPhoto.objects.filter(album=locked, photo_id__in=ids).values_list("photo_id", flat=True))
        new = [photo for photo in photos if photo.pk not in existing]
        if new:
            start = AlbumPhoto.objects.filter(album=locked).aggregate(value=Max("position"))["value"] or 0
            AlbumPhoto.objects.bulk_create([
                AlbumPhoto(album=locked, photo=photo, position=start + index)
                for index, photo in enumerate(new, 1)
            ], ignore_conflicts=True)
            Album.objects.filter(pk=locked.pk).update(updated_at=timezone.now())
    return JsonResponse({"ok": True, "selected": len(ids)})


@photographer_workspace_required
@require_POST
def album_photo_action(request, pk):
    album = get_object_or_404(_accessible_albums(request).select_related("gallery"), pk=pk)
    if request.POST.get("action") == "add":
        return _add_existing_album_photos(request, album)
    action = request.POST.get("action")
    if action not in {"remove", "cover", "move"}:
        return JsonResponse({"error": "Unsupported album action."}, status=400)
    from .route_permissions import require_dispatch_action
    from .tenant_integrity import consistent
    require_dispatch_action(request.studio_access, "galleries", action,
                            {"remove": "update", "cover": "update", "move": "update"})
    raw_ids = request.POST.getlist("photo_ids")
    if not raw_ids or len(raw_ids) > 900:
        return JsonResponse({"error": "Choose between 1 and 900 photos."}, status=400)
    try:
        ids = set(int(value) for value in raw_ids)
        if any(not 0 < value <= 9223372036854775807 for value in ids):
            raise ValueError
        target_id = int(request.POST.get("target_album", "")) if action == "move" else None
        if target_id is not None and (not 0 < target_id <= 9223372036854775807 or target_id == album.pk):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return JsonResponse({"error": "Invalid photo selection or destination album."}, status=400)
    if action == "cover" and len(ids) != 1:
        return JsonResponse({"error": "Select exactly one cover photo."}, status=400)

    with transaction.atomic():
        album_ids = [album.pk] if target_id is None else [album.pk, target_id]
        # Lock both albums in a stable order to serialize opposing moves.
        allowed = _accessible_albums(request).filter(gallery_id=album.gallery_id, pk__in=album_ids)
        locked = {item.pk: item for item in Album.objects.filter(
            pk__in=allowed.values("pk")).order_by("pk").select_for_update()}
        if len(locked) != len(album_ids):
            raise PermissionDenied
        source = locked[album.pk]
        selected = consistent(
            AlbumPhoto.objects.filter(album=source, photo_id__in=ids).filter(
                photo_id__in=_accessible_photos(request).filter(
                    gallery_id=source.gallery_id
                ).values("pk")
            )
        )
        members = list(selected.order_by("position", "pk").values_list("photo_id", flat=True))
        if len(members) != len(ids):
            raise PermissionDenied
        now = timezone.now()
        if action == "cover":
            Album.objects.filter(pk=source.pk).update(cover_photo_id=members[0], updated_at=now)
        else:
            if action == "move":
                target = locked[target_id]
                existing = set(target.album_photos.filter(photo_id__in=ids).values_list("photo_id", flat=True))
                position = target.album_photos.aggregate(value=Max("position"))["value"] or 0
                AlbumPhoto.objects.bulk_create([
                    AlbumPhoto(album=target, photo_id=photo_id, position=position + index)
                    for index, photo_id in enumerate(members, 1) if photo_id not in existing
                ], ignore_conflicts=True)
                Album.objects.filter(pk=target.pk).update(updated_at=now)
            selected.delete()
            updates = {"updated_at": now}
            if source.cover_photo_id in ids:
                updates["cover_photo_id"] = None
            Album.objects.filter(pk=source.pk).update(**updates)

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    messages.success(request, "Album photos updated.")
    return redirect("photographer_workspace:album_workspace", pk=album.pk)



def _photo_comments_response(request, photo):
    comments = GalleryPhotoComment.objects.filter(photo=photo, gallery=photo.gallery).select_related("invitation", "author").annotate(
        like_count=Count("reactions", filter=Q(reactions__value=1)),
        dislike_count=Count("reactions", filter=Q(reactions__value=-1)),
    ).prefetch_related(Prefetch("reactions", queryset=GalleryPhotoCommentReaction.objects.filter(user=request.user), to_attr="viewer_reactions"))
    sort = request.GET.get("sort", "newest")
    if sort not in {"newest", "oldest"}:
        return JsonResponse({"error": "Choose newest or oldest first."}, status=400)
    ordering = ("created_at", "pk") if sort == "oldest" else ("-created_at", "-pk")
    roots = comments.filter(parent__isnull=True).order_by(*ordering).prefetch_related(
        Prefetch("replies", queryset=comments.filter(parent__isnull=False).order_by("created_at", "pk"))
    )
    page = Paginator(roots, 20).get_page(request.GET.get("page"))
    return render(request, "photographer_workspace/galleries/components/photo_comments.html", {
        "photo": photo, "comment_page": page, "comment_sort": sort, "viewer_id": request.user.pk,
        "comment_count": GalleryPhotoComment.objects.filter(photo=photo, gallery=photo.gallery).count(),
    })


@photographer_workspace_required
@require_GET
def gallery_photo_comments(request, pk):
    photo = get_object_or_404(_accessible_photos(request).select_related("gallery"), pk=pk)
    response = _photo_comments_response(request, photo)
    response["Cache-Control"] = "no-store"
    return response


@photographer_workspace_required
@require_POST
def gallery_photo_comment_create(request, pk):
    photo = get_object_or_404(_accessible_photos(request).select_related("gallery"), pk=pk)
    body = (request.POST.get("body") or "").strip()
    if not body or len(body) > 2000:
        return JsonResponse({"error": "Enter a comment between 1 and 2,000 characters."}, status=400)
    GalleryPhotoComment.objects.create(gallery=photo.gallery, photo=photo, author=request.user, body=body)
    return _photo_comments_response(request, photo)


@photographer_workspace_required
@require_POST
def gallery_photo_comment_action(request, pk, comment_pk):
    if request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "galleries", request.POST.get("action"), {"reply":"create","delete":"delete","like":"update","dislike":"update"})
    photo = get_object_or_404(_accessible_photos(request).select_related("gallery"), pk=pk)
    with transaction.atomic():
        # Serialize toggles for this comment; one reaction per user is also enforced in the database.
        comment = get_object_or_404(GalleryPhotoComment.objects.select_for_update(), pk=comment_pk, photo=photo, gallery=photo.gallery)
        action = request.POST.get("action")
        if action == "reply":
            body = (request.POST.get("body") or "").strip()
            if not body or len(body) > 2000:
                return JsonResponse({"error": "Enter a reply between 1 and 2,000 characters."}, status=400)
            parent = comment.parent or comment
            GalleryPhotoComment.objects.create(
                gallery=photo.gallery, photo=photo, invitation=parent.invitation,
                author=request.user, parent=parent, body=body,
            )
        elif action == "delete":
            if comment.author_id != request.user.pk:
                return JsonResponse({"error": "You can only delete your own comments."}, status=403)
            comment.delete()
        elif action in {"like", "dislike"}:
            value = 1 if action == "like" else -1
            reaction = GalleryPhotoCommentReaction.objects.filter(comment=comment, user=request.user).first()
            if reaction and reaction.value == value:
                reaction.delete()
            else:
                GalleryPhotoCommentReaction.objects.update_or_create(comment=comment, user=request.user, defaults={"value": value})
        else:
            return JsonResponse({"error": "Unsupported comment action."}, status=400)
    return _photo_comments_response(request, photo)


@photographer_workspace_required
@require_GET
def gallery_thumbnail_refresh(request, pk):
    """Refresh a bounded batch of signed thumbnail URLs for accessible photos."""
    gallery = get_object_or_404(_accessible_galleries(request), pk=pk)
    raw_ids = request.GET.getlist("id")
    if not raw_ids or len(raw_ids) > 50:
        return JsonResponse({"error": "Provide 1 to 50 photo IDs."}, status=400)
    try:
        ids = {int(value) for value in raw_ids}
        if any(value <= 0 or value > 9223372036854775807 for value in ids):
            raise ValueError
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid photo IDs."}, status=400)
    photos = _accessible_photos(request).filter(
        gallery=gallery, pk__in=ids, status=GalleryPhoto.Status.COMPLETED
    )
    photos = list(photos)
    for photo in photos:
        photo.gallery = gallery
    preview = request.GET.get("variant") == "preview"
    response = JsonResponse({"photos": {
        str(photo.pk): (photo.delivery_url if preview else photo.thumbnail_url) for photo in photos if photo.file
    }})
    response["Cache-Control"] = "private, no-store"
    return response


@photographer_workspace_required
@require_GET
def gallery_card_thumbnail(request, pk):
    """Serve scoped local cards or the SS1 development thumbnail."""
    from apps.galleries.cover_derivatives import cover_media_name
    from apps.galleries.derivatives import derivative_name
    from apps.galleries.storage import gallery_photo_storage
    from django.core.exceptions import SuspiciousFileOperation

    if settings.GALLERY_STORAGE_BACKEND != "local":
        raise Http404
    gallery = get_object_or_404(_accessible_galleries(request).active(), pk=pk)
    from apps.social_previews.ss1_cards import site_workspace, workspace_card
    try:
        photo = None
        if not gallery.cover_image:
            photo = card_photo_candidates(_accessible_photos(request).filter(gallery=gallery)).first()
            if photo is None:
                raise Http404
        if site_workspace():
            return workspace_card(gallery, photo)
        if gallery.cover_image:
            name = derivative_name(cover_media_name(gallery), "thumbnail")
        else:
            name = derivative_name(photo.owned_file_name(), "card")
        stream = gallery_photo_storage().open(name, "rb")
    except (FileNotFoundError, SuspiciousFileOperation, ValueError):
        raise Http404 from None
    response = FileResponse(stream, content_type="image/webp")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@photographer_workspace_required
@require_GET
def gallery_photo_media(request, pk):
    photo = get_object_or_404(_accessible_photos(request), pk=pk)
    content_type = mimetypes.guess_type(photo.original_name)[0] or "application/octet-stream"
    response = FileResponse(photo.open_owned_file("rb"), content_type=content_type)
    response["Content-Disposition"] = f'inline; filename="{photo.original_name.replace(chr(34), "")}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response



@photographer_workspace_required
@require_POST
def gallery_photo_bulk_action(request, pk):
    gallery = get_object_or_404(_accessible_galleries(request), pk=pk)
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid request."}, status=400)

    photo_ids = payload.get("photo_ids") or []
    if not isinstance(photo_ids, list):
        return JsonResponse({"error": "Select one or more photos."}, status=400)
    try:
        photo_ids = list(dict.fromkeys(int(photo_id) for photo_id in photo_ids))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid photo selection."}, status=400)
    if not photo_ids:
        return JsonResponse({"error": "Select one or more photos."}, status=400)

    photos = list(_accessible_photos(request).filter(gallery=gallery, pk__in=photo_ids))
    if len(photos) != len(photo_ids):
        return JsonResponse({"error": "One or more selected photos are unavailable."}, status=400)

    action = payload.get("action")
    from .route_permissions import require_dispatch_action
    if request.studio_access.membership is not None and action in {"delete":"delete","visibility":"update","move":"update","add_to_album":"update"}:
        require_dispatch_action(request.studio_access, "galleries", action, {"delete":"delete","visibility":"update","move":"update","add_to_album":"update"})
    if action == "delete":
        # Lock the authorized parent first (same order as gallery deletion),
        # then recheck the selected photos before decrementing counters.
        with transaction.atomic():
            gallery = get_object_or_404(_accessible_galleries(request).select_for_update(of=("self",)), pk=pk)
            scoped_ids = _accessible_photos(request).filter(gallery=gallery, pk__in=photo_ids).values("pk")
            photos = list(GalleryPhoto.objects.filter(pk__in=scoped_ids).select_for_update().order_by("pk"))
            if len(photos) != len(photo_ids):
                return JsonResponse({"error": "One or more selected photos are unavailable."}, status=400)
            require_legacy_selection([gallery])
            total_size = sum(photo.file_size for photo in photos)
            deleted_ids = [photo.pk for photo in photos]
            deletion_items = [
                {
                    "storage_backend": "b2" if settings.GALLERY_STORAGE_BACKEND == "b2" else "default",
                    "object_key": photo.file.name,
                    "photographer_id": photo.photographer_id,
                    "gallery_id": photo.gallery_id,
                }
                for photo in photos if photo.file
            ]
            require_pending_cleanup(enqueue_storage_deletions(deletion_items))
            delete_studio_photos(gallery, deleted_ids)
            gallery.image_count = max(gallery.image_count - len(deleted_ids), 0)
            gallery.storage_used = max(gallery.storage_used - total_size, 0)
            gallery.save(update_fields=["image_count", "storage_used", "updated_at"])
            dispatch_storage_cleanup_after_commit()
            queue_card_refresh(gallery.pk)
        return JsonResponse({"ok": True, "deleted": deleted_ids})

    if action == "visibility":
        visible = payload.get("visible")
        if not isinstance(visible, bool):
            return JsonResponse({"error": "Choose visible or hidden."}, status=400)
        GalleryPhoto.objects.filter(pk__in=photo_ids).update(is_visible=visible)
        queue_card_refresh(gallery.pk)
        return JsonResponse({"ok": True, "updated": photo_ids, "visible": visible})

    if action == "add_to_album":
        # The library is not a source album. Adding a membership must not
        # delete any existing memberships or duplicate the underlying file.
        try:
            album_id = int(payload.get("album_id"))
            if not 0 < album_id <= 9223372036854775807:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            return JsonResponse({"error": "Choose a valid album."}, status=400)
        with transaction.atomic():
            album = get_object_or_404(Album.objects.filter(gallery=gallery).select_for_update(), pk=album_id)
            existing = set(AlbumPhoto.objects.filter(album=album, photo_id__in=photo_ids).values_list("photo_id", flat=True))
            next_position = (AlbumPhoto.objects.filter(album=album).aggregate(value=Max("position"))["value"] or 0) + 1
            AlbumPhoto.objects.bulk_create([
                AlbumPhoto(album=album, photo=photo, position=next_position + index)
                for index, photo in enumerate(photos) if photo.pk not in existing
            ], ignore_conflicts=True)
        return JsonResponse({"ok": True, "album": album.pk, "photo_ids": photo_ids})

    if action == "move":
        album_id = payload.get("album_id")
        album = get_object_or_404(Album.objects.filter(gallery=gallery), pk=album_id)
        AlbumPhoto.objects.filter(photo_id__in=photo_ids).exclude(album=album).delete()
        existing = set(AlbumPhoto.objects.filter(album=album, photo_id__in=photo_ids).values_list("photo_id", flat=True))
        next_position = (AlbumPhoto.objects.filter(album=album).aggregate(value=Max("position"))["value"] or 0) + 1
        AlbumPhoto.objects.bulk_create([
            AlbumPhoto(album=album, photo=photo, position=next_position + index)
            for index, photo in enumerate(photos) if photo.pk not in existing
        ])
        return JsonResponse({"ok": True, "moved": photo_ids, "album": album.pk})

    return JsonResponse({"error": "Unsupported bulk action."}, status=400)


@photographer_workspace_required
@require_POST
def gallery_photo_bulk_download(request, pk):
    gallery = get_object_or_404(_accessible_galleries(request), pk=pk)
    photo_ids = request.POST.getlist("photo_ids")
    photos = _accessible_photos(request).filter(gallery=gallery, pk__in=photo_ids)
    if photos.count() != len(set(photo_ids)):
        raise PermissionDenied
    if not photos.exists():
        return HttpResponseBadRequest("Select one or more photos.")
    archive = io.BytesIO()
    used_names = set()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for photo in photos:
            base_name = photo.original_name or f"photo-{photo.pk}"
            name, suffix = base_name.rsplit(".", 1) if "." in base_name else (base_name, "")
            candidate, counter = base_name, 2
            while candidate in used_names:
                candidate = f"{name}-{counter}{'.' + suffix if suffix else ''}"
                counter += 1
            used_names.add(candidate)
            with photo.open_owned_file("rb") as source:
                bundle.writestr(candidate, source.read())
    archive.seek(0)
    response = HttpResponse(archive.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{gallery.slug}-photos.zip"'
    return response


@photographer_workspace_required
@require_POST
def gallery_photo_action(request, pk):
    photo = get_object_or_404(_accessible_photos(request).select_related("gallery"), pk=pk)
    action = request.POST.get("action")
    from .route_permissions import require_dispatch_action
    if request.studio_access.membership is not None and action in {"delete":"delete","cover":"update","remove":"update","retry":"update"}:
        require_dispatch_action(request.studio_access, "galleries", action, {"delete":"delete","cover":"update","remove":"update","retry":"update"})
    if action == "delete":
        with transaction.atomic():
            gallery = get_object_or_404(_accessible_galleries(request).select_for_update(of=("self",)), pk=photo.gallery_id)
            scoped_ids = _accessible_photos(request).filter(gallery=gallery, pk=pk).values("pk")
            photo = get_object_or_404(GalleryPhoto.objects.select_for_update().filter(pk__in=scoped_ids), pk=pk)
            require_legacy_selection([gallery])
            deletion_items = [{
                "storage_backend": "b2" if settings.GALLERY_STORAGE_BACKEND == "b2" else "default",
                "object_key": photo.file.name,
                "photographer_id": photo.photographer_id,
                "gallery_id": photo.gallery_id,
            }] if photo.file else []
            require_pending_cleanup(enqueue_storage_deletions(deletion_items))
            gallery.image_count = max(gallery.image_count - 1, 0)
            gallery.storage_used = max(gallery.storage_used - photo.file_size, 0)
            gallery.save(update_fields=["image_count", "storage_used", "updated_at"])
            photo.delete()
            dispatch_storage_cleanup_after_commit()
            queue_card_refresh(gallery.pk)
    elif action == "cover":
        with transaction.atomic():
            gallery = get_object_or_404(_accessible_galleries(request).select_for_update(of=("self",)), pk=photo.gallery_id)
            photo = get_object_or_404(_accessible_photos(request).filter(gallery=gallery), pk=pk)
            GalleryPhoto.objects.filter(gallery=gallery).update(is_cover=False)
            photo.is_cover = True
            photo.save(update_fields=["is_cover", "updated_at"])
            queue_card_refresh(gallery.pk)
    elif action == "remove":
        # Persist only transfer-manager dismissal; preserve GalleryPhoto and B2 original.
        photo.upload_queue_dismissed = True
        photo.save(update_fields=["upload_queue_dismissed", "updated_at"])
    elif action == "retry" and photo.status == GalleryPhoto.Status.FAILED:
        photo.status, photo.error_message = GalleryPhoto.Status.QUEUED, ""
        photo.save(update_fields=["status", "error_message", "updated_at"])
    else:
        return JsonResponse({"error": "Unsupported action."}, status=400)
    return JsonResponse({"ok": True})


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def edit_client(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    client = get_object_or_404(scope_assigned(Client.objects.all(), request.studio_access), pk=pk)
    form = CrmClientForm(
        request.POST or None,
        request.FILES or None,
        instance=client,
        photographer=profile,
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            current = get_object_or_404(
                scope_assigned(Client.objects.select_for_update(), request.studio_access),
                pk=pk,
            )
            locked_form = CrmClientForm(
                request.POST,
                request.FILES or None,
                instance=current,
                photographer=profile,
            )
            if not locked_form.is_valid():
                form = locked_form
            else:
                changed_fields = list(locked_form.changed_data)
                notes = locked_form.cleaned_data.get("notes", "").strip()
                model_fields = set(CrmClientForm._meta.fields)
                changes = {
                    field: {
                        "old": str(locked_form.initial.get(field) or ""),
                        "new": str(locked_form.cleaned_data.get(field) or ""),
                    }
                    for field in changed_fields
                    if field in model_fields or field in {"tags_input", "lead_source", "city", "state_province", "postal_code", "country"}
                }
                updated = locked_form.save(commit=False)
                # Ownership and system-managed relationships always come from the
                # locked row/authenticated workspace, never submitted data.
                updated.photographer = current.photographer
                updated.full_clean()
                if changes:
                    updated.save()
                note_created = False
                if notes and not current.notes.filter(content=notes).exists():
                    create_client_note(client=updated, content=notes, actor=request.user)
                    note_created = True
                    changes["notes"] = {"old": "", "new": notes}
                if changes:
                    labels = [
                        locked_form.fields[field].label or field.replace("_", " ").title()
                        for field in changed_fields
                        if field in locked_form.fields and field != "notes"
                    ]
                    if note_created:
                        labels.append("Notes")
                    ClientActivity.objects.create(
                        photographer=profile,
                        client=updated,
                        actor=request.user,
                        event_type=ClientActivity.EventType.CLIENT_UPDATED,
                        description=f"Client {updated} was updated: {', '.join(labels)}.",
                        metadata={"changes": changes},
                    )
                messages.success(request, "Client updated successfully.")
                return redirect("photographer_workspace:client_detail", pk=updated.pk)
    context = _dashboard_context(request, "clients", "Edit Client")
    context.update({
        "form": form, "form_title": "Edit Client", "is_client_form": True,
        "editing_client": True, "client_record": client,
        "client_detail_url": reverse("photographer_workspace:client_detail", args=[client.pk]),
        "hide_topbar_heading": True,
    })
    return render(request, "photographer_workspace/crm_form.html", context)


CLIENT_DETAIL_TABS = ("overview", "sessions", "galleries", "invoices", "activity")


@photographer_workspace_required
@require_GET
def client_detail(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    client = get_object_or_404(scope_assigned(Client.objects.all(), request.studio_access), pk=pk)
    now, today = timezone.now(), timezone.localdate()
    sessions = scope_assigned(ClientSession.objects.all(), request.studio_access).filter(client=client)
    galleries = scope_assigned(Gallery.objects.all(), request.studio_access).filter(
        client=client, deleted_at__isnull=True
    )
    can_view_financials = request.studio_access.allows_view("financials")
    invoices = ClientInvoice.objects.for_photographer(profile).filter(client=client) if can_view_financials else ClientInvoice.objects.none()
    from apps.clients.financial_ledger import ISSUED, with_balances
    open_invoices = with_balances(invoices.filter(status__in=ISSUED)).filter(balance_due__gt=0)
    outstanding = open_invoices.filter(currency=profile.default_currency).aggregate(
        value=Sum("balance_due"))["value"] or Decimal("0.00")
    upcoming = sessions.filter(starts_at__gte=now).exclude(status=ClientSession.Status.CANCELLED).first()
    overdue = open_invoices.filter(due_date__lt=today)
    soon = sessions.filter(starts_at__gte=now, starts_at__lte=now + timezone.timedelta(days=7)).exclude(status=ClientSession.Status.CANCELLED)
    detail_tabs = tuple(
        tab_name for tab_name in CLIENT_DETAIL_TABS
        if tab_name != "invoices" or can_view_financials
    )
    tab = request.GET.get("tab", "overview")
    if tab not in detail_tabs:
        tab = "overview"
    notes = ClientNote.objects.for_photographer(profile).filter(client=client).select_related("author")
    activities = ClientActivity.objects.for_photographer(profile).filter(client=client).select_related("actor")
    from .tenant_integrity import consistent
    tasks = consistent(client.tasks.filter(photographer=profile)).exclude(status__in=[ClientTask.Status.COMPLETED, ClientTask.Status.CANCELLED])
    galleries_awaiting_delivery = galleries.filter(status=Gallery.Status.READY).count()
    operational_alerts = ([
        {"label": "Overdue invoices", "count": overdue.count(), "icon": "bi-receipt", "urgent": True},
    ] if can_view_financials and overdue.exists() else []) + ([
        {"label": "Sessions in 7 days", "count": soon.count(), "icon": "bi-calendar-event", "urgent": False},
    ] if soon.exists() else []) + ([
        {"label": "Galleries awaiting delivery", "count": galleries_awaiting_delivery, "icon": "bi-images", "urgent": False},
    ] if galleries_awaiting_delivery else [])
    context = _dashboard_context(request, "clients", str(client))
    context.update({
        "client_record": client, "detail_tabs": detail_tabs, "active_tab": tab,
        "sessions": sessions, "galleries": galleries, "invoices": invoices, "upcoming_session": upcoming,
        "outstanding_balance": outstanding, "recent_notes": notes[:5],
        "client_tasks": tasks,
        "activities": activities[:30],
        "can_view_financials": can_view_financials,
        "operational_alerts": operational_alerts,
        "total_sessions": sessions.count(), "total_galleries": galleries.count(),
        "open_invoice_count": open_invoices.count(), "open_task_count": tasks.count(),
        "galleries_awaiting_delivery": galleries_awaiting_delivery,
        "has_relationship_data": sessions.exists() or galleries.exists() or invoices.exists() or tasks.exists(),
        "client_status_variant": {
            Client.Status.ACTIVE: "success", Client.Status.INACTIVE: "warning", Client.Status.ARCHIVED: "neutral",
        }[client.status],
        "edit_client_url": reverse("photographer_workspace:edit_client", args=[client.pk]),
        "client_email_url": f"mailto:{client.email}" if client.email else "",
        "client_phone_url": f"tel:{client.phone}" if client.phone else "",
        "bookings_url": reverse("photographer_workspace:bookings"),
        "create_gallery_url": reverse("photographer_workspace:create_gallery"),
        "create_invoice_url": reverse("photographer_workspace:invoice_create"),
        "hide_topbar_heading": True,
    })
    return render(request, "photographer_workspace/client_detail.html", context)


@photographer_workspace_required
@require_POST
def client_archive_restore(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    action = request.POST.get("action")
    if action not in {"archive", "restore"}:
        return HttpResponseBadRequest("Choose archive or restore.")

    # The client status is the existing retention boundary: related business
    # records remain attached. Locking plus an explicit desired state makes a
    # retried/double-submitted request idempotent rather than toggling it back.
    with transaction.atomic():
        client = get_object_or_404(
            scope_assigned(Client.objects.select_for_update(), request.studio_access),
            pk=pk,
        )
        target_status = Client.Status.ARCHIVED if action == "archive" else Client.Status.ACTIVE
        if client.status == target_status:
            verb = "already archived" if action == "archive" else "already active"
            messages.info(request, f"Client is {verb}.")
            return redirect("photographer_workspace:client_detail", pk=client.pk)

        client.status = target_status
        client.save(update_fields=["status", "updated_at"])
        event = (
            ClientActivity.EventType.CLIENT_ARCHIVED
            if action == "archive"
            else ClientActivity.EventType.CLIENT_RESTORED
        )
        verb = "archived" if action == "archive" else "restored"
        ClientActivity.objects.create(
            photographer=profile,
            client=client,
            actor=request.user,
            event_type=event,
            description=f"Client {client} was {verb}.",
        )
    messages.success(request, f"Client {verb}.")
    return redirect("photographer_workspace:client_detail", pk=client.pk)


@photographer_workspace_required
@require_POST
def add_client_note(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    client = get_object_or_404(scope_assigned(Client.objects.all(), request.studio_access), pk=pk)
    content = request.POST.get("content", "").strip()
    if not content:
        messages.error(request, "Enter a note before saving.")
    elif len(content) > 5000:
        messages.error(request, "Notes must be 5,000 characters or fewer.")
    else:
        try:
            create_client_note(client=client, content=content, actor=request.user)
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        else:
            messages.success(request, "Note added.")
    return redirect("photographer_workspace:client_detail", pk=client.pk)


@photographer_workspace_required
@require_POST
def add_client_task(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    client = get_object_or_404(scope_assigned(Client.objects.all(), request.studio_access), pk=pk)
    data = request.POST.copy()
    data["client"] = client.pk
    data.pop("lead", None)
    form = ClientTaskForm(data, photographer=profile, access=request.studio_access, instance=ClientTask(photographer=profile))
    if form.is_valid():
        task = form.save(commit=False)
        task.photographer = profile
        task.full_clean()
        task.save()
        ClientActivity.objects.create(photographer=profile, client=client, actor=request.user, event_type=ClientActivity.EventType.FOLLOW_UP_CREATED, description=f"Task created: {task.title}.")
        messages.success(request, "Task created.")
    else:
        messages.error(request, "Enter valid task details.")
    return redirect("photographer_workspace:client_detail", pk=client.pk)


@photographer_workspace_required
@require_POST
def bulk_update_leads(request):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    ids = request.POST.getlist("lead_ids")
    leads = scope_leads(Lead.objects.all(), request.studio_access).filter(pk__in=ids, archived_at__isnull=True)
    if leads.count() != len(set(ids)):
        raise PermissionDenied
    action = request.POST.get("action")
    if action in (Lead.Status.LOST, Lead.Status.BOOKED):
        messages.error(request, "Book or mark leads lost individually so the required client or loss details are recorded.")
    elif action in Lead.Status.values:
        updated = 0
        with transaction.atomic():
            for lead in leads.select_for_update():
                if hasattr(lead, "converted_client") and action != Lead.Status.BOOKED:
                    continue
                if lead.status == action:
                    continue
                previous_status = lead.status
                lead.status = action
                lead.save(update_fields=["status", "updated_at"])
                _record_stage_change(profile, lead, previous_status, actor=request.user)
                updated += 1
        messages.success(request, f"Updated {updated} lead{'s' if updated != 1 else ''}.")
    else:
        messages.error(request, "Choose a valid bulk action.")
    return redirect("photographer_workspace:leads")


@photographer_workspace_required
@require_POST
def archive_lead(request, pk):
    profile = request.studio
    lead = get_object_or_404(scope_leads(Lead.objects.all(), request.studio_access), pk=pk, archived_at__isnull=True)
    lead.archived_at = timezone.now()
    lead.save(update_fields=["archived_at", "updated_at"])
    _log_lead(profile, lead, ClientActivity.EventType.LEAD_ARCHIVED, f"Lead {lead} was archived.")
    messages.success(request, "Lead archived.")
    return redirect(_lead_destination(request))


@photographer_workspace_required
@require_POST
def create_lead_follow_up(request, pk):
    profile = request.studio
    lead = get_object_or_404(scope_leads(Lead.objects.all(), request.studio_access), pk=pk, archived_at__isnull=True)
    title = request.POST.get("title", "").strip()
    due_date = request.POST.get("due_date", "").strip()
    if not title or not due_date:
        messages.error(request, "Enter a follow-up title and due date.")
    else:
        form = ClientTaskForm(
            {"title": title, "due_date": due_date, "priority": request.POST.get("priority", "medium"), "lead": lead.pk},
            photographer=profile, instance=ClientTask(photographer=profile),
        )
        if form.is_valid():
            task = form.save(commit=False)
            task.photographer = profile
            task.full_clean()
            task.save()
            lead.next_follow_up = task.due_date
            lead.save(update_fields=["next_follow_up", "updated_at"])
            _log_lead(profile, lead, ClientActivity.EventType.FOLLOW_UP_CREATED, f"Follow-up task created: {task.title}.", {"task_id": task.pk})
            messages.success(request, "Follow-up task created.")
        else:
            messages.error(request, "Check the follow-up details and try again.")
    return redirect(_lead_destination(request))


@photographer_workspace_required
@require_POST
def mark_lead_booked(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    lead = get_object_or_404(scope_leads(Lead.objects.all(), request.studio_access), pk=pk, archived_at__isnull=True)
    try:
        client, created = convert_lead_to_client(lead=lead, actor=request.user)
    except DuplicateClientError as error:
        messages.error(request, error.messages[0])
    else:
        if created:
            messages.success(request, "Lead booked and converted to a client.")
        else:
            messages.info(request, "This booked lead is already linked to a client.")
    return redirect(_lead_destination(request))


@photographer_workspace_required
@require_POST
def mark_lead_lost(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    lead = get_object_or_404(scope_leads(Lead.objects.all(), request.studio_access), pk=pk, archived_at__isnull=True)
    reason = request.POST.get("reason", "").strip()
    if not reason:
        messages.error(request, "Provide a reason before marking this lead lost.")
    elif len(reason) > 255:
        messages.error(request, "Lost reason must be 255 characters or fewer.")
    elif lead.status == Lead.Status.LOST and lead.lost_reason == reason:
        messages.info(request, "This lead is already marked lost.")
    else:
        previous_status = lead.status
        lead.status, lead.lost_reason = Lead.Status.LOST, reason
        lead.save(update_fields=["status", "lost_reason", "updated_at"])
        _record_stage_change(
            profile, lead, previous_status, actor=request.user,
            event_type=ClientActivity.EventType.LEAD_LOST, metadata={"reason": reason},
        )
        messages.success(request, "Lead marked lost.")
    return redirect(_lead_destination(request))


@photographer_workspace_required
@require_POST
def add_lead_note(request, pk):
    profile = request.studio
    lead = get_object_or_404(scope_leads(Lead.objects.all(), request.studio_access), pk=pk, archived_at__isnull=True)
    note = request.POST.get("note", "").strip()
    if not note:
        messages.error(request, "Enter a note before saving.")
    elif len(note) > 2000:
        messages.error(request, "Notes must be 2,000 characters or fewer.")
    else:
        lead.notes = f"{lead.notes}\n\n{note}".strip()
        lead.save(update_fields=["notes", "updated_at"])
        _log_lead(profile, lead, ClientActivity.EventType.NOTE_ADDED, note)
        messages.success(request, "Note added.")
    return redirect(_lead_destination(request))


@photographer_workspace_required
@require_POST
def convert_lead(request, pk):
    profile = request.studio
    if not request.studio_access.allows("clients"):
        raise PermissionDenied
    with transaction.atomic():
        lead = get_object_or_404(scope_leads(Lead.objects.all(), request.studio_access).select_for_update(), pk=pk)
        if Client.objects.filter(converted_lead=lead).exists():
            messages.error(request, "This lead has already been converted.")
            return redirect(_lead_destination(request))
        try:
            _client, created = convert_lead_to_client(lead=lead, actor=request.user)
        except DuplicateClientError as error:
            messages.error(request, error.messages[0])
            return redirect(_lead_destination(request))
        if not created:
            messages.error(request, "This lead has already been converted.")
            return redirect(_lead_destination(request))
    messages.success(request, "Lead converted to a client.")
    return redirect(_lead_destination(request))


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def bookings_dashboard(request):
    """Render the tenant-scoped booking operations overview."""
    from .schedule_mutations import refreshed_schedule_access, lock_editable_schedule_record, ensure_material_change_allowed
    profile = request.studio
    if request.method == "POST":
        access = request.studio_access
        if access.membership is not None:
            action = request.POST.get("action", "")
            allowed_actions = {"create_booking": "create", "edit_booking": "update",
                "create_consultation": "create", "edit_consultation": "update",
                "create_mini": "create", "edit_mini": "update",
                "create_constraint": "create", "edit_constraint": "update"}
            required = allowed_actions.get(action)
            if not required or not access.allows_action("schedule." + required):
                raise PermissionDenied
            if action in {"create_booking", "edit_booking", "create_consultation", "edit_consultation"} and not access.allows_action("bookings." + required):
                raise PermissionDenied
        if request.POST.get("action") == "edit_booking" and request.POST.get("pricing_only") == "1":
            if not request.studio_access.allows("schedule") or not request.studio_access.allows_view("financials") or not request.studio_access.allows_action("financials.update"):
                raise PermissionDenied
            try:
                terms = parse_payment_terms(request.POST, profile.default_currency)
            except ValidationError as exc:
                return JsonResponse({"ok": False, "error": exc.messages[0]}, status=400)
            with transaction.atomic():
                session = lock_editable_schedule_record(request, ClientSession, request.POST.get("booking_id"))
                if not request.studio_access.allows_view("financials") or not request.studio_access.allows_action("financials.update"):
                    raise PermissionDenied
                if not hasattr(session, "platform_booking"):
                    return JsonResponse({"ok": False, "error": "Invalid pricing-only request."}, status=400)
                if session.status == ClientSession.Status.CANCELLED or session.contracts.exclude(status=Contract.Status.VOIDED).exclude(status=Contract.Status.DRAFT).exists():
                    return JsonResponse({"ok": False, "error": "Discard any unsent signed agreement or arrange an amendment before changing pricing."}, status=409)
                from .schedule_mutations import validate_booking_financial_change
                try:
                    validate_booking_financial_change(session, terms)
                except ValidationError as exc:
                    return JsonResponse({"ok": False, "error": exc.messages[0]}, status=409)
                for field, value in terms.items():
                    setattr(session, field, value)
                session.save(update_fields=[*terms, "updated_at"])
                ClientActivity.objects.create(photographer=profile, actor=request.user, client=session.client, booking=session, event_type=ClientActivity.EventType.BOOKING_UPDATED, description="Agreed payment terms updated.")
            session.refresh_from_db()
            return JsonResponse({"ok": True, "payment_terms": payment_snapshot(session), "booking_url": reverse("photographer_workspace:booking_detail", args=[session.pk])})

        if request.POST.get("action") in {"create_mini", "edit_mini"}:
            if not request.studio_access.allows("schedule"):
                raise PermissionDenied
            is_edit = request.POST["action"] == "edit_mini"
            mini_queryset = MiniSession.objects.for_photographer(profile)
            if request.studio_access.scope("schedule") != "all":
                mini_queryset = mini_queryset.filter(assigned_members=request.studio_access.membership)
            mini = get_object_or_404(mini_queryset, pk=request.POST.get("mini_id")) if is_edit else None
            errors = {}
            name = request.POST.get("mini_name", "").strip()
            location = request.POST.get("mini_location", "").strip()
            if not name:
                errors["mini_name"] = "Enter a mini-session name."
            if not location:
                errors["mini_location"] = "Enter a location."
            try:
                starts_at = parse_local_datetime(profile, request.POST.get("start_date", ""), request.POST.get("start_time", ""))
                slot_duration = int(request.POST.get("slot_duration", "20"))
                slot_count = int(request.POST.get("slot_count", "6"))
                buffer_minutes = int(request.POST.get("buffer", "0"))
                capacity = int(request.POST.get("capacity", "1"))
                if min(slot_duration, slot_count, capacity) < 1 or buffer_minutes < 0 or slot_count > 100:
                    raise ValueError
            except (TypeError, ValueError):
                errors["slot_count"] = "Enter valid positive slot settings (up to 100 slots)."
            member_ids = {int(value) for value in request.POST.getlist("team") if value.isdigit()}
            valid_ids = set(StudioMembership.objects.filter(
                studio=profile, status=StudioMembership.Status.ACTIVE, pk__in=member_ids
            ).values_list("pk", flat=True))
            if valid_ids != member_ids:
                errors["team"] = "Select active photographers from this workspace."
            if request.studio_access.scope("schedule") != "all":
                own_id = request.studio_access.membership.pk if request.studio_access.membership else None
                if member_ids != {own_id}:
                    raise PermissionDenied
            if errors:
                return JsonResponse({"ok": False, "errors": errors}, status=400)
            duration = slot_count * slot_duration + max(0, slot_count - 1) * buffer_minutes
            with transaction.atomic():
                refreshed_schedule_access(request, operations=("schedule.update" if is_edit else "schedule.create",))
                if request.studio_access.scope("schedule") != "all" and member_ids != {request.studio_access.membership.pk}:
                    raise PermissionDenied
                changing_grid = mini is None
                if mini:
                    mini = lock_editable_schedule_record(request, MiniSession, mini.pk)
                    changing_grid = (mini.starts_at != starts_at or mini.slot_duration_minutes != slot_duration or
                                     mini.slot_count != slot_count or mini.buffer_minutes != buffer_minutes)
                    if changing_grid and mini.slots.filter(bookings__cancelled_at__isnull=True).exists():
                        return JsonResponse({"ok": False, "errors": {"start_time":
                            "Booked slots exist. Cancel or move those bookings before changing the slot grid."}}, status=409)
                    if mini.slots.annotate(active_count=Count(
                            "bookings", filter=Q(bookings__cancelled_at__isnull=True)
                        )).filter(active_count__gt=capacity).exists():
                        return JsonResponse({"ok": False, "errors": {"capacity":
                            "Capacity cannot be lower than an existing slot's active bookings."}}, status=409)
                available = availability_for(
                    studio=profile, starts_at=starts_at, duration_minutes=duration, member_ids=member_ids,
                    exclude_mini_pk=mini.pk if mini else None, lock=True,
                )
                if not available["available"]:
                    return JsonResponse({"ok": False, "errors": {"start_time": "This photographer is unavailable during the mini-session block."}}, status=409)
                values = {"name": name, "starts_at": starts_at, "slot_duration_minutes": slot_duration,
                          "slot_count": slot_count, "buffer_minutes": buffer_minutes,
                          "capacity_per_slot": capacity, "location": location,
                          "service": request.POST.get("mini_package", "").strip(),
                          "notes": request.POST.get("notes", "").strip()}
                if mini:
                    for field, value in values.items():
                        setattr(mini, field, value)
                    mini.save()
                else:
                    mini = MiniSession.objects.create(photographer=profile, **values)
                mini.assigned_members.set(member_ids)
                if changing_grid:
                    # Idempotent regeneration: only an unbooked changed grid is replaced.
                    mini.slots.all().delete()
                    step = slot_duration + buffer_minutes
                    MiniSessionSlot.objects.bulk_create([
                        MiniSessionSlot(mini_session=mini, position=index,
                                        starts_at=starts_at + timedelta(minutes=index * step),
                                        duration_minutes=slot_duration)
                        for index in range(slot_count)
                    ])
            return JsonResponse({"ok": True, "schedule_url": reverse("photographer_workspace:schedule")}, status=200 if is_edit else 201)
        if request.POST.get("action") in {"create_constraint", "edit_constraint"}:
            if not request.studio_access.allows("schedule"):
                raise PermissionDenied
            kind = request.POST.get("event_type")
            errors = {}
            if kind not in ScheduleConstraint.Kind.values:
                errors["event_type"] = "Choose a supported schedule event."
            title = request.POST.get("title", "").strip()
            reason = request.POST.get("reason", "").strip()
            if not title:
                errors["title"] = "Enter an event title."
            if kind in {ScheduleConstraint.Kind.BLOCKED, ScheduleConstraint.Kind.VACATION} and not reason:
                errors["reason"] = "Enter why this time is unavailable."
            all_day = request.POST.get("all_day") == "on"
            try:
                if all_day:
                    start_date = date.fromisoformat(request.POST.get("start_date", ""))
                    end_date = date.fromisoformat(request.POST.get("end_date", ""))
                    starts_at = parse_local_datetime(profile, start_date.isoformat(), "00:00")
                    ends_at = parse_local_datetime(profile, (end_date + timedelta(days=1)).isoformat(), "00:00")
                else:
                    starts_at = parse_local_datetime(profile, request.POST.get("start_date", ""), request.POST.get("start_time", ""))
                    ends_at = parse_local_datetime(profile, request.POST.get("end_date", ""), request.POST.get("end_time", ""))
                if ends_at <= starts_at:
                    errors["end_date"] = "The end must be after the start."
            except (TypeError, ValueError):
                starts_at = ends_at = None
                errors["start_date"] = "Enter a valid start and end date and time."
            member_ids = set()
            for raw_id in request.POST.getlist("team"):
                try:
                    member_ids.add(int(raw_id))
                except (TypeError, ValueError):
                    errors["team"] = "Select active photographers from this workspace."
            valid_ids = set(StudioMembership.objects.filter(
                studio=profile, status=StudioMembership.Status.ACTIVE, pk__in=member_ids,
            ).values_list("pk", flat=True))
            entire_team = request.POST.get("availability_scope") == "entire_team"
            if valid_ids != member_ids:
                errors["team"] = "Select active photographers from this workspace."
            if request.studio_access.scope("schedule") != "all":
                own_id = request.studio_access.membership.pk if request.studio_access.membership else None
                if entire_team or member_ids != {own_id}:
                    raise PermissionDenied
            constraint = None
            if request.POST["action"] == "edit_constraint":
                constraint = get_object_or_404(ScheduleConstraint, studio=profile,
                                               pk=request.POST.get("constraint_id"))
                if request.studio_access.scope("schedule") != "all" and (constraint.entire_team or not constraint.assigned_members.filter(pk=request.studio_access.membership.pk).exists()):
                    raise PermissionDenied
            if errors:
                return JsonResponse({"ok": False, "errors": errors}, status=400)
            values = {
                "kind": kind, "title": title, "reason": reason,
                "notes": request.POST.get("notes", "").strip(), "starts_at": starts_at,
                "ends_at": ends_at, "all_day": all_day, "entire_team": entire_team,
                # Editing time is deliberately informational under the existing design.
                "blocks_booking": kind in {ScheduleConstraint.Kind.BLOCKED, ScheduleConstraint.Kind.VACATION}
                                  and request.POST.get("prevent_booking") == "on",
            }
            with transaction.atomic():
                refreshed_schedule_access(request, operations=("schedule.update" if constraint else "schedule.create",))
                if request.studio_access.scope("schedule") != "all" and (entire_team or member_ids != {request.studio_access.membership.pk}):
                    raise PermissionDenied
                if constraint:
                    constraint = lock_editable_schedule_record(request, ScheduleConstraint, constraint.pk)
                if set(StudioMembership.objects.filter(studio=profile, status=StudioMembership.Status.ACTIVE, pk__in=member_ids).values_list("pk", flat=True)) != member_ids:
                    raise PermissionDenied
                from .personal_availability import lock_people
                if not entire_team:
                    people = set(StudioMembership.objects.filter(studio=profile, pk__in=member_ids,
                        user__isnull=False).values_list("user_id", flat=True))
                    if not member_ids:
                        people.add(profile.user_id)
                    lock_people(people)
                if constraint:
                    for field, value in values.items():
                        setattr(constraint, field, value)
                    constraint.save()
                else:
                    constraint = ScheduleConstraint.objects.create(studio=profile, created_by=request.user, **values)
                constraint.assigned_members.set(member_ids)
            return JsonResponse({"ok": True, "schedule_url": reverse("photographer_workspace:schedule")},
                                status=200 if request.POST["action"] == "edit_constraint" else 201)
        if request.POST.get("action") in {"create_booking", "edit_booking", "create_consultation", "edit_consultation"}:
            is_consultation = request.POST["action"].endswith("consultation")
            is_edit = request.POST["action"].startswith("edit_")
            session = None
            if is_edit:
                editable_sessions = scope_assigned(ClientSession.objects.all(), request.studio_access)
                if request.studio_access.scope("schedule") != "all":
                    editable_sessions = editable_sessions.filter(assigned_members=request.studio_access.membership)
                session = get_object_or_404(editable_sessions, pk=request.POST.get("booking_id"))
            terms = {}
            financial_fields = {"price", "payment_currency", "complimentary", "deposit_required",
                                "deposit_input", "deposit_type", "deposit_due_date", "balance_due_date"}
            if not is_consultation and financial_fields.intersection(request.POST):
                if not request.studio_access.allows_view("financials") or not request.studio_access.allows_action("financials.update"):
                    raise PermissionDenied
                try:
                    terms = parse_payment_terms(request.POST, profile.default_currency)
                except ValidationError as exc:
                    return JsonResponse({"ok": False, "error": exc.messages[0]}, status=400)
            errors = {}
            client = scope_assigned(Client.objects.all(), request.studio_access).filter(
                pk=request.POST.get("contact") if is_consultation else request.POST.get("client")
            ).first()
            if client is None:
                errors["client"] = "Select a client from this workspace."
            session_type = (request.POST.get("meeting_type", "").strip() if is_consultation
                            else request.POST.get("session_type", "").strip())
            event_title = request.POST.get("title")
            if event_title is not None:
                event_title = event_title.strip()
                if not event_title or len(event_title) > 255:
                    errors["title"] = "Enter an event title of 1–255 characters."
            if not is_consultation and session_type == "__custom__":
                session_type = request.POST.get("custom_session_type", "").strip()
                if not session_type or len(session_type) > 120 or session_type == "__custom__":
                    errors["custom_session_type"] = "Enter a custom session type of 1–120 characters."
            elif not session_type or len(session_type) > 120:
                errors["session_type"] = "Enter a session type of 1–120 characters."
            try:
                starts_at = parse_local_datetime(profile, request.POST.get("start_date", ""), request.POST.get("start_time", ""))
                ends_at = parse_local_datetime(profile, request.POST.get("end_date", ""), request.POST.get("end_time", ""))
                if ends_at <= starts_at:
                    errors["end_date"] = "The end must be after the start."
            except (TypeError, ValueError):
                starts_at = ends_at = None
                errors["start_date"] = "Enter a valid start and end date and time."
            status = request.POST.get("booking_status", ClientSession.Status.TENTATIVE)
            if status not in (ClientSession.Status.TENTATIVE, ClientSession.Status.CONFIRMED):
                errors["booking_status"] = "Select a valid booking status."
            try:
                booking_value = Decimal(request.POST.get("price") or "0")
                if booking_value < 0:
                    raise ValueError
            except (ValueError, ArithmeticError):
                errors["price"] = "Enter a valid non-negative price."
            member_ids = set()
            for raw_id in request.POST.getlist("team"):
                try:
                    member_ids.add(int(raw_id))
                except (TypeError, ValueError):
                    errors["team"] = "Select active photographers from this workspace."
            valid_member_ids = set(StudioMembership.objects.filter(
                studio=profile, status=StudioMembership.Status.ACTIVE, pk__in=member_ids
            ).values_list("pk", flat=True))
            if valid_member_ids != member_ids:
                errors["team"] = "Select active photographers from this workspace."
            if request.studio_access.scope("bookings") != "all" or request.studio_access.scope("schedule") != "all":
                own_id = request.studio_access.membership.pk if request.studio_access.membership else None
                # A photographer's assignment is trusted workspace context, not
                # a value the browser must remember to submit.  The shared form
                # intentionally permits an empty selection for its default
                # resource, so resolve that resource to the authenticated member.
                if not member_ids and own_id is not None:
                    member_ids = {own_id}
                elif member_ids != {own_id}:
                    errors["team"] = "You can only assign bookings to yourself."
            if errors:
                return JsonResponse({"ok": False, "errors": errors}, status=400)
            values = {
                "client": client, "session_type": session_type, "starts_at": starts_at,
                "event_kind": ClientSession.EventKind.CONSULTATION if is_consultation else ClientSession.EventKind.BOOKING,
                "duration_minutes": max(1, round((ends_at - starts_at).total_seconds() / 60)),
                "location": ((request.POST.get("meeting_format", "") + ": " + request.POST.get("meeting_location", "")).strip(": ")
                             if is_consultation else request.POST.get("location", "").strip()), "status": status,
                "booking_value": booking_value, "notes": request.POST.get("notes", "").strip(),
            }
            if event_title is not None:
                values["event_title"] = event_title
            values.pop("booking_value", None)
            values.update(terms)
            with transaction.atomic():
                # Serialize scheduling writes per studio. This closes the usual
                # empty-slot check/create race where there is no booking row to lock.
                operation = "update" if is_edit else "create"
                refreshed_schedule_access(request, operations=("schedule." + operation, "bookings." + operation))
                if is_edit:
                    session = lock_editable_schedule_record(request, ClientSession, session.pk)
                if not scope_assigned(Client.objects.all(), request.studio_access).filter(pk=client.pk).exists():
                    raise PermissionDenied
                if (request.studio_access.scope("bookings") != "all" or request.studio_access.scope("schedule") != "all") and member_ids != {request.studio_access.membership.pk}:
                    raise PermissionDenied
                if terms and (not request.studio_access.allows_view("financials") or not request.studio_access.allows_action("financials.update")):
                    raise PermissionDenied
                availability = availability_for(
                    studio=profile, starts_at=starts_at,
                    duration_minutes=values["duration_minutes"], member_ids=member_ids,
                    exclude_pk=session.pk if session else None, lock=True,
                )
                if not availability["available"]:
                    conflict_error = (
                        "This photographer is unavailable during that time."
                        if availability.get("private_unavailable") else
                        "This photographer already has a booking during that time."
                        if availability["conflicts"] else
                        "This time is blocked by a schedule constraint."
                        if availability["constraint_conflicts"] else
                        "This time is outside the assigned photographer's working hours."
                    )
                    return JsonResponse({"ok": False, "errors": {"start_time": conflict_error}}, status=409)
                if is_edit:
                    if hasattr(session, "platform_booking"):
                        return JsonResponse({"ok": False, "errors": {"booking_status": "Marketplace bookings cannot be edited here. Cancel and request a new booking if details change."}}, status=409)
                    if session.pricing_confirmed and "booking_value" in values and values["booking_value"] != session.booking_value:
                        return JsonResponse({"ok": False, "error": "Use Save Pricing & Payment Terms to change the agreed fee."}, status=409)
                    try:
                        ensure_material_change_allowed(session, {field: values[field] for field in ("client", "session_type", "starts_at", "duration_minutes", "location", "event_kind", *terms.keys())})
                    except ValidationError as exc:
                        return JsonResponse({"ok": False, "error": exc.messages[0]}, status=409)
                    before = {
                        "client_id": session.client_id, "session_type": session.session_type, "event_title": session.event_title,
                        "starts_at": session.starts_at.isoformat(), "duration_minutes": session.duration_minutes,
                        "location": session.location, "status": session.status,
                        "booking_value": str(session.booking_value.quantize(Decimal("0.01"))), "notes": session.notes,
                        "member_ids": sorted(session.assigned_members.values_list("pk", flat=True)),
                    }
                    for field, value in values.items():
                        setattr(session, field, value)
                    session.save()
                    session.assigned_members.set(member_ids)
                    after = before | {
                        "client_id": session.client_id, "session_type": session.session_type, "event_title": session.event_title,
                        "starts_at": session.starts_at.isoformat(), "duration_minutes": session.duration_minutes,
                        "location": session.location, "status": session.status,
                        "booking_value": str(session.booking_value.quantize(Decimal("0.01"))), "notes": session.notes,
                        "member_ids": sorted(member_ids),
                    }
                    changes = {key: {"before": before[key], "after": after[key]} for key in before if before[key] != after[key]}
                    if changes:
                        event_type = (ClientActivity.EventType.BOOKING_RESCHEDULED
                                      if {"starts_at", "duration_minutes"} & changes.keys()
                                      else ClientActivity.EventType.BOOKING_UPDATED)
                        ClientActivity.objects.create(
                            photographer=profile, actor=request.user, client=session.client,
                            booking=session, event_type=event_type, metadata={"changes": changes},
                            description=f"{session.session_type} was {event_type.removeprefix('booking_')}.",
                        )
                else:
                    session = ClientSession.objects.create(photographer=profile, **values)
                    session.assigned_members.set(member_ids)
                    ClientActivity.objects.create(
                        photographer=profile, actor=request.user, client=client, booking=session,
                        event_type=(ClientActivity.EventType.CONSULTATION_SCHEDULED
                                    if is_consultation else ClientActivity.EventType.BOOKING_CREATED),
                        description=f"{session.session_type} was created.",
                    )
            session.refresh_from_db()
            return JsonResponse({
                "ok": True,
                "payment_terms": payment_snapshot(session) if not is_consultation and request.studio_access.allows_view("financials") else None,
                "booking_url": reverse("photographer_workspace:booking_detail", args=[session.pk]),
            }, status=200 if is_edit else 201)
        if request.POST.get("action") == "mark_complete":
            session = get_object_or_404(
                scope_assigned(ClientSession.objects.all(), request.studio_access).exclude(
                    status=ClientSession.Status.CANCELLED
                ),
                pk=request.POST.get("session_id"),
            )
            if hasattr(session, "platform_booking") and session.status != ClientSession.Status.CONFIRMED:
                return HttpResponseBadRequest("Confirm the booking before completing it.")
            session.status = ClientSession.Status.COMPLETED
            session.save(update_fields=["status"])
            messages.success(request, f"{session.session_type} for {session.client} marked complete.")
        return redirect("photographer_workspace:bookings")

    now = timezone.now()
    today = timezone.localdate()
    month_start = today.replace(day=1)
    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    all_sessions = scope_assigned(ClientSession.objects.all(), request.studio_access).select_related("client")
    upcoming = all_sessions.filter(starts_at__gte=now).exclude(status__in=[ClientSession.Status.CANCELLED, ClientSession.Status.COMPLETED]).order_by("starts_at")
    today_sessions = list(all_sessions.filter(starts_at__date=today).exclude(status=ClientSession.Status.CANCELLED).order_by("starts_at")[:5])

    can_view_financials = request.studio_access.allows_view("financials")
    finance_records = ClientInvoice.objects.for_photographer(profile) if can_view_financials else ClientInvoice.objects.none()
    from apps.clients.financial_ledger import ISSUED, with_balances
    open_invoices = with_balances(finance_records.filter(status__in=ISSUED)).filter(balance_due__gt=0)
    overdue_invoices = open_invoices.filter(due_date__lt=today)
    tentative = upcoming.filter(status=ClientSession.Status.TENTATIVE)

    focus = []
    if today_sessions:
        focus.append({"icon": "bi-camera", "tone": "info", "title": f"{len(today_sessions)} session{'s' if len(today_sessions) != 1 else ''} happening today", "detail": "Review locations and client details before each session.", "action": "View schedule", "url": reverse("photographer_workspace:calendar")})
    if overdue_invoices.exists():
        focus.append({"icon": "bi-credit-card", "tone": "danger", "title": f"{overdue_invoices.count()} overdue payment{'s' if overdue_invoices.count() != 1 else ''}", "detail": "Follow up on invoice balances that are past due.", "action": "Review payments", "url": reverse("photographer_workspace:payments")})
    if tentative.exists():
        focus.append({"icon": "bi-calendar-exclamation", "tone": "warning", "title": f"{tentative.count()} unconfirmed booking{'s' if tentative.count() != 1 else ''}", "detail": "Confirm tentative sessions so the calendar stays accurate.", "action": "Review bookings", "url": reverse("photographer_workspace:calendar")})

    revenue_periods = {"30": "30 days", "90": "90 days", "180": "6 months", "365": "12 months"}
    revenue_period = request.GET.get("period", "30")
    if revenue_period not in revenue_periods:
        revenue_period = "30"
    period_days = int(revenue_period)
    period_start = today - timedelta(days=period_days - 1)
    previous_start = period_start - timedelta(days=period_days)
    invoices = with_balances(finance_records.filter(created_at__date__range=(period_start, today),
        currency=profile.default_currency, status__in=ISSUED))
    previous_total = finance_records.filter(created_at__date__range=(previous_start, period_start - timedelta(days=1)), currency=profile.default_currency, status__in=ISSUED).aggregate(total=Coalesce(Sum("total"), Value(Decimal("0.00")), output_field=DecimalField()))["total"]
    revenue_total = invoices.aggregate(total=Coalesce(Sum("total"), Value(Decimal("0.00")), output_field=DecimalField()))["total"]
    collected = invoices.aggregate(total=Coalesce(Sum("amount_paid"), Value(Decimal("0.00")), output_field=DecimalField()))["total"]
    confirmed = invoices.exclude(status=ClientInvoice.Status.DRAFT).aggregate(total=Coalesce(Sum("total"), Value(Decimal("0.00")), output_field=DecimalField()))["total"]
    pending = invoices.aggregate(value=Sum("balance_due"))["value"] or Decimal("0.00")
    change = ((revenue_total - previous_total) / previous_total * 100) if previous_total else None

    stage_counts = {row["status"]: row["count"] for row in all_sessions.values("status").annotate(count=Count("id"))}
    stage_total = sum(stage_counts.values())
    booking_stages = [{"key": key, "label": label, "count": stage_counts.get(key, 0), "percent": round(stage_counts.get(key, 0) / stage_total * 100) if stage_total else 0} for key, label in ClientSession.Status.choices]

    for session in list(upcoming[:5]) + today_sessions:
        session.badge_variant = "success" if session.status == ClientSession.Status.CONFIRMED else "warning" if session.status == ClientSession.Status.TENTATIVE else "neutral"
    upcoming_bookings = list(upcoming[:5])
    for session in upcoming_bookings:
        invoice = open_invoices.filter(booking=session).order_by("due_date").first()
        session.needs_attention = session.status == ClientSession.Status.TENTATIVE or bool(invoice and invoice.balance > 0)
        session.attention_label = "Confirmation needed" if session.status == ClientSession.Status.TENTATIVE else "Payment due"

    activity_styles = {
        ClientActivity.EventType.LEAD_BOOKED: "bi-calendar2-check",
        ClientActivity.EventType.BOOKING_CREATED: "bi-calendar2-check",
        ClientActivity.EventType.BOOKING_UPDATED: "bi-pencil-square",
        ClientActivity.EventType.BOOKING_RESCHEDULED: "bi-calendar3",
        ClientActivity.EventType.BOOKING_CANCELLED: "bi-calendar2-x",
        ClientActivity.EventType.CONTRACT_SIGNED: "bi-pen",
        ClientActivity.EventType.PAYMENT_RECEIVED: "bi-credit-card",
        ClientActivity.EventType.CONSULTATION_SCHEDULED: "bi-calendar-event",
    }
    supported_events = list(activity_styles)
    if not can_view_financials:
        supported_events.remove(ClientActivity.EventType.PAYMENT_RECEIVED)
    booking_activity = ClientActivity.objects.filter(photographer=profile, event_type__in=supported_events)
    if request.studio_access.membership is not None:
        booking_activity = booking_activity.filter(booking__in=all_sessions)
    recent_activity = [{"icon": activity_styles[activity.event_type], "description": activity.description or activity.get_event_type_display(), "related": str(activity.client or activity.lead or "Booking workspace"), "occurred_at": activity.occurred_at} for activity in booking_activity.select_related("lead", "client")[:5]]

    context = _dashboard_context(request, "bookings", "Overview")
    context.update({
        "can_view_financials": can_view_financials,
        "booking_state": request.GET.get("state") if request.GET.get("state") in {"loading", "error"} else "ready",
        "booking_metrics": [
            {"label": "Upcoming Bookings", "value": upcoming.count(), "icon": "bi-calendar2-check", "context": "Tentative and confirmed sessions"},
            {"label": "Bookings This Month", "value": all_sessions.filter(starts_at__date__gte=month_start, starts_at__date__lt=next_month).exclude(status=ClientSession.Status.CANCELLED).count(), "icon": "bi-calendar3", "context": today.strftime("%B %Y")},
            {"label": "Pending Confirmations", "value": tentative.count(), "icon": "bi-clock-history", "context": "Tentative upcoming sessions"},
            *([{"label": "Issued Invoice Value", "value": f"{profile.default_currency} {revenue_total:,.2f}", "icon": "bi-graph-up-arrow", "context": revenue_periods[revenue_period]}] if can_view_financials else []),
        ],
        "today_focus": focus[:5], "today_sessions": today_sessions, "upcoming_bookings": upcoming_bookings,
        "booking_stages": booking_stages, "revenue_period": revenue_period, "revenue_periods": revenue_periods.items(),
        "revenue_summary": {"has_data": invoices.exists(), "total": revenue_total, "confirmed": confirmed, "pending": pending, "collected": collected, "change": change, "change_abs": abs(change) if change is not None else None},
        "recent_booking_activity": recent_activity,
        "booking_clients": scope_assigned(Client.objects.all(), request.studio_access).order_by("first_name", "last_name"),
        "schedule_members": StudioMembership.objects.filter(
            studio=profile, status=StudioMembership.Status.ACTIVE
        ).select_related("user").order_by("user__first_name", "user__last_name", "invitation_first_name"),
        "studio_timezone": str(studio_timezone(profile)),
        # Keep booking creation on the shared schedule drawer rather than
        # introducing an overview-specific form or client-side workflow.
        "selected_date": today,
        "event_form_types": [
            ("booking", "Booking", "bi-camera"),
            ("consultation", "Consultation", "bi-chat-square-text"),
            ("editing", "Editing Time", "bi-magic"),
            ("blocked", "Blocked Time", "bi-slash-circle"),
            ("vacation", "Vacation", "bi-sun"),
            ("mini", "Mini Session", "bi-people"),
        ],
        "booking_quick_actions": [
            {"label": "New Booking", "icon": "bi-calendar-plus", "event_type": "booking", "help": "Start a client booking"},
            {"label": "Block Time", "icon": "bi-calendar-x", "event_type": "blocked", "help": "Reserve unavailable time"},
            {"label": "Schedule Consultation", "icon": "bi-chat-square-text", "event_type": "consultation", "help": "Plan a client consultation"},
        ],
    })
    return render(request, "photographer_workspace/bookings/dashboard.html", context)


def _booking_contract_summary(session):
    items = [item for item in session.contracts.all() if item.status != Contract.Status.VOIDED]
    item = items[0] if items else None
    url = reverse("photographer_workspace:booking_detail", args=[session.pk]) + "?tab=contract#contract"
    if not item:
        return {"contract_status": "No contract", "contract_title": "", "contract_url": url, "contract_action": "Create Contract", "contract_action_url": reverse("photographer_workspace:contract_create", args=[session.pk]), "photographer_signed": False, "client_signed": False}
    signed = item.status == Contract.Status.SIGNED
    photographer_signed = hasattr(item, "photographer_signature")
    label = "View signed contract" if signed else "Re-send Contract" if item.status in (Contract.Status.SENT, Contract.Status.VIEWED) else "Send to Client" if photographer_signed else "Review & Sign Contract"
    return {"contract_status": item.get_status_display(), "contract_title": item.title, "contract_url": url, "contract_action": label, "contract_action_url": reverse("photographer_workspace:signed_contract_pdf" if signed and getattr(getattr(item, "signed_document", None), "status", None) == "ready" else "photographer_workspace:contract_preview", args=[item.pk]), "contract_customize_url": reverse("photographer_workspace:contract_customize", args=[item.pk]) if item.status == Contract.Status.DRAFT else "", "contract_preview_url": reverse("photographer_workspace:contract_preview", args=[item.pk]), "photographer_signed": photographer_signed, "client_signed": signed}


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def booking_detail(request, pk):
    """Keep booking-specific documents within the booking workspace."""
    profile = request.studio
    booking = get_object_or_404(
        scope_assigned(
            ClientSession.objects.select_related("client").prefetch_related("assigned_members__user"),
            request.studio_access,
        ), pk=pk,
    )
    if request.method == "POST":
        return HttpResponseBadRequest("Unsupported booking action.")

    tab = request.GET.get("tab", "overview")
    can_view_financials = request.studio_access.allows_view("financials")
    can_view_contracts = request.studio_access.membership is None
    booking_tabs = [("overview", "Overview")]
    if can_view_contracts:
        booking_tabs.append(("contract", "Contracts"))
    if can_view_financials:
        booking_tabs.append(("payments", "Payments"))
    booking_tabs.extend([("galleries", "Galleries"), ("questionnaires", "Questionnaires"), ("tasks", "Tasks & Notes"), ("activity", "Activity")])
    if tab not in dict(booking_tabs):
        tab = "overview"
    local_start = timezone.localtime(booking.starts_at, studio_timezone(profile))
    local_end = local_start + timedelta(minutes=booking.duration_minutes)
    booking_event_id = f"booking-detail-{booking.pk}"
    booking_schedule_event = {
        "id": booking.pk,
        "drawer_id": booking_event_id,
        **_booking_contract_summary(booking),
        "starts_at": local_start,
        "ends_at": local_end,
        "name": str(booking.client), "event_title": booking.event_title, "display_title": booking.display_title,
        "session_type": booking.session_type,
        "location": booking.location or "",
        "notes": booking.notes,
        "client_id": booking.client_id,
        "status_key": booking.status,
        "booking_value": str(booking.booking_value), "pricing_confirmed": booking.pricing_confirmed, "payment_currency": booking.payment_currency or booking.photographer.default_currency, "marketplace_booking": hasattr(booking, "platform_booking"), "deposit_amount": str(booking.deposit_amount), "deposit_due_date": booking.deposit_due_date.isoformat() if booking.deposit_due_date else "", "balance_due_date": booking.balance_due_date.isoformat() if booking.balance_due_date else "",
        "member_ids": list(booking.assigned_members.values_list("pk", flat=True)),
        "all_day": False,
    }
    if not can_view_financials:
        _redact_event_financials(booking_schedule_event)
    if not can_view_contracts:
        _redact_event_contracts(booking_schedule_event)
    contracts = list(
        booking.contracts.select_related(
            "template", "created_by", "photographer_signature",
        ).filter(photographer=profile, client_id=booking.client_id)
    ) if can_view_contracts else []
    contract_status_variants = {
        Contract.Status.DRAFT: "neutral",
        Contract.Status.READY: "info",
        Contract.Status.SENT: "warning",
        Contract.Status.VIEWED: "info",
        Contract.Status.SIGNED: "success",
        Contract.Status.VOIDED: "danger",
    }
    for contract in contracts:
        contract.status_variant = contract_status_variants[contract.status]
    current_contract = next((item for item in contracts if item.status != Contract.Status.VOIDED), None)
    contract_progress_steps = []
    if current_contract and current_contract.status != Contract.Status.VOIDED:
        completed = [True, hasattr(current_contract, "photographer_signature"), bool(current_contract.sent_at), current_contract.status in (Contract.Status.VIEWED, Contract.Status.SIGNED), current_contract.status == Contract.Status.SIGNED]
        next_step = next((index for index, done in enumerate(completed) if not done), None)
        contract_progress_steps = [
            {"label": label, "complete": completed[index], "current": index == next_step}
            for index, label in enumerate(("Draft created", "Photographer signed", "Sent to client", "Client viewed", "Client signed"))
        ]
    invoices = list(ClientInvoice.objects.for_photographer(profile).filter(booking=booking).prefetch_related("credits")) if can_view_financials else []
    currency_totals = {}
    for invoice in invoices:
        if invoice.status in (ClientInvoice.Status.DRAFT, ClientInvoice.Status.VOID):
            continue
        totals = currency_totals.setdefault(invoice.currency, [Decimal("0"), Decimal("0"), Decimal("0")])
        totals[0] += invoice.total
        totals[1] += invoice.amount_paid
        totals[2] += invoice.balance
    payment_totals = [{"currency": currency, "total": format_currency(values[0], currency), "paid": format_currency(values[1], currency), "balance": format_currency(values[2], currency)} for currency, values in sorted(currency_totals.items())]
    galleries = scope_assigned(Gallery.objects.all(), request.studio_access).filter(client=booking.client, deleted_at__isnull=True)
    from .tenant_integrity import consistent
    safe_activity = consistent(booking.activities.filter(photographer=profile))
    activity = [{"label": event.get_event_type_display(), "description": event.description, "date": event.occurred_at} for event in safe_activity[:50]]
    activity += [{"label": event.get_event_type_display(), "description": event.contract.title, "date": event.occurred_at} for event in ContractEvent.objects.filter(contract__in=contracts).select_related("contract")[:50]]
    activity.sort(key=lambda event: event["date"], reverse=True)
    booking_currency = booking.payment_currency or profile.default_currency
    booking_totals = currency_totals.get(booking_currency, [Decimal("0")] * 3)
    session_days = (local_start.date() - timezone.localtime(timezone.now(), studio_timezone(profile)).date()).days
    lifecycle = [
        {"label": "Booking confirmed", "done": booking.status in ("confirmed", "completed"), "icon": "bi-calendar-check"},
        {"label": "Contract signed", "done": bool(current_contract and current_contract.status == Contract.Status.SIGNED), "icon": "bi-file-earmark-check"},
    ]
    if can_view_financials:
        lifecycle.append({"label": "Invoice issued", "done": bool(currency_totals), "icon": "bi-receipt"})
    lifecycle.append({"label": "Session completed", "done": booking.status == "completed", "icon": "bi-camera"})
    lifecycle.append({"label": "Client galleries", "done": False, "icon": "bi-images"})
    context = _dashboard_context(request, "bookings", f"Booking LP-{booking.pk:04d}")
    context.update({
        "booking": booking,
        "booking_end": booking.starts_at + timedelta(minutes=booking.duration_minutes),
        "booking_duration": (
            f"{booking.duration_minutes // 60} hour{'s' if booking.duration_minutes // 60 != 1 else ''}"
            + (f" {booking.duration_minutes % 60} minutes" if booking.duration_minutes % 60 else "")
        ) if booking.duration_minutes >= 60 else f"{booking.duration_minutes} minutes",
        "booking_value_display": format_currency(booking.booking_value, booking_currency) if can_view_financials else "",
        "command_invoiced": format_currency(booking_totals[0], booking_currency),
        "command_paid": format_currency(booking_totals[1], booking_currency),
        "command_balance": format_currency(booking_totals[2], booking_currency),
        "command_other_currencies": any(currency != booking_currency for currency in currency_totals),
        "command_session_days": session_days, "command_start": local_start, "command_end": local_end,
        "command_lifecycle": lifecycle,
        "booking_event_id": booking_event_id,
        "booking_schedule_events": [booking_schedule_event],
        "booking_clients": scope_assigned(Client.objects.all(), request.studio_access).order_by("first_name", "last_name"),
        "schedule_members": StudioMembership.objects.filter(
            studio=profile, status=StudioMembership.Status.ACTIVE
        ).select_related("user").order_by("user__first_name", "user__last_name", "invitation_first_name"),
        "studio_timezone": str(studio_timezone(profile)),
        "selected_date": local_start.date(),
        "event_form_types": [
            ("booking", "Booking", "bi-camera"),
            ("consultation", "Consultation", "bi-chat-square-text"),
            ("editing", "Editing Time", "bi-magic"),
            ("blocked", "Blocked Time", "bi-slash-circle"),
            ("vacation", "Vacation", "bi-sun"),
            ("mini", "Mini Session", "bi-people"),
        ],
        "booking_status_variant": {
            ClientSession.Status.TENTATIVE: "warning",
            ClientSession.Status.CONFIRMED: "success",
            ClientSession.Status.COMPLETED: "success",
            ClientSession.Status.CANCELLED: "danger",
        }[booking.status],
        "booking_status_description": {
            ClientSession.Status.TENTATIVE: "This booking is pending confirmation.",
            ClientSession.Status.CONFIRMED: "This session is confirmed with the client.",
            ClientSession.Status.COMPLETED: "This photography session has been completed.",
            ClientSession.Status.CANCELLED: "This booking has been cancelled.",
        }[booking.status],
        "booking_payment_terms": payment_clause(booking) if can_view_financials else "", "booking_tab": tab, "booking_tabs": booking_tabs, "can_view_financials": can_view_financials,
        "booking_invoices": invoices, "payment_totals": payment_totals, "related_client_galleries": galleries,
        "hub_activity": activity[:50],
        "booking_activity": safe_activity.select_related("actor")[:20],
        "contracts": contracts,
        "current_contract": current_contract,
        "contract_progress_steps": contract_progress_steps,
        "signed_contract_count": sum(
            contract.status == Contract.Status.SIGNED for contract in contracts
        ),
        "contract_create_url": reverse("photographer_workspace:contract_create", args=[booking.pk]) if can_view_contracts else "",
        "can_view_contracts": can_view_contracts,
        "can_manage_contract_templates": request.studio_access.allows("settings"),
        "contract_templates_url": reverse("photographer_workspace:contract_templates"),
    })
    return render(request, "photographer_workspace/bookings/detail.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def contract_create(request, booking_pk):
    """Create a draft only from a template visible in the active studio."""
    booking = get_object_or_404(
        scope_assigned(ClientSession.objects.select_related("client"), request.studio_access),
        pk=booking_pk,
    )
    form = ContractCreateForm(request.POST or None, studio=request.studio)
    if request.method == "POST" and form.is_valid():
        contract = create_contract_from_template(
            booking=booking, template=form.cleaned_data["template"], actor=request.user,
        )
        messages.success(request, "Draft contract created.")
        return redirect("photographer_workspace:contract_detail", pk=contract.pk)
    context = _dashboard_context(request, "bookings", "Create Contract")
    context.update({
        "booking": booking,
        "booking_end": booking.starts_at + timedelta(minutes=booking.duration_minutes),
        "booking_value_display": format_currency(booking.booking_value, request.studio.default_currency),
        "can_manage_contract_templates": request.studio_access.allows("settings"),
        "form": form,
        "contract_templates_url": reverse("photographer_workspace:contract_templates"),
        "contract_template_create_url": reverse("photographer_workspace:contract_template_create"),
    })
    return render(request, "photographer_workspace/contracts/create.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def contract_detail(request, pk):
    """Display a contract only when its booking is accessible in this studio."""
    accessible_bookings = scope_assigned(ClientSession.objects.all(), request.studio_access)
    contract = get_object_or_404(
        Contract.objects.for_photographer(request.studio).filter(booking__in=accessible_bookings, client_id=F("booking__client_id"))
        .select_related("booking", "client", "template", "created_by"),
        pk=pk,
    )
    form = ContractCustomizeForm(request.POST or None, instance=contract)
    is_editable = contract.status == Contract.Status.DRAFT
    if request.method == "POST":
        if not is_editable:
            raise PermissionDenied
        if form.is_valid():
            form.save()
            ContractEvent.objects.create(
                contract=contract, actor=request.user,
                event_type=ContractEvent.EventType.CUSTOMIZED,
                metadata={"contract_version": contract.version},
            )
            if request.POST.get("action") == "preview":
                return redirect("photographer_workspace:contract_preview", pk=contract.pk)
            messages.success(request, "Contract draft saved.")
            return redirect("photographer_workspace:contract_customize", pk=contract.pk)
    context = _dashboard_context(request, "bookings", contract.title)
    context.update({"contract": contract, "form": form, "is_editable": is_editable,
                    "merge_fields": MERGE_FIELDS.items(),
                    "contract_status_variant": {
                        Contract.Status.DRAFT: "neutral", Contract.Status.READY: "info",
                        Contract.Status.SENT: "warning", Contract.Status.VIEWED: "info",
                        Contract.Status.SIGNED: "success", Contract.Status.VOIDED: "danger",
                    }[contract.status]})
    return render(request, "photographer_workspace/contracts/detail.html", context)


def _accessible_contract(request, pk):
    accessible_bookings = scope_assigned(ClientSession.objects.all(), request.studio_access)
    return get_object_or_404(
        Contract.objects.for_photographer(request.studio).filter(booking__in=accessible_bookings, client_id=F("booking__client_id"))
        .select_related("booking", "client", "photographer", "photographer__user",
                        "photographer_signature"), pk=pk,
    )


@photographer_workspace_required
@require_GET
def signed_contract_pdf(request, pk, disposition="inline"):
    contract = _accessible_contract(request, pk)
    document = get_object_or_404(SignedContractDocument, contract=contract,
                                 status=SignedContractDocument.Status.READY)
    response = FileResponse(document.file.open("rb"), content_type=document.content_type)
    response["Content-Disposition"] = f'{disposition}; filename="signed-contract-{contract.pk}.pdf"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


@photographer_workspace_required
@require_POST
def signed_contract_pdf_retry(request, pk):
    contract = _accessible_contract(request, pk)
    if contract.status != Contract.Status.SIGNED:
        raise Http404
    document = generate_signed_contract_pdf(contract.pk)
    if document.status == SignedContractDocument.Status.READY:
        messages.success(request, "The signed PDF is ready.")
    else:
        messages.error(request, "The signed PDF could not be generated. You can retry safely.")
    return redirect("photographer_workspace:contract_preview", pk=contract.pk)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def contract_preview(request, pk):
    contract = _accessible_contract(request, pk)
    signature_form = PhotographerSignatureForm(request.POST or None)
    if request.method == "POST" and signature_form.is_valid():
        try:
            sign_contract_as_photographer(
                contract=contract, actor=request.user,
                ip_address=request.META.get("REMOTE_ADDR") or None,
                user_agent=request.META.get("HTTP_USER_AGENT", ""),
                expected_content_hash=request.POST.get("preview_hash", ""),
                **signature_form.cleaned_data,
            )
        except ValidationError as exc:
            if hasattr(exc, "message_dict"):
                for field, errors in exc.message_dict.items():
                    for error in errors:
                        signature_form.add_error(field if field in signature_form.fields else None, error)
            else:
                signature_form.add_error(None, exc.messages[0])
        else:
            messages.success(request, "Photographer signature recorded. The contract is ready to send.")
            return redirect("photographer_workspace:contract_preview", pk=contract.pk)
    try:
        validate_contract_for_email(contract)
        send_errors = []
    except ValidationError as exc:
        send_errors = exc.messages
    rendered = contract_preview_content(contract)
    payment_errors = []
    if not contract.locked_at:
        try:
            validate_saved_payment_terms(contract.booking)
        except ValidationError as exc:
            payment_errors = exc.messages
    context = _dashboard_context(request, "bookings", f"Preview {contract.title}")
    context.update({"contract": contract, "rendered_content": rendered, "preview_hash": _content_hash(rendered), "payment_errors": payment_errors, "payment_summary": payment_snapshot(contract.booking) if not contract.locked_at else None,
                    "send_errors": send_errors, "signature_form": signature_form,
                    "signature_consent_text": DEFAULT_SIGNATURE_CONSENT,
                    "contract_status_variant": {
                        Contract.Status.DRAFT: "neutral", Contract.Status.READY: "info",
                        Contract.Status.SENT: "warning", Contract.Status.VIEWED: "info",
                        Contract.Status.SIGNED: "success", Contract.Status.VOIDED: "danger",
                    }[contract.status]})
    return render(request, "photographer_workspace/contracts/preview.html", context)


@photographer_workspace_required
@require_POST
def contract_discard(request, pk):
    accessible = scope_assigned(ClientSession.objects.all(), request.studio_access)
    with transaction.atomic():
        contract = get_object_or_404(Contract.objects.for_photographer(request.studio).select_for_update(of=("self",)).filter(booking__in=accessible, client_id=F("booking__client_id")), pk=pk)
        booking_id = contract.booking_id
        if contract.status not in (Contract.Status.DRAFT, Contract.Status.READY) or contract.send_count or contract.sent_at or contract.last_sent_at or contract.viewed_at or contract.signed_at:
            messages.error(request, "Only unsent agreements can be discarded.")
        else:
            contract.status = Contract.Status.VOIDED
            contract.review_token_revoked_at = timezone.now()
            contract.save(update_fields=["status", "review_token_revoked_at", "updated_at"])
            messages.success(request, "Unsent agreement discarded. Its audit history is preserved.")
    return redirect(reverse("photographer_workspace:booking_detail", args=[booking_id]) + "?tab=contract")


@photographer_workspace_required
@require_POST
def contract_send(request, pk):
    contract = _accessible_contract(request, pk)
    try:
        send_contract_for_review(contract=contract, actor=request.user,
                                 build_absolute_uri=request.build_absolute_uri)
    except ValidationError as exc:
        for error in exc.messages:
            messages.error(request, error)
    except ContractDeliveryError:
        messages.error(request, "The email could not be queued. Contract issuance was not updated.")
    else:
        messages.success(request, "Contract review link sent to the client.")
    return redirect("photographer_workspace:contract_preview", pk=contract.pk)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def contract_templates(request):
    if not request.studio_access.allows("settings"):
        raise PermissionDenied
    specialties = list(request.studio.specialties.values_list("name", flat=True))
    if request.method == "POST":
        if request.POST.get("action") == "generate_missing":
            from apps.marketplace.booking_approval import generate_missing_drafts
            count = generate_missing_drafts(request.studio, request.user)
            messages.success(request, f"{count} missing contract draft(s) generated.")
            return redirect("photographer_workspace:contract_templates")
        with transaction.atomic():
            PhotographerProfile.objects.select_for_update().get(pk=request.studio.pk)
            items = list(ContractTemplate.objects.select_for_update().filter(photographer=request.studio))
            active = {str(item.pk): item for item in items if item.is_active}
            selections = [(name, request.POST.get(f"specialty_{i}", "")) for i, name in enumerate(specialties)]
            if any(value and value not in active for _, value in selections):
                return HttpResponseBadRequest("Select an active contract from this workspace.")
            for item in items:
                item.default_specialties = [name for name, value in selections if value == str(item.pk)]
                item.save(update_fields=["default_specialties"])
        messages.success(request, "Default contracts saved.")
        return redirect("photographer_workspace:contract_templates")
    templates = list(
        ContractTemplate.objects.filter(photographer=request.studio)
        .select_related("created_by")
        .order_by("-is_active", "name", "pk")
    )
    context = _dashboard_context(request, "settings", "Contract Templates")
    context.update({
        "templates": templates,
        "starter_library": list(serialized_contract_starters().values()),
        "specialty_defaults": [{"name": name, "index": i, "selected": next((item.pk for item in templates if item.is_active and name in item.default_specialties), None)} for i, name in enumerate(specialties)],
        "template_count": len(templates),
        "active_template_count": sum(item.is_active for item in templates),
        "archived_template_count": sum(not item.is_active for item in templates),
        "create_url": reverse("photographer_workspace:contract_template_create"),
    })
    return render(request, "photographer_workspace/contracts/templates.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def contract_template_form(request, pk=None):
    if not request.studio_access.allows("settings"):
        raise PermissionDenied
    template = get_object_or_404(ContractTemplate, photographer=request.studio, pk=pk) if pk else None
    starter = serialized_contract_starters().get(request.GET.get("starter", "")) if template is None else None
    initial = {**{key: starter[key] for key in ("name", "category", "title", "content")}, "start_from": starter["key"]} if starter else None
    form = ContractTemplateForm(request.POST or None, instance=template, initial=initial)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.photographer = request.studio
        item.created_by = item.created_by or request.user
        if template and form.has_changed():
            item.version += 1
        item.full_clean()
        with transaction.atomic():
            PhotographerProfile.objects.select_for_update().get(pk=request.studio.pk)
            assigned = request.POST.get("assign_specialty", "")
            if assigned and item.is_active and assigned in request.studio.specialties.values_list("name", flat=True):
                for other in ContractTemplate.objects.select_for_update().filter(photographer=request.studio).exclude(pk=item.pk):
                    if assigned in other.default_specialties:
                        other.default_specialties = [name for name in other.default_specialties if name != assigned]
                        other.save(update_fields=["default_specialties"])
                item.default_specialties = list(set(item.default_specialties + [assigned]))
            item.save()
        messages.success(request, "Contract template saved.")
        return redirect("photographer_workspace:contract_templates")
    context = _dashboard_context(request, "settings", "Edit Contract Template" if template else "Create Contract Template")
    context.update({
        "form": form,
        "template_object": template,
        "assignment_specialties": request.studio.specialties.values_list("name", flat=True),
        "merge_fields": MERGE_FIELDS.items(),
        "contract_starters": serialized_contract_starters() if template is None else {},
        "preview_values": {
            "workspace.name": request.studio.business_name or request.studio.display_name or request.studio.user.full_name or "Business name not configured",
            "photographer.name": request.studio.business_name or request.studio.display_name or request.studio.user.full_name or "Photographer name not configured",
            "client.first_name": "Jane", "client.last_name": "Example",
            "client.full_name": "Jane Example", "client.email": "jane@example.com",
            "booking.service": "Portrait photography", "booking.date": "December 12, 2026",
            "booking.start_time": "2:00 PM", "booking.location": "Example studio",
            "booking.value": "Not yet agreed",
        },
    })
    return render(request, "photographer_workspace/contracts/template_form.html", context)


@photographer_workspace_required
@require_POST
def contract_template_action(request, pk):
    if not request.studio_access.allows("settings"):
        raise PermissionDenied
    source = get_object_or_404(ContractTemplate, photographer=request.studio, pk=pk)
    action = request.POST.get("action")
    if action == "duplicate":
        source.pk = None
        source.name = f"{source.name} (copy)"
        source.created_by = request.user
        source.version = 1
        source.default_specialties = []
        source.save()
        messages.success(request, "Contract template duplicated.")
    elif action == "toggle_active":
        source.is_active = not source.is_active
        source.save(update_fields=["is_active", "updated_at"])
        messages.success(request, "Contract template status updated.")
    else:
        return HttpResponseBadRequest("Unsupported template action.")
    return redirect("photographer_workspace:contract_templates")



def _redact_event_contracts(event):
    for key in tuple(event):
        if key.startswith("contract_"):
            event[key] = "Restricted" if key == "contract_status" else ""
    event["photographer_signed"] = False
    event["client_signed"] = False
    return event


def _redact_event_financials(event):
    for key in ("booking_value", "payment_currency", "deposit_amount", "deposit_due_date", "balance_due_date"):
        event[key] = ""
    event["pricing_confirmed"] = False
    event["payment_status"] = "Restricted"
    event["warnings"] = [warning for warning in event.get("warnings", []) if warning != "Payment requires attention"]
    return event


def _schedule_booking_events(sessions, owner, *, can_view_financials=True, can_view_contracts=True):
    events = [{
        "id": session.pk,
        "starts_at": timezone.localtime(session.starts_at),
        "ends_at": timezone.localtime(session.starts_at) + timedelta(minutes=session.duration_minutes),
        "name": str(session.client), "event_title": session.event_title, "display_title": session.display_title, "session_type": session.session_type,
        "booking_number": f"LP-{session.pk:04d}", "location": session.location or "Location not set",
        "photographer": ", ".join(
            membership.user.full_name or membership.user.email
            for membership in session.assigned_members.all() if membership.user_id
        ) or owner, "status": session.get_status_display(), "status_key": session.status,
        "kind": session.event_kind,
        "icon": "bi-chat-square-text" if session.event_kind == ClientSession.EventKind.CONSULTATION else "bi-camera",
        "warning": session.status == ClientSession.Status.TENTATIVE,
        "persisted": True, "move_url": reverse("photographer_workspace:reschedule_session", args=[session.pk]),
        "all_day": False, "url": reverse("photographer_workspace:booking_detail", args=[session.pk]),
        "contact": " · ".join(value for value in (session.client.email, session.client.phone) if value) or "No contact information",
        "contact_email": session.client.email, "contact_phone": session.client.phone,
        "package": "Not assigned", **_booking_contract_summary(session),
        "payment_status": (
            "Not invoiced" if not session.invoices.all()
            else "Paid" if all(invoice.status in (ClientInvoice.Status.PAID, ClientInvoice.Status.VOID) for invoice in session.invoices.all())
            else "Payment due"
        ), "questionnaire_status": "Not tracked",
        "notes": session.notes,
        "client_id": session.client_id, "booking_value": str(session.booking_value), "pricing_confirmed": session.pricing_confirmed, "payment_currency": session.payment_currency or session.photographer.default_currency, "marketplace_booking": hasattr(session, "platform_booking"), "deposit_amount": str(session.deposit_amount), "deposit_due_date": session.deposit_due_date.isoformat() if session.deposit_due_date else "", "balance_due_date": session.balance_due_date.isoformat() if session.balance_due_date else "",
        "member_ids": [membership.pk for membership in session.assigned_members.all()],
        "warnings": (
            (["Session is tentative"] if session.status == ClientSession.Status.TENTATIVE else [])
            + (["Payment requires attention"] if session.invoices.all() and any(invoice.status not in (ClientInvoice.Status.PAID, ClientInvoice.Status.VOID) for invoice in session.invoices.all()) else [])
        ),
    } for session in sessions]
    for event in events:
        if not can_view_financials:
            _redact_event_financials(event)
        if not can_view_contracts or not can_view_financials:
            _redact_event_contracts(event)
    return events


@photographer_workspace_required
@require_GET
def schedule(request):
    """Render the responsive schedule with booking data and an illustrative empty state."""
    profile = request.studio
    today = timezone.localdate()
    try:
        selected_date = date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        selected_date = today

    view = request.GET.get("view", "month")
    view_labels = {"month": "Month", "week": "Week", "day": "Day", "agenda": "Agenda", "list": "Booking List"}
    if view not in view_labels:
        view = "month"

    month_start = selected_date.replace(day=1)
    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)
    previous_month = (month_start - timedelta(days=1)).replace(day=1)
    week_start = selected_date - timedelta(days=selected_date.weekday())
    if view == "month":
        range_start, range_end = month_start, next_month
        previous_date, next_date = previous_month, next_month
        date_range_label = selected_date.strftime("%B %Y")
    elif view == "week":
        range_start, range_end = week_start, week_start + timedelta(days=7)
        previous_date, next_date = selected_date - timedelta(days=7), selected_date + timedelta(days=7)
        range_last_day = range_end - timedelta(days=1)
        date_range_label = f"{week_start:%b} {week_start.day} – {range_last_day:%b} {range_last_day.day}, {range_last_day.year}"
    elif view == "day":
        range_start, range_end = selected_date, selected_date + timedelta(days=1)
        previous_date, next_date = selected_date - timedelta(days=1), selected_date + timedelta(days=1)
        date_range_label = f"{selected_date:%A, %B} {selected_date.day}, {selected_date.year}"
    else:
        range_start, range_end = selected_date, selected_date + timedelta(days=30)
        previous_date, next_date = selected_date - timedelta(days=30), selected_date + timedelta(days=30)
        range_last_day = range_end - timedelta(days=1)
        date_range_label = f"{selected_date:%b} {selected_date.day} – {range_last_day:%b} {range_last_day.day}, {range_last_day.year}"

    filter_values = {
        "q": request.GET.get("q", "").strip(),
        "member": request.GET.get("member", ""),
        "session_type": request.GET.get("session_type", ""),
        "status": request.GET.get("status", ""),
        "event_type": request.GET.get("event_type", ""),
        "location": request.GET.get("location", ""),
        "scope": request.GET.get("scope", "studio"),
        "availability": request.GET.get("availability", ""),
        "show_completed": request.GET.get("show_completed", ""),
        "show_cancelled": request.GET.get("show_cancelled", ""),
    }
    filter_query = urlencode([(key, value) for key, value in filter_values.items() if value])
    sessions_queryset = scope_assigned(ClientSession.objects.all(), request.studio_access).filter(
        starts_at__date__gte=range_start,
        starts_at__date__lt=range_end,
    )
    if request.studio_access.scope("schedule") != "all":
        sessions_queryset = sessions_queryset.filter(assigned_members=request.studio_access.membership)
    visible_statuses = [ClientSession.Status.TENTATIVE, ClientSession.Status.CONFIRMED]
    if filter_values["show_completed"]:
        visible_statuses.append(ClientSession.Status.COMPLETED)
    if filter_values["show_cancelled"]:
        visible_statuses.append(ClientSession.Status.CANCELLED)
    if filter_values["status"]:
        visible_statuses = ([filter_values["status"]]
                            if filter_values["status"] in ClientSession.Status.values else [])
    sessions_queryset = sessions_queryset.filter(status__in=visible_statuses)
    if filter_values["q"]:
        term = filter_values["q"]
        booking_number = term.upper().removeprefix("LP-").removeprefix("#")
        query = (Q(client__first_name__icontains=term) | Q(client__last_name__icontains=term) |
                 Q(event_title__icontains=term) | Q(session_type__icontains=term) | Q(location__icontains=term))
        if booking_number.isdigit():
            query |= Q(pk=int(booking_number))
        sessions_queryset = sessions_queryset.filter(query)
    if filter_values["session_type"]:
        sessions_queryset = sessions_queryset.filter(session_type=filter_values["session_type"])
    if filter_values["location"]:
        sessions_queryset = sessions_queryset.filter(location=filter_values["location"])
    from apps.dashboard.scheduling import resource_query
    resource_filters = []
    invalid_resource = False
    personal_resource = resource_query(
        [request.studio_access.membership.pk] if request.studio_access.membership else [], profile
    )
    if filter_values["scope"] == "me":
        resource_filters.append(personal_resource)
    elif filter_values["scope"] not in ("", "studio"):
        invalid_resource = True
    member_filter = filter_values["member"]
    if member_filter == "me":
        resource_filters.append(personal_resource)
    elif member_filter:
        if member_filter.isascii() and member_filter.isdigit() and len(member_filter) <= 18 and StudioMembership.objects.filter(
            studio=profile, status=StudioMembership.Status.ACTIVE, pk=int(member_filter)
        ).exists():
            resource_filters.append(resource_query([int(member_filter)], profile))
        else:
            invalid_resource = True
    def filter_resources(queryset, constraints=False):
        if invalid_resource:
            return queryset.none()
        for resource in resource_filters:
            queryset = queryset.filter(resource | Q(entire_team=True) if constraints else resource)
        return queryset.distinct()

    sessions_queryset = filter_resources(sessions_queryset)
    if filter_values["event_type"] in ClientSession.EventKind.values:
        sessions_queryset = sessions_queryset.filter(event_kind=filter_values["event_type"])
    elif filter_values["event_type"]:
        sessions_queryset = sessions_queryset.none()
    all_profile_sessions = scope_assigned(ClientSession.objects.all(), request.studio_access)
    if request.studio_access.scope("schedule") != "all":
        all_profile_sessions = all_profile_sessions.filter(assigned_members=request.studio_access.membership)
    session_types = list(all_profile_sessions.exclude(session_type="").values_list("session_type", flat=True).distinct().order_by("session_type"))
    locations = list(all_profile_sessions.exclude(location="").values_list("location", flat=True).distinct().order_by("location"))
    sessions = list(sessions_queryset.select_related("client", "photographer", "platform_booking").prefetch_related("invoices", "assigned_members__user", "contracts__photographer_signature").order_by("starts_at"))
    owner = profile.user.full_name or "Studio photographer"

    events = _schedule_booking_events(sessions, owner, can_view_financials=request.studio_access.allows_view("financials"), can_view_contracts=request.studio_access.membership is None)

    if not filter_values["event_type"] or filter_values["event_type"] == "mini":
        minis = MiniSession.objects.for_photographer(profile).filter(
            starts_at__date__gte=range_start, starts_at__date__lt=range_end,
        )
        if request.studio_access.scope("schedule") != "all":
            minis = minis.filter(assigned_members=request.studio_access.membership)
        if not filter_values["show_cancelled"]:
            minis = minis.exclude(status=MiniSession.Status.CANCELLED)
        minis = filter_resources(minis)
        if filter_values["status"]:
            minis = minis.filter(status=filter_values["status"])
        if not filter_values["show_completed"] and filter_values["status"] != "completed":
            minis = minis.exclude(status="completed")
        if filter_values["status"] == "cancelled":
            # Explicit status takes precedence over inclusion toggles.
            minis = filter_resources(MiniSession.objects.for_photographer(profile).filter(
                starts_at__date__gte=range_start, starts_at__date__lt=range_end, status="cancelled"))
            if request.studio_access.scope("schedule") != "all":
                minis = minis.filter(assigned_members=request.studio_access.membership)
        if filter_values["q"]:
            term = filter_values["q"]
            minis = minis.filter(Q(name__icontains=term) | Q(service__icontains=term) | Q(location__icontains=term))
        if filter_values["session_type"]:
            minis = minis.filter(service=filter_values["session_type"])
        if filter_values["location"]:
            minis = minis.filter(location=filter_values["location"])
        for mini in minis.distinct().prefetch_related("assigned_members__user", "slots__bookings"):
            members = list(mini.assigned_members.all())
            events.append({
                "id": f"mini-{mini.pk}", "mini_id": mini.pk,
                "starts_at": timezone.localtime(mini.starts_at, studio_timezone(profile)),
                "ends_at": timezone.localtime(mini.starts_at, studio_timezone(profile)) + timedelta(minutes=mini.duration_minutes),
                "name": mini.name, "session_type": mini.service or "Mini session",
                "booking_number": "", "location": mini.location,
                "photographer": ", ".join((member.user.full_name or member.user.email) if member.user else member.email for member in members) or owner,
                "status": mini.get_status_display(), "status_key": mini.status, "kind": "mini", "icon": "bi-people",
                "warning": False, "persisted": True, "move_url": "", "all_day": False, "url": "",
                "contact": f"{mini.slots.count()} slots · capacity {mini.capacity_per_slot} each",
                "contact_email": "", "contact_phone": "", "package": mini.service or "Not assigned",
                "contract_status": "Not tracked", "payment_status": "Not tracked", "questionnaire_status": "Not tracked",
                "notes": mini.notes, "client_id": "", "booking_value": "0",
                "member_ids": [member.pk for member in members], "warnings": [],
                "slot_duration": mini.slot_duration_minutes, "slot_count": mini.slot_count,
                "buffer": mini.buffer_minutes, "capacity": mini.capacity_per_slot,
            })

    range_starts_at = parse_local_datetime(profile, range_start.isoformat(), "00:00")
    range_ends_at = parse_local_datetime(profile, range_end.isoformat(), "00:00")
    constraints_queryset = ScheduleConstraint.objects.filter(
        studio=profile, starts_at__lt=range_ends_at, ends_at__gt=range_starts_at,
    ).prefetch_related("assigned_members__user")
    if request.studio_access.scope("schedule") != "all":
        constraints_queryset = constraints_queryset.filter(
            Q(entire_team=True) | Q(assigned_members=request.studio_access.membership)
        ).distinct()
    if filter_values["event_type"] == "booking":
        constraints_queryset = constraints_queryset.none()
    elif filter_values["event_type"]:
        constraints_queryset = constraints_queryset.filter(kind=filter_values["event_type"])
    constraints_queryset = filter_resources(constraints_queryset, constraints=True)
    if filter_values["status"] or filter_values["session_type"]:
        constraints_queryset = constraints_queryset.none()
    if filter_values["q"]:
        constraints_queryset = constraints_queryset.filter(title__icontains=filter_values["q"])
    if filter_values["location"]:
        constraints_queryset = constraints_queryset.filter(kind="vacation") if filter_values["location"] == "Away" else constraints_queryset.none()
    constraint_icons = {"blocked": "bi-slash-circle", "editing": "bi-magic", "vacation": "bi-sun"}
    for constraint in constraints_queryset:
        local_start = timezone.localtime(constraint.starts_at, studio_timezone(profile))
        local_end = timezone.localtime(constraint.ends_at, studio_timezone(profile))
        members = list(constraint.assigned_members.all())
        events.append({
            "id": f"constraint-{constraint.pk}", "constraint_id": constraint.pk,
            "starts_at": local_start, "ends_at": local_end,
            "name": constraint.title, "session_type": constraint.get_kind_display(),
            "booking_number": "", "location": "Away" if constraint.kind == "vacation" else "",
            "photographer": "Entire team" if constraint.entire_team else ", ".join(
                (member.user.full_name or member.email) if member.user else member.email for member in members
            ) or owner,
            "status": "Blocks bookings" if constraint.blocks_booking else "Informational",
            "status_key": "blocking" if constraint.blocks_booking else "informational",
            "kind": constraint.kind, "icon": constraint_icons[constraint.kind], "warning": False,
            "persisted": True, "all_day": constraint.all_day, "url": "",
            "contact": "", "contact_email": "", "contact_phone": "", "package": "",
            "contract_status": "", "payment_status": "", "questionnaire_status": "",
            "notes": constraint.notes, "reason": constraint.reason, "client_id": None,
            "booking_value": "", "member_ids": [member.pk for member in members], "warnings": [],
        })

    action_labels = {
        "booking": ["Open Full Booking", "Contact Client", "Edit Booking", "Reschedule", "Mark Complete", "Create Gallery", "Cancel Booking"],
        "consultation": ["Contact Client", "Edit Consultation", "Reschedule", "Convert to Booking", "Cancel Consultation"],
        "editing": ["Open Gallery", "Edit Time", "Reschedule", "Mark Complete"],
        "blocked": ["Edit Block", "Reschedule", "Remove Block"],
        "vacation": ["Edit Vacation", "Change Dates", "Remove Vacation"],
        "mini": ["Manage Mini Session", "View Registrations", "Edit Session", "Reschedule", "Contact Attendees", "Cancel Session"],
    }
    for index, event in enumerate(events):
        event["drawer_id"] = f"schedule-event-{index}"
        minutes = round((event["ends_at"] - event["starts_at"]).total_seconds() / 60)
        hours, remaining_minutes = divmod(minutes, 60)
        event["duration"] = " ".join(part for part in (
            f"{hours} hr" if hours else "", f"{remaining_minutes} min" if remaining_minutes else "",
        ) if part)
        if event["kind"] in ("booking", "consultation"):
            noun = "Consultation" if event["kind"] == "consultation" else "Booking"
            event["actions"] = [
                *([{"label": "Open Full Booking", "type": "link", "url": event["url"], "priority": "primary", "icon": "bi-arrow-right"}] if event["kind"] == "booking" else []),
                *([{"label": "Contact Client", "type": "link", "url": f'mailto:{event["contact_email"]}', "priority": "workflow", "icon": "bi-envelope"}] if event["contact_email"] else []),
                {"label": f"Edit {noun}", "type": "edit", "priority": "secondary", "icon": "bi-pencil"},
                *([{"label": "Reschedule", "type": "reschedule", "priority": "secondary", "icon": "bi-calendar3"}] if event["status_key"] not in (ClientSession.Status.COMPLETED, ClientSession.Status.CANCELLED) else []),
                *([{"label": "Mark Complete", "type": "post", "url": reverse("photographer_workspace:booking_action", args=[event["id"]]), "value": "mark_complete", "priority": "workflow", "icon": "bi-check2-circle"}] if event["status_key"] in (ClientSession.Status.TENTATIVE, ClientSession.Status.CONFIRMED) else []),
                *([{"label": "Create Gallery", "type": "link", "url": reverse("photographer_workspace:create_gallery"), "priority": "workflow", "icon": "bi-images"}] if event["status_key"] == ClientSession.Status.COMPLETED else []),
                *([{"label": f"Cancel {noun}", "type": "post", "url": reverse("photographer_workspace:booking_action", args=[event["id"]]), "value": "cancel", "priority": "destructive", "icon": "bi-x-circle"}] if event["status_key"] != ClientSession.Status.CANCELLED else []),
            ]
        elif event["kind"] == "mini":
            event["actions"] = [
                {"label": "Edit Mini Session", "type": "edit", "priority": "secondary", "icon": "bi-pencil"},
                *([{"label": "Cancel Mini Session", "type": "post",
                   "url": reverse("photographer_workspace:mini_session_action", args=[event["mini_id"]]),
                   "value": "cancel", "priority": "destructive", "icon": "bi-x-circle"}]
                  if event["status_key"] != MiniSession.Status.CANCELLED else []),
            ]
        else:
            event["actions"] = [
                {"label": f"Edit {event['session_type']}", "type": "edit", "priority": "secondary", "icon": "bi-pencil"},
                {"label": "Remove", "type": "post",
                 "url": reverse("photographer_workspace:constraint_action", args=[event["constraint_id"]]),
                 "value": "delete", "priority": "destructive", "icon": "bi-trash"},
            ]

    # Keep the schedule's operational summary intentionally narrow: what is next
    # today, the next confirmed shoots, and only issues that need intervention.
    now = timezone.localtime()
    todays_schedule = sorted(
        (event for event in events if event["starts_at"].date() == today and event["ends_at"] >= now),
        key=lambda event: event["starts_at"],
    )[:5]
    if todays_schedule:
        todays_schedule[0]["is_next"] = True

    upcoming_shoots = sorted(
        (
            event for event in events
            if event["kind"] in ("booking", "mini")
            and event["status"].casefold() == "confirmed"
            and event["starts_at"] >= now
        ),
        key=lambda event: event["starts_at"],
    )[:5]
    for event in upcoming_shoots:
        event["preparation_incomplete"] = any((
            event["contract_status"] != "Signed",
            event["payment_status"] != "Paid",
            event["questionnaire_status"] != "Complete",
            event["location"] in ("", "Location not set"),
            not event["photographer"],
        ))

    alert_icons = {
        "Scheduling conflict": "bi-calendar2-x",
        "Travel time may be insufficient": "bi-car-front",
        "Contract not signed": "bi-file-earmark-x",
        "Retainer unpaid": "bi-credit-card",
        "Questionnaire incomplete": "bi-clipboard-x",
    }
    scheduling_alerts = []
    for event in events:
        for warning in event["warnings"]:
            if len(scheduling_alerts) == 5:
                break
            scheduling_alerts.append({
                "title": warning,
                "event": event["name"],
                "when": event["starts_at"],
                "icon": alert_icons.get(warning, "bi-exclamation-triangle"),
                "drawer_id": event["drawer_id"],
            })

    events_by_date = {}
    for event in events:
        event_day = event["starts_at"].date()
        final_day = (event["ends_at"] - timedelta(microseconds=1)).date()
        while event_day <= final_day:
            events_by_date.setdefault(event_day, []).append(event)
            event_day += timedelta(days=1)

    agenda_groups = []
    for event_date in sorted(events_by_date):
        if event_date == today:
            relative_label = "Today"
        elif event_date == today + timedelta(days=1):
            relative_label = "Tomorrow"
        else:
            relative_label = "Upcoming"
        agenda_groups.append({
            "date": event_date,
            "relative_label": relative_label,
            "events": events_by_date[event_date],
        })

    sort = request.GET.get("sort", "date")
    sort_options = {
        "date": lambda event: event["starts_at"],
        "date_desc": lambda event: event["starts_at"],
        "client": lambda event: event["name"].casefold(),
        "status": lambda event: event["status"].casefold(),
        "booking": lambda event: event["booking_number"],
    }
    if sort not in sort_options:
        sort = "date"
    booking_events = [event for event in events if event["kind"] == "booking" and event["status"].casefold() in ("confirmed", "tentative")]
    booking_events.sort(key=sort_options[sort], reverse=sort == "date_desc")
    booking_page = Paginator(booking_events, 10).get_page(request.GET.get("page", 1))
    list_query_values = [(key, value) for key, value in filter_values.items() if value]
    list_query_values.extend((("view", "list"), ("date", selected_date.isoformat()), ("sort", sort)))
    list_query = urlencode(list_query_values)

    calendar_weeks = []
    for week in Calendar(firstweekday=0).monthdatescalendar(selected_date.year, selected_date.month):
        calendar_weeks.append([
            {
                "date": day,
                "in_month": day.month == selected_date.month,
                "is_today": day == today,
                "events": events_by_date.get(day, []),
            }
            for day in week
        ])

    context = _dashboard_context(request, "calendar", "Schedule")
    context.update({
        "schedule_view": view,
        "schedule_view_label": view_labels[view],
        "schedule_views": view_labels.items(),
        "selected_date": selected_date,
        "today": today,
        "date_range_label": date_range_label,
        "previous_date": previous_date,
        "next_date": next_date,
        "calendar_weeks": calendar_weeks,
        "schedule_events": events,
        "week_days": [{"date": range_start + timedelta(days=offset), "events": events_by_date.get(range_start + timedelta(days=offset), [])} for offset in range((range_end - range_start).days)],
        "agenda_groups": agenda_groups,
        "booking_page": booking_page,
        "booking_sort": sort,
        "list_query": list_query,
        "filter_values": filter_values,
        "session_type_options": session_types,
        "location_options": locations,
        "event_type_options": [("booking", "Bookings"), ("consultation", "Consultations"), ("editing", "Editing"), ("blocked", "Blocked Time"), ("vacation", "Vacation"), ("mini", "Mini Sessions")],
        "event_form_types": [("booking", "Booking", "bi-camera"), ("consultation", "Consultation", "bi-chat-square-text"), ("editing", "Editing Time", "bi-magic"), ("blocked", "Blocked Time", "bi-slash-circle"), ("vacation", "Vacation", "bi-sun"), ("mini", "Mini Session", "bi-people")],
        "booking_clients": scope_assigned(Client.objects.all(), request.studio_access).order_by("first_name", "last_name"),
        "schedule_members": StudioMembership.objects.filter(
            studio=profile, status=StudioMembership.Status.ACTIVE
        ).select_related("user").order_by("user__first_name", "user__last_name", "invitation_first_name"),
        "studio_timezone": str(studio_timezone(profile)),
        "booking_status_options": ClientSession.Status.choices,
        "active_filter_count": sum(bool(value) for key, value in filter_values.items() if key not in ("scope",)) + (filter_values["scope"] == "me"),
        "filter_panel_count": sum(bool(filter_values[key]) for key in (
            "member", "session_type", "status", "event_type", "location",
            "availability", "show_completed", "show_cancelled",
        )),
        "filter_query": filter_query,
        "todays_schedule": todays_schedule,
        "upcoming_shoots": upcoming_shoots,
        "scheduling_alerts": scheduling_alerts,
        "schedule_state": request.GET.get("state") if request.GET.get("state") in {"loading", "error"} else "ready",
    })
    return render(request, "photographer_workspace/bookings/schedule.html", context)


@photographer_workspace_required
@require_POST
def reschedule_session(request, pk):
    if not request.studio_access.allows_action("bookings.update"):
        raise PermissionDenied
    """Validate and atomically move one studio-owned booking."""
    import json

    profile = request.studio
    session = get_object_or_404(scope_assigned(ClientSession.objects.all(), request.studio_access), pk=pk)
    if request.studio_access.scope("schedule") != "all" and not session.assigned_members.filter(pk=request.studio_access.membership.pk).exists():
        raise PermissionDenied
    try:
        payload = json.loads(request.body or "{}")
        starts_at = datetime.fromisoformat(payload["starts_at"].replace("Z", "+00:00"))
        if timezone.is_naive(starts_at):
            from .schedule_time import wall_time
            starts_at = wall_time(starts_at.isoformat(), studio_timezone(profile))
        duration = int(payload.get("duration_minutes", session.duration_minutes))
        if duration < 30 or duration > 1440 or duration % 15:
            raise ValueError
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return JsonResponse({"error": "Enter a valid start time and a duration in 15-minute increments."}, status=400)

    local_start = timezone.localtime(starts_at, studio_timezone(profile))
    from datetime import timezone as utc
    end = starts_at.astimezone(utc.utc) + timedelta(minutes=duration)
    member_ids = set(session.assigned_members.values_list("pk", flat=True))
    result = availability_for(studio=profile, starts_at=starts_at, duration_minutes=duration,
                              member_ids=member_ids, exclude_pk=session.pk)
    conflicts = []
    for other in result["conflicts"]:
        conflict_start = timezone.localtime(other.starts_at)
        conflict_time = conflict_start.strftime("%I:%M %p").lstrip("0")
        if request.studio_access.scope("bookings") != "all":
            conflicts.append("Unavailable during this time")
        else:
            conflicts.append(f"{other.client} · {conflict_start:%b} {conflict_start.day}, {conflict_time}")
    checks = [
        {"key": "conflict", "label": "Booking conflicts", "ok": not conflicts, "detail": "No overlapping bookings" if not conflicts else ", ".join(conflicts)},
        {"key": "availability", "label": "Photographer availability", "ok": result["working_hours_ok"], "detail": "Within configured working hours" if result["working_hours_ok"] else "Outside the photographer's configured working hours"},
    ]
    checks.append({"key": "personal_availability", "label": "Personal availability",
                   "ok": not result.get("private_unavailable", False),
                   "detail": "Unavailable during this time" if result.get("private_unavailable") else "No additional availability conflict"})
    blocking = not result["available"]
    response = {"starts_at": local_start.isoformat(), "ends_at": timezone.localtime(end).isoformat(),
                "checks": checks, "blocking": blocking}
    if payload.get("preview", True):
        return JsonResponse(response)
    if blocking:
        return JsonResponse(response | {"error": "Resolve booking conflicts or working hours before saving."}, status=409)
    with transaction.atomic():
        from .schedule_mutations import lock_editable_schedule_record, ensure_material_change_allowed
        locked = lock_editable_schedule_record(request, ClientSession, session.pk)
        try:
            ensure_material_change_allowed(locked, {"starts_at": starts_at, "duration_minutes": duration})
        except ValidationError as exc:
            return JsonResponse({"error": exc.messages[0]}, status=409)
        locked_members = set(locked.assigned_members.values_list("pk", flat=True))
        locked_result = availability_for(
            studio=profile, starts_at=starts_at, duration_minutes=duration,
            member_ids=locked_members, exclude_pk=locked.pk, lock=True,
        )
        if not locked_result["available"]:
            return JsonResponse(response | {"blocking": True, "error": "The slot became unavailable. Refresh and choose another time."}, status=409)
        before = {"starts_at": locked.starts_at.isoformat(), "duration_minutes": locked.duration_minutes}
        if hasattr(locked, "platform_booking"):
            return JsonResponse({"error": "Cancel and request a new marketplace booking to change the agreed time."}, status=409)
        locked.starts_at, locked.duration_minutes = starts_at, duration
        locked.save(update_fields=("starts_at", "duration_minutes", "updated_at"))
        after = {"starts_at": locked.starts_at.isoformat(), "duration_minutes": locked.duration_minutes}
        if before != after:
            ClientActivity.objects.create(
                photographer=profile, actor=request.user, client=locked.client, booking=locked,
                event_type=ClientActivity.EventType.BOOKING_RESCHEDULED,
                description=f"{locked.session_type} was rescheduled.",
                metadata={"changes": {key: {"before": before[key], "after": after[key]} for key in before if before[key] != after[key]}},
            )
    # No booking-notification delivery service is wired to this endpoint.
    return JsonResponse(response | {"saved": True, "notified": False})


@photographer_workspace_required
@require_POST
@transaction.atomic
def booking_action(request, pk):
    """Apply the state transitions supported by the schedule inspector."""
    from .schedule_mutations import lock_editable_schedule_record
    session = lock_editable_schedule_record(request, ClientSession, pk)
    if request.studio_access.scope("schedule") != "all" and not session.assigned_members.filter(pk=request.studio_access.membership.pk).exists():
        raise PermissionDenied
    action = request.POST.get("action")
    from .route_permissions import require_dispatch_action
    if request.studio_access.membership is not None:
        require_dispatch_action(request.studio_access, "schedule", action, {"confirm":"update","mark_complete":"update","cancel":"update"})
        require_dispatch_action(request.studio_access, "bookings", action, {"confirm":"update","mark_complete":"update","cancel":"update"})
    if action == "confirm" and hasattr(session, "platform_booking"):
        from apps.marketplace.booking_approval import confirm_booking
        from django.core.exceptions import ValidationError
        try:
            confirm_booking(session, actor=request.user)
            messages.success(request, "Booking confirmed.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        return redirect("photographer_workspace:booking_detail", pk=session.pk)
    if action == "mark_complete" and session.status in (ClientSession.Status.TENTATIVE, ClientSession.Status.CONFIRMED) and (not hasattr(session, "platform_booking") or session.status == ClientSession.Status.CONFIRMED):
        session.status = ClientSession.Status.COMPLETED
        session.save(update_fields=("status", "updated_at"))
        messages.success(request, f"{session.session_type} for {session.client} marked complete.")
    elif action == "cancel" and session.status != ClientSession.Status.CANCELLED:
        session.status = ClientSession.Status.CANCELLED
        session.cancelled_at = timezone.now()
        session.cancellation_reason = request.POST.get("reason", "").strip()[:500]
        session.save(update_fields=("status", "cancelled_at", "cancellation_reason", "updated_at"))
        ClientActivity.objects.create(
            photographer=request.studio, actor=request.user, client=session.client, booking=session,
            event_type=ClientActivity.EventType.BOOKING_CANCELLED,
            description=f"{session.session_type} was cancelled.",
            metadata={"reason": session.cancellation_reason},
        )
        messages.success(request, f"{session.session_type} for {session.client} cancelled.")
    else:
        messages.error(request, "That booking action is not available in its current state.")
    return redirect("photographer_workspace:schedule")


@photographer_workspace_required
@require_POST
def mini_slot_book(request, pk):
    """Atomically assign a workspace client without exceeding persisted slot capacity."""
    profile = request.studio
    client = get_object_or_404(scope_assigned(Client.objects.all(), request.studio_access), pk=request.POST.get("client"))
    with transaction.atomic():
        from .schedule_mutations import refreshed_schedule_access
        refreshed_schedule_access(request, operations=("schedule.create",))
        client = get_object_or_404(scope_assigned(Client.objects.all(), request.studio_access), pk=client.pk)
        slot = get_object_or_404(
            MiniSessionSlot.objects.select_for_update().select_related("mini_session"),
            pk=pk, mini_session__photographer=profile, mini_session__status=MiniSession.Status.ACTIVE,
            cancelled_at__isnull=True,
        )
        if (request.studio_access.scope("schedule") != "all" and
                not slot.mini_session.assigned_members.filter(pk=request.studio_access.membership.pk).exists()):
            raise PermissionDenied
        if slot.bookings.filter(cancelled_at__isnull=True).count() >= slot.mini_session.capacity_per_slot:
            return JsonResponse({"ok": False, "error": "This mini-session slot is full."}, status=409)
        booking, created = MiniSessionSlotBooking.objects.get_or_create(
            photographer=profile, slot=slot, client=client,
        )
        if not created and booking.cancelled_at is None:
            return JsonResponse({"ok": False, "error": "This client is already booked into the slot."}, status=409)
        if not created:
            booking.cancelled_at = None
            booking.save(update_fields=("cancelled_at",))
    return JsonResponse({"ok": True}, status=201)


@photographer_workspace_required
@require_POST
@transaction.atomic
def mini_session_action(request, pk):
    if request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "schedule", request.POST.get("action"), {"cancel":"update"})
    from .schedule_mutations import lock_editable_schedule_record
    mini = lock_editable_schedule_record(request, MiniSession, pk)
    action = request.POST.get("action")
    if action == "cancel":
        now = timezone.now()
        with transaction.atomic():
            mini.status = MiniSession.Status.CANCELLED
            mini.cancelled_at = now
            mini.save(update_fields=("status", "cancelled_at", "updated_at"))
            MiniSessionSlotBooking.objects.filter(
                photographer=request.studio, slot__mini_session=mini, cancelled_at__isnull=True,
            ).update(cancelled_at=now)
        messages.success(request, "Mini session and its active slot bookings cancelled.")
    else:
        return HttpResponseBadRequest("Unsupported mini-session action.")
    return redirect("photographer_workspace:schedule")


@photographer_workspace_required
@require_POST
@transaction.atomic
def constraint_action(request, pk):
    if request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "schedule", request.POST.get("action"), {"delete":"delete"})
    """Delete a studio-scoped schedule constraint with role/resource enforcement."""
    if not request.studio_access.allows("schedule"):
        raise PermissionDenied
    from .schedule_mutations import lock_editable_schedule_record
    constraint = lock_editable_schedule_record(request, ScheduleConstraint, pk, operation="delete")
    if request.studio_access.scope("schedule") != "all":
        membership = request.studio_access.membership
        if constraint.entire_team or not constraint.assigned_members.filter(pk=membership.pk).exists():
            raise PermissionDenied
    if request.POST.get("action") != "delete":
        return HttpResponseBadRequest("Unsupported schedule action.")
    constraint.delete()
    messages.success(request, "Schedule event removed. The time is available again.")
    return redirect("photographer_workspace:schedule")


@photographer_workspace_required
@require_GET
def analytics_overview(request):
    """Render owner-scoped analytics directly from operational records."""
    if not request.studio_access.allows_view("financials"):
        raise PermissionDenied("This report includes financial data.")
    context = _dashboard_context(request, "analytics", "Analytics")
    context.update(build_analytics_overview(request.studio, request.GET, request.path))
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="lumispixel-analytics.csv"'
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(("LumisPixel analytics report", context["start"], context["end"]))
        writer.writerow(("Metric", "Selected period", "Comparison", "Change", "Definition", "Source workspace"))
        for metric in context["analytics_metrics"]:
            writer.writerow((metric["label"], metric["value"], metric["previous_value"], metric["change"], metric["tooltip"], metric["url"]))
        return response
    context["analytics_state"] = request.GET.get("state") if request.GET.get("state") in {"loading", "error", "permission", "empty"} else "ready"
    return render(request, "photographer_workspace/analytics/overview.html", context)


@photographer_workspace_required
@require_GET
def financial_overview(request):
    """Render date-scoped financial metrics from the reporting selector."""
    range_options = [
        ("this_month", "This month"),
        ("last_month", "Last month"),
        ("this_quarter", "This quarter"),
        ("this_year", "This year"),
        ("all_time", "All time"),
    ]
    range_key = request.GET.get("range", "this_month")
    if range_key not in {value for value, _ in range_options}:
        range_key = "this_month"
    page_state = request.GET.get("state", "empty")
    if page_state not in {"loading", "empty", "error"}:
        page_state = "empty"
    context = _dashboard_context(request, "financial_overview", "Financial Overview")
    profile = request.studio
    summary = financial_summary(profile, range_key, getattr(profile, "default_currency", "USD"))
    analytics = financial_analytics(profile, range_key, getattr(profile, "default_currency", "USD"))
    operations_state = request.GET.get("operations_state", "ready")
    if operations_state not in {"ready", "loading", "error"}:
        operations_state = "ready"
    operations = financial_operations(profile, getattr(profile, "default_currency", "USD"))
    activity_type = request.GET.get("activity_type", "")
    if activity_type not in TYPE_MAP:
        activity_type = ""
    activity_state = request.GET.get("activity_state", "ready")
    if activity_state not in {"ready", "loading", "error", "permission"}:
        activity_state = "ready"
    activity = financial_activity(profile, range_key, request.GET.get("page", 1), activity_type,
                                  getattr(profile, "default_currency", "USD"))
    context.update({"financial_state": page_state, "range_key": range_key, "range_options": range_options,
                    "financial_metrics": summary["cards"], "financial_has_activity": summary["has_activity"],
                    "financial_analytics": analytics, "financial_operations": operations,
                    "financial_operations_state": operations_state, "financial_activity": activity,
                    "financial_activity_state": activity_state})
    return render(request, "photographer_workspace/financial/overview.html", context)


@photographer_workspace_required
@require_GET
def growth_overview(request):
    """Render the responsive Growth workspace shell and its page-level states."""
    range_options = [
        ("last_30_days", "Last 30 days"),
        ("last_90_days", "Last 90 days"),
        ("this_quarter", "This quarter"),
        ("this_year", "This year"),
        ("all_time", "All time"),
    ]
    range_key = request.GET.get("range", "last_30_days")
    if range_key not in {value for value, _ in range_options}:
        range_key = "last_30_days"
    page_state = request.GET.get("state", "ready")
    if page_state not in {"ready", "loading", "empty", "permission", "error"}:
        page_state = "ready"
    context = _dashboard_context(request, "growth", "Growth Overview")
    metrics = growth_summary(request.studio, range_key,
                             getattr(request.studio, "default_currency", "USD"))
    for card in metrics["cards"]:
        card["url"] = f'{card["url"]}?range={range_key}'
    source_sort = request.GET.get("source_sort", "leads")
    currency = getattr(request.studio, "default_currency", "USD")
    source_metric = request.GET.get("source_metric", "booking_value")
    show_all_sources = request.GET.get("show_all_sources") == "1"
    section_states = {}
    for section in ("funnel", "sources", "services", "reviews", "activity"):
        state = request.GET.get(f"{section}_state", "ready")
        section_states[section] = state if state in {"ready", "loading", "empty", "error", "permission"} else "ready"
    context.update({
        "growth_state": page_state,
        "range_key": range_key,
        "range_options": range_options,
        "compare_previous": request.GET.get("compare") == "1",
        "growth_metrics": metrics["cards"],
        "funnel_stages": [stage | {"url": f'{stage["url"]}&range={range_key}'}
                          for stage in lead_funnel(request.studio, range_key, currency)],
        "source_rows": lead_source_performance(request.studio, range_key, currency, source_sort),
        "source_sort": source_sort,
        "source_chart": booking_value_by_source(request.studio, range_key, source_metric,
                                                 show_all_sources, currency),
        "show_all_sources": show_all_sources,
        "service_rows": service_performance(request.studio, range_key, currency),
        "section_states": section_states,
        "reviews": reputation_summary(request.studio, range_key),
        "referrals": referral_summary(request.studio, range_key, currency),
        "retention": retention_summary(request.studio, range_key, currency),
        "opportunities": growth_opportunities(request.studio,
                                                request.GET.get("show_all_opportunities") == "1"),
        "recent_growth_activity": recent_growth_activity(request.studio),
        "recent_campaigns": GrowthCampaign.objects.for_photographer(request.studio)[:5],
    })
    return render(request, "photographer_workspace/growth/overview.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def growth_action(request):
    """Create deliberately small, studio-scoped growth records."""
    profile = request.studio
    action = request.GET.get("action") or request.POST.get("action")
    allowed = {"reviews", "referral", "import", "campaign"}
    if action not in allowed:
        return redirect("photographer_workspace:growth")
    completed_bookings = (ClientSession.objects.for_photographer(profile)
                          .filter(status=ClientSession.Status.COMPLETED)
                          .select_related("client").order_by("-starts_at"))
    if request.method == "POST":
        if action == "reviews":
            booking_ids = {value for value in request.POST.getlist("bookings") if value.isdigit()}
            bookings = completed_bookings.filter(pk__in=booking_ids)
            created = 0
            with transaction.atomic():
                for booking in bookings:
                    review_request, was_created = ReviewRequest.objects.get_or_create(
                        photographer=profile, booking=booking,
                        defaults={"client": booking.client, "message": request.POST.get("message", "")[:500],
                                  "status": ReviewRequest.Status.SENT, "sent_at": timezone.now()})
                    if was_created:
                        created += 1
                        ClientActivity.objects.create(
                            photographer=profile, client=booking.client,
                            event_type=ClientActivity.EventType.EMAIL_SENT,
                            description="Review request sent.",
                            metadata={"growth_event": "review_request", "review_request_id": review_request.pk,
                                      "booking_id": booking.pk})
            if not booking_ids:
                messages.error(request, "Select at least one completed booking.")
            elif not created:
                messages.info(request, "Those bookings already have review requests; no duplicates were sent.")
            else:
                messages.success(request, f"Created {created} review request{'s' if created != 1 else ''}.")
                return redirect(f'{reverse("photographer_workspace:growth")}?range={request.POST.get("range", "last_30_days")}#reviews')
        elif action == "referral":
            referral_type = request.POST.get("referral_type")
            if referral_type not in ReferralLink.ReferralType.values:
                messages.error(request, "Select a valid referral type.")
            else:
                client = Client.objects.for_photographer(profile).filter(pk=request.POST.get("client")).first()
                campaign = GrowthCampaign.objects.for_photographer(profile).filter(pk=request.POST.get("campaign")).first()
                code = secrets.token_urlsafe(9).replace("_", "").replace("-", "")
                link = ReferralLink.objects.create(
                    photographer=profile, label=request.POST.get("label", "Referral link")[:150], code=code,
                    referral_type=referral_type, referrer_name=request.POST.get("referrer_name", "")[:150],
                    client=client, campaign=campaign, status=request.POST.get("status")
                    if request.POST.get("status") in ReferralLink.Status.values else ReferralLink.Status.ACTIVE)
                messages.success(request, "Referral link created. Copy it from the referrals section.")
                return redirect(f'{reverse("photographer_workspace:growth")}?range={request.POST.get("range", "last_30_days")}#referrals')
        elif action == "campaign":
            name = request.POST.get("name", "").strip()
            if not name:
                messages.error(request, "Campaign name is required.")
            else:
                GrowthCampaign.objects.create(
                    photographer=profile, name=name[:150], campaign_type=request.POST.get("campaign_type", "")[:80],
                    status=request.POST.get("status") if request.POST.get("status") in GrowthCampaign.Status.values else GrowthCampaign.Status.DRAFT,
                    start_date=request.POST.get("start_date") or None, end_date=request.POST.get("end_date") or None,
                    target_audience=request.POST.get("target_audience", "")[:200], channel=request.POST.get("channel", "")[:80],
                    tracking_link=request.POST.get("tracking_link", ""), spend=request.POST.get("spend") or None,
                    notes=request.POST.get("notes", ""))
                messages.success(request, "Campaign record created.")
                return redirect(f'{reverse("photographer_workspace:growth")}?range={request.POST.get("range", "last_30_days")}#campaigns')
        else:
            upload = request.FILES.get("file")
            if not upload:
                messages.error(request, "Choose a CSV file to import.")
            else:
                rows = csv.DictReader(io.StringIO(upload.read().decode("utf-8-sig")))
                leads = [Lead(photographer=profile, first_name=(row.get("first_name") or "").strip(),
                              last_name=(row.get("last_name") or "").strip(), email=(row.get("email") or "").strip(),
                              phone=(row.get("phone") or "").strip(), lead_source=(row.get("lead_source") or "Import").strip())
                         for row in rows if (row.get("first_name") or row.get("email"))]
                Lead.objects.bulk_create(leads, batch_size=500)
                messages.success(request, f"Imported {len(leads)} lead{'s' if len(leads) != 1 else ''}.")
                return redirect(f'{reverse("photographer_workspace:growth")}?range={request.POST.get("range", "last_30_days")}#lead-funnel')
    range_key = request.GET.get("range") or request.POST.get("range") or "last_30_days"
    context = _dashboard_context(request, "growth", "Promote your business")
    context.update({"growth_action": action, "range_key": range_key,
                    "eligible_bookings": completed_bookings.exclude(review_requests__isnull=False),
                    "selected_booking_ids": request.POST.getlist("bookings"),
                    "review_message": request.POST.get("message", "Thank you for choosing our studio. We’d appreciate a quick review of your experience."),
                    "clients": Client.objects.for_photographer(profile).order_by("first_name", "last_name"),
                    "campaigns": GrowthCampaign.objects.for_photographer(profile),
                    "referral_types": ReferralLink.ReferralType.choices, "referral_statuses": ReferralLink.Status.choices,
                    "campaign_statuses": GrowthCampaign.Status.choices})
    return render(request, "photographer_workspace/growth/action.html", context)


@photographer_workspace_required
@require_GET
def growth_export(request):
    """Export all date-scoped growth sections as a portable CSV report."""
    profile, range_key = request.studio, request.GET.get("range", "last_30_days")
    if range_key not in {"last_30_days", "last_90_days", "this_quarter", "this_year", "all_time"}:
        range_key = "last_30_days"
    currency = getattr(profile, "default_currency", "USD")
    output = io.StringIO(); writer = csv.writer(output)
    writer.writerow(["LumisPixel growth report", range_key]); writer.writerow([])
    writer.writerow(["Key metric", "Value"])
    for card in growth_summary(profile, range_key, currency)["cards"]:
        writer.writerow([card["title"], card["formatted_value"]])
    sections = [("Funnel stages", lead_funnel(profile, range_key, currency), ["label", "count", "overall_rate", "formatted_value"]),
                ("Source performance", lead_source_performance(profile, range_key, currency), ["source", "leads", "bookings", "conversion_rate", "formatted_booking_value"]),
                ("Service performance", service_performance(profile, range_key, currency), ["service", "leads", "bookings", "conversion_rate", "formatted_value"])]
    for title, rows, fields in sections:
        writer.writerow([]); writer.writerow([title]); writer.writerow(fields)
        for row in rows: writer.writerow([row.get(field, "") for field in fields])
    for title, data in (("Reviews", reputation_summary(profile, range_key)), ("Referrals", referral_summary(profile, range_key, currency)), ("Retention", retention_summary(profile, range_key, currency))):
        writer.writerow([]); writer.writerow([title]);
        for key, value in data.items():
            if not isinstance(value, (list, dict)): writer.writerow([key, value])
    response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="lumispixel-growth-{range_key}.csv"'
    return response


@photographer_workspace_required
@require_GET
def financial_transactions(request):
    """Render the unified, date-scoped financial transactions workspace shell."""
    range_options = [
        ("this_month", "This month"),
        ("last_month", "Last month"),
        ("this_quarter", "This quarter"),
        ("this_year", "This year"),
        ("all_time", "All time"),
    ]
    range_key = request.GET.get("range", "this_month")
    if range_key not in {value for value, _ in range_options}:
        range_key = "this_month"
    page_state = request.GET.get("state", "ready")
    if page_state not in {"ready", "loading", "empty", "permission", "error", "export_error", "action_error"}:
        page_state = "ready"

    view_options = [
        ("all", "All activity"), ("invoices", "Invoices"), ("payments", "Payments"),
        ("refunds", "Refunds"), ("credits", "Credits"), ("overdue", "Overdue"),
    ]
    view_key = request.GET.get("view", "all")
    if view_key not in {value for value, _ in view_options}:
        view_key = "all"
    filter_definitions = [
        ("q", "Search"), ("range", "Date"), ("status", "Status"), ("record_type", "Type"),
        ("client", "Client"), ("booking", "Booking"), ("payment_method", "Payment method"),
        ("amount_min", "Minimum"), ("amount_max", "Maximum"), ("currency", "Currency"),
        ("created_by", "Created by"), ("source", "Source"), ("due_from", "Due from"),
        ("due_to", "Due to"), ("paid_from", "Paid from"), ("paid_to", "Paid to"),
    ]
    selected_filters = {key: request.GET.get(key, "").strip() for key, _ in filter_definitions}
    # The default date window is useful context, but is not presented as an active filter.
    active_filters = []
    for key, label in filter_definitions:
        value = selected_filters[key]
        if not value or (key == "range" and value == "this_month"):
            continue
        query = request.GET.copy()
        query.pop(key, None)
        active_filters.append({"key": key, "label": label, "value": dict(range_options).get(value, value),
                               "remove_url": f"?{query.urlencode()}" if query else "?"})
    preserved_query = request.GET.copy()
    preserved_query.pop("view", None)
    views = []
    for value, label in view_options:
        query = preserved_query.copy()
        if value != "all":
            query["view"] = value
        views.append({"value": value, "label": label, "active": value == view_key,
                      "url": f"?{query.urlencode()}" if query else "?"})

    profile = request.studio
    currency = getattr(profile, "default_currency", "USD")
    summary = financial_summary(profile, range_key, currency)
    values = summary["values"]
    summary_items = [
        {"label": "Total Revenue", "value": format_currency(values["net_revenue"], currency), "icon": "bi-graph-up-arrow"},
        {"label": "Payments Received", "value": format_currency(values["collected"], currency), "icon": "bi-cash-coin"},
        {"label": "Outstanding Balance", "value": format_currency(values["outstanding"], currency), "icon": "bi-hourglass-split"},
        {"label": "Refunded", "value": format_currency(values["refunds"], currency), "icon": "bi-arrow-counterclockwise"},
    ]
    records = transaction_records(profile, selected_filters, view_key, request.GET.get("page", 1),
                                  request.GET.get("page_size", 25), request.GET.get("sort", "date"),
                                  request.GET.get("direction", "desc"), currency)
    if page_state == "ready" and not records["total"]:
        page_state = "empty"
    context = _dashboard_context(request, "transactions", "Transactions")
    clear_query = request.GET.copy()
    for key, _ in filter_definitions:
        clear_query.pop(key, None)
    sort_links = {}
    for key in ("date", "amount", "client", "reference", "status"):
        query = request.GET.copy()
        query["sort"] = key
        query["direction"] = "asc" if records["sort"] == key and records["direction"] == "desc" else "desc"
        query.pop("page", None)
        sort_links[key] = f"?{query.urlencode()}"
    page_query = request.GET.copy()
    page_query.pop("page", None)
    context.update({
        "range_key": range_key,
        "range_options": range_options,
        "transaction_state": page_state,
        "transaction_summary": summary_items,
        "transaction_has_activity": summary["has_activity"],
        "transaction_views": views,
        "transaction_view": view_key,
        "selected_filters": selected_filters,
        "active_filters": active_filters,
        "active_filter_count": len(active_filters),
        "clear_filters_url": f"?{clear_query.urlencode()}" if clear_query else "?",
        "transaction_records": records,
        "sort_links": sort_links,
        "page_query": page_query.urlencode(),
        "transaction_filter_clients": Client.objects.for_photographer(profile).order_by("first_name", "last_name"),
        "transaction_filter_bookings": ClientSession.objects.for_photographer(profile).exclude(session_type="").order_by("session_type").values_list("session_type", flat=True).distinct(),
        "financial_clients": Client.objects.for_photographer(profile).filter(status=Client.Status.ACTIVE),
        "financial_invoices": ClientInvoice.objects.for_photographer(profile).select_related("client").exclude(status__in=[ClientInvoice.Status.DRAFT, ClientInvoice.Status.VOID, ClientInvoice.Status.PAID]),
        "refundable_payments": [
            {"payment": payment, "remaining": payment.amount - (payment.refunds.filter(status=PaymentRefund.Status.COMPLETED).aggregate(total=Sum("amount"))["total"] or Decimal("0.00"))}
            for payment in InvoicePayment.objects.for_photographer(profile).filter(status=InvoicePayment.Status.COMPLETED).select_related("invoice__client")
        ],
        "payment_methods": InvoicePayment.Method.choices,
        "today": timezone.localdate(),
        "export_columns": EXPORT_COLUMNS,
    })
    return render(request, "photographer_workspace/financial/transactions.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def financial_transaction_export(request):
    """Export the current owner-scoped view or an explicit owner-scoped selection."""
    profile = request.studio
    filter_keys = ("q", "range", "status", "record_type", "client", "booking", "payment_method",
                   "amount_min", "amount_max", "currency", "created_by", "source", "due_from",
                   "due_to", "paid_from", "paid_to")
    filters = {key: request.GET.get(key, "").strip() for key in filter_keys}
    records = transaction_records(profile, filters, request.GET.get("view", "all"), 1, 25,
                                  request.GET.get("sort", "date"), request.GET.get("direction", "desc"),
                                  getattr(profile, "default_currency", "USD"), paginate=False)["rows"]
    try:
        selected = request.POST.getlist("records") if request.method == "POST" else []
        if selected:
            # Resolve first to enforce studio isolation even if an id is outside the current view.
            selected_objects(profile, selected)
            by_id = {row["id"]: row for row in transaction_records(
                profile, {"range": "all_time"}, "all", 1, 25, "date", "desc",
                getattr(profile, "default_currency", "USD"), paginate=False)["rows"]}
            records = [by_id[value] for value in selected if value in by_id]
        payload = csv_bytes(records, request.POST.getlist("columns") or request.GET.getlist("columns"))
    except ValidationError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    response = HttpResponse(payload, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="lumispixel-financial-records.csv"'
    return response


@photographer_workspace_required
@require_POST
@transaction.atomic
def financial_transaction_bulk(request):
    """Validate the complete selection before performing a bulk mutation or download."""
    values, action = request.POST.getlist("records"), request.POST.get("action", "")
    from .route_permissions import require_dispatch_action
    from .schedule_mutations import refreshed_schedule_access
    refreshed_schedule_access(request)
    access = request.studio_access
    if not access.allows_view("financials"):
        raise PermissionDenied
    mapping = {"capabilities": "view", "download": "view", "export": "view", "note": "update", "remind": "update", "mark_sent": "update", "void": "update"}
    if access.membership is not None:
        require_dispatch_action(access, "financials", action, mapping)
    try:
        rows = selected_objects(request.studio, values)
        if action == "capabilities":
            return JsonResponse({"actions": [item for item in available_actions(rows) if access.allows_action("financials." + mapping[item])]})
        if action == "download":
            payload = invoice_zip(request.studio, values, lambda invoice:
                render_to_string("photographer_workspace/invoices/print.html", {"invoice": invoice}))
            response = HttpResponse(payload, content_type="application/zip")
            response["Content-Disposition"] = 'attachment; filename="lumispixel-invoices.zip"'
            return response
        count = run_bulk_action(request.studio, values, action, request.POST.get("note", ""))
        return JsonResponse({"ok": True, "count": count})
    except ValidationError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


def _action_errors(exc):
    if hasattr(exc, "message_dict"):
        return {key: values[0] for key, values in exc.message_dict.items()}
    return {"form": str(exc)}


@photographer_workspace_required
@require_POST
@transaction.atomic
def financial_action(request, action):
    from .schedule_mutations import refreshed_schedule_access
    refreshed_schedule_access(request)
    if request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "financials", action, {"payment":"create","refund":"create","credit":"create","credit_apply":"create"})
        if action == "credit_apply" and not request.studio_access.allows_action("financials.update"):
            raise PermissionDenied
    if not request.studio_access.allows_view("financials"):
        return HttpResponse(status=403)
    """Run a confirmed financial mutation and return refresh targets to the client."""
    from .financial_actions import use_credit
    handlers = {"payment": record_payment, "refund": issue_refund, "credit": add_credit, "credit_apply": use_credit}
    if action not in handlers:
        return JsonResponse({"error": "Unknown financial action."}, status=404)
    if request.POST.get("confirmed") != "yes":
        return JsonResponse({"errors": {"confirmation": "Confirm this financial action before continuing."}}, status=400)
    try:
        if action == "payment":
            from .financial_actions import save_payment_draft
            invoice = get_object_or_404(ClientInvoice.objects.for_photographer(request.studio), pk=request.POST.get("invoice"), client_id=request.POST.get("client"))
            draft = save_payment_draft(request.studio, invoice.pk, request.POST)
            from django.core import signing
            from .financial_actions import payment_draft_snapshot
            from .financial_automation import receipt_content
            draft.refresh_from_db()
            return JsonResponse({"ok": True, "record_id": draft.pk, "invoice_id": invoice.pk,
                "review_token": signing.dumps(payment_draft_snapshot(draft), salt="invoice-payment-review"),
                "receipt": receipt_content(draft), "recipient": invoice.client.email,
                "remaining": str(invoice.balance-draft.amount), "currency": invoice.currency,
                "confirm_url": reverse("photographer_workspace:invoice_action", args=[invoice.pk, "payment"]),
                "discard_url": reverse("photographer_workspace:invoice_action", args=[invoice.pk, "payment_discard"]),
                "detail_url": reverse("photographer_workspace:invoice_view", args=[invoice.pk])})
        if action == "credit_apply":
            from apps.clients.models import InvoiceCredit
            try:
                credit_id = int(request.POST.get("credit", ""))
            except (TypeError, ValueError):
                raise ValidationError("Select a valid credit.")
            key = request.POST.get("submission_key", "").strip()
            if not key:
                raise ValidationError("A submission key is required to apply credit.")
            record = use_credit(request.studio, credit_id, request.POST.get("amount"), submission_key=key)
            if request.POST.get("return_to_record") == "yes":
                messages.success(request, "Credit application recorded.")
                return redirect("photographer_workspace:financial_record_detail", record_type="credit", pk=record.pk)
            return JsonResponse({"ok": True, "record_id": record.pk, "invoice_id": record.invoice_id})
        record, duplicate = handlers[action](request.studio, request.POST)
    except ValidationError as exc:
        if action == "credit_apply" and request.POST.get("return_to_record") == "yes":
            messages.error(request, str(exc))
            return redirect("photographer_workspace:transactions")
        return JsonResponse({"errors": _action_errors(exc)}, status=400)
    invoice = record.payment.invoice if isinstance(record, PaymentRefund) else record.invoice
    return JsonResponse({
        "ok": True, "duplicate": duplicate, "record_type": record.__class__.__name__, "record_id": record.pk,
        "invoice_id": invoice.pk, "detail_url": reverse("photographer_workspace:financial_record_detail", args=[action, record.pk]),
        "message": {"payment": "Payment recorded.", "refund": "Refund recorded. No funds were transferred.", "credit": "Credit issued."}[action],
    })


@photographer_workspace_required
@require_GET
def financial_record_detail_view(request, record_type, pk):
    """Return drawer markup for one owner-scoped financial record."""
    detail = financial_record_detail(request.studio, record_type, pk,
                                     getattr(request.studio, "default_currency", "USD"))
    if detail is None:
        return JsonResponse({"error": "This financial record was not found."}, status=404)
    detail["can_apply"] = detail.get("can_apply", False) and (request.studio_access.membership is None or (request.studio_access.allows_action("financials.create") and request.studio_access.allows_action("financials.update")))
    if request.headers.get("X-Requested-With") != "XMLHttpRequest":
        if record_type == "invoice":
            return redirect(detail["invoice_url"])
        context = _dashboard_context(request, "financial", detail["reference"])
        tab = request.GET.get("tab", "payment")
        context.update({"record": detail, "record_page": True,
                        "record_tab": tab if tab in {"payment", "related", "notes"} else "payment"})
        return render(request, "photographer_workspace/financial/record_page.html", context)
    html = render_to_string("photographer_workspace/financial/_record_detail.html", {"record": detail}, request=request)
    return JsonResponse({"html": html, "reference": detail["reference"]})


def _invoice_context(request, invoice=None, errors=None):
    profile = request.studio
    context = _dashboard_context(request, "invoices", "Create Invoice" if invoice is None else f"Invoice {invoice.invoice_number}")
    context.update({"invoice": invoice, "invoice_number": invoice.invoice_number if invoice else next_invoice_number(profile),
                    "clients": Client.objects.for_photographer(profile).filter(status=Client.Status.ACTIVE),
                    "bookings": ClientSession.objects.for_photographer(profile).exclude(status=ClientSession.Status.CANCELLED).select_related("client"),
                    "item_types": InvoiceLineItem.ItemType.choices,
                    "today": timezone.localdate(), "errors": errors or {}})
    return context


@photographer_workspace_required
@require_GET
def invoices_workspace(request):
    profile = request.studio
    today = timezone.localdate()
    invoices = ClientInvoice.objects.for_photographer(profile).select_related("client", "booking")
    total_count = invoices.count()
    from apps.clients.financial_ledger import ISSUED, with_balances
    invoices = with_balances(invoices)
    open_query = Q(status__in=ISSUED, balance_due__gt=0)
    overdue_query = open_query & Q(due_date__lt=today)
    summary = {
        "draft": invoices.filter(status=ClientInvoice.Status.DRAFT).count(),
        "sent": invoices.filter(status=ClientInvoice.Status.SENT).exclude(overdue_query).count(),
        "outstanding": invoices.filter(open_query).count(),
        "overdue": invoices.filter(overdue_query).count(),
        "paid": invoices.filter(status=ClientInvoice.Status.PAID).count(),
    }
    financial_totals = list(invoices.filter(status__in=ISSUED).order_by().values("currency").annotate(
        invoiced=Sum("total"), paid=Sum("amount_paid"), balance=Sum("balance_due")))
    selected = {key: request.GET.get(key, "").strip() for key in ("q", "status", "client", "due_from", "due_to")}
    if selected["q"]:
        invoices = invoices.filter(
            Q(invoice_number__icontains=selected["q"]) | Q(client__first_name__icontains=selected["q"]) |
            Q(client__last_name__icontains=selected["q"]) | Q(client__company__icontains=selected["q"]) |
            Q(booking__session_type__icontains=selected["q"])
        )
    if selected["status"] == "outstanding":
        invoices = invoices.filter(open_query)
    elif selected["status"] == "overdue":
        invoices = invoices.filter(overdue_query)
    elif selected["status"] in ClientInvoice.Status.values:
        invoices = invoices.filter(status=selected["status"])
    if selected["client"].isdigit():
        invoices = invoices.filter(client_id=selected["client"])
    for key, lookup in (("due_from", "due_date__gte"), ("due_to", "due_date__lte")):
        if selected[key]:
            try:
                invoices = invoices.filter(**{lookup: date.fromisoformat(selected[key])})
            except ValueError:
                selected[key] = ""
    active_filters = any(selected.values())
    page = Paginator(invoices.prefetch_related("credits").order_by("due_date", "-created_at", "-pk"), 15).get_page(request.GET.get("page"))
    for invoice in page:
        invoice.is_overdue = invoice.due_date and invoice.due_date < today and invoice.status in {
            ClientInvoice.Status.SENT, ClientInvoice.Status.PARTIALLY_PAID}
    context = _dashboard_context(request, "invoices", "Invoices")
    context.update({"invoices": page, "invoice_total_count": total_count, "invoice_summary": summary, "invoice_financial_totals": financial_totals,
                    "invoice_filters": selected, "invoice_filters_active": active_filters,
                    "invoice_filters_query": urlencode({key: value for key, value in selected.items() if value}),
                    "invoice_clients": Client.objects.for_photographer(profile).filter(invoices__isnull=False).distinct().order_by("first_name", "last_name")})
    return render(request, "photographer_workspace/invoices/list.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def invoice_create(request):
    if request.method == "POST":
        from .schedule_mutations import refreshed_schedule_access
        refreshed_schedule_access(request, operations=("financials.create",))
    if not request.studio_access.allows_view("financials"):
        return HttpResponse(status=403)
    booking_id = request.GET.get("booking")
    source_booking = None
    if booking_id:
        if not booking_id.isdigit():
            return HttpResponse(status=400)
        source_booking = get_object_or_404(ClientSession.objects.for_photographer(request.studio).exclude(status=ClientSession.Status.CANCELLED), pk=booking_id)
    if request.method == "POST":
        try:
            if source_booking and (str(request.POST.get("booking")) != str(source_booking.pk) or str(request.POST.get("client")) != str(source_booking.client_id)):
                raise ValidationError({"booking": "This invoice must remain linked to its originating booking."})
            invoice = save_invoice(request.studio, request.POST, send=request.POST.get("intent") == "send")
            messages.success(request, f"{invoice.invoice_number} was {'issued and email queued' if invoice.status == ClientInvoice.Status.SENT else 'saved as a draft'}.")
            return redirect("photographer_workspace:invoice_view", pk=invoice.pk)
        except ValidationError as exc:
            return render(request, "photographer_workspace/invoices/form.html", _invoice_context(request, errors=exc.message_dict if hasattr(exc, "message_dict") else {"__all__": exc.messages}), status=400)
    context = _invoice_context(request)
    if source_booking:
        billed = ClientInvoice.objects.for_photographer(request.studio).filter(booking=source_booking).exclude(status=ClientInvoice.Status.VOID).aggregate(value=Sum("total"))["value"] or Decimal("0")
        context.update({"source_booking": source_booking, "initial_client_id": source_booking.client_id,
            "initial_booking_id": source_booking.pk, "initial_currency": source_booking.payment_currency,
            "initial_line": {"description": source_booking.event_title or source_booking.session_type, "item_type": "session", "quantity": "1.00", "unit_price": max(Decimal("0"), source_booking.booking_value - billed)}})
    return render(request, "photographer_workspace/invoices/form.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def invoice_edit(request, pk):
    if request.method == "POST":
        from .schedule_mutations import refreshed_schedule_access
        refreshed_schedule_access(request, operations=("financials.update",))
    if not request.studio_access.allows_view("financials"):
        return HttpResponse(status=403)
    invoice = get_object_or_404(ClientInvoice.objects.for_photographer(request.studio).prefetch_related("line_items", "payment_schedule"), pk=pk)
    if invoice.status != ClientInvoice.Status.DRAFT:
        messages.error(request, "Only draft invoices can be edited.")
        return redirect("photographer_workspace:invoice_view", pk=pk)
    if request.method == "POST":
        try:
            invoice = save_invoice(request.studio, request.POST, invoice, request.POST.get("intent") == "send")
            messages.success(request, "Invoice updated.")
            return redirect("photographer_workspace:invoice_view", pk=pk)
        except ValidationError as exc:
            return render(request, "photographer_workspace/invoices/form.html", _invoice_context(request, invoice, exc.message_dict if hasattr(exc, "message_dict") else {"__all__": exc.messages}), status=400)
    return render(request, "photographer_workspace/invoices/form.html", _invoice_context(request, invoice))


@photographer_workspace_required
@require_GET
def invoice_view(request, pk):
    if not request.studio_access.allows_view("financials"):
        return HttpResponse(status=403)
    invoice = get_object_or_404(ClientInvoice.objects.for_photographer(request.studio).select_related("client", "booking").prefetch_related("line_items", "payment_schedule", "activity"), pk=pk)
    from uuid import uuid4
    context = _invoice_context(request, invoice)
    context["payment_submission_key"] = uuid4().hex
    context["receipt_payments"] = InvoicePayment.objects.for_photographer(request.studio).filter(invoice=invoice, status=InvoicePayment.Status.COMPLETED)
    context["payment_methods"] = InvoicePayment.Method.choices
    context["payment_drafts"] = InvoicePayment.objects.for_photographer(request.studio).filter(invoice=invoice, status=InvoicePayment.Status.PENDING)
    from apps.notifications.models import EmailDelivery
    payments = list(InvoicePayment.objects.for_photographer(request.studio).filter(invoice=invoice).order_by("-created_at"))
    deliveries = {d.event_key: d for d in EmailDelivery.objects.filter(event_key__in=[f"payment.receipt:{p.pk}" for p in payments])}
    for payment in payments:
        payment.receipt_delivery = deliveries.get(f"payment.receipt:{payment.pk}")
    tab = request.GET.get("tab", "invoice")
    context["tab"] = tab if tab in {"invoice", "payments", "receipts", "documents", "notes"} else "invoice"
    context["payment_history"] = payments
    context["payment_progress"] = min(100, int((invoice.total - invoice.balance) / invoice.total * 100)) if invoice.total else 0
    return render(request, "photographer_workspace/invoices/detail.html", context)


@photographer_workspace_required
@require_POST
def invoice_action(request, pk, action):
    if request.studio_access.membership is not None:
        from .route_permissions import require_dispatch_action
        require_dispatch_action(request.studio_access, "financials", action, {"duplicate":"create","send":"update","resend":"update","void":"update","payment_review":"create","payment_resume":"update","payment_discard":"delete","payment":"create","payment_reverse":"update","receipt":"view"})
    if not request.studio_access.allows_view("financials"):
        return HttpResponse(status=403)
    profile = request.studio
    with transaction.atomic():
        from .schedule_mutations import refreshed_schedule_access
        from .route_permissions import require_dispatch_action
        refreshed_schedule_access(request)
        if request.studio_access.membership is not None:
            require_dispatch_action(request.studio_access, "financials", action, {"duplicate":"create","send":"update","resend":"update","void":"update","payment_review":"create","payment_resume":"update","payment_discard":"delete","payment":"create","payment_reverse":"update","receipt":"view"})
        if not request.studio_access.allows_view("financials"):
            raise PermissionDenied
        invoice = get_object_or_404(ClientInvoice.objects.for_photographer(profile).select_for_update(of=("self",)), pk=pk)
        if action == "duplicate":
            source = ClientInvoice.objects.prefetch_related("line_items", "payment_schedule").get(pk=invoice.pk)
            if source.booking_id:
                from .invoices import validate_booking_invoice
                try:
                    validate_booking_invoice(source.booking, profile, source.client, source.currency, source.total)
                except ValidationError as exc:
                    messages.error(request, "; ".join(exc.messages))
                    return redirect("photographer_workspace:invoice_view", pk=source.pk)
            duplicate = ClientInvoice.objects.create(photographer=profile, client=source.client, booking=source.booking,
                invoice_number=next_invoice_number(profile), issue_date=timezone.localdate(), due_date=timezone.localdate() + timedelta(days=source.payment_terms),
                payment_terms=source.payment_terms, currency=source.currency, subtotal=source.subtotal, discount_total=source.discount_total,
                tax_total=source.tax_total, total=source.total, client_notes=source.client_notes, internal_notes=source.internal_notes, terms=source.terms)
            for item in source.line_items.all(): item.pk = None; item.invoice = duplicate; item.save()
            InvoiceActivity.objects.create(photographer=profile, invoice=duplicate, action="duplicated", description=f"Duplicated from {source.invoice_number}.")
            messages.success(request, "Draft duplicate created.")
            return redirect("photographer_workspace:invoice_edit", pk=duplicate.pk)
        if action in {"send", "resend"}:
            if invoice.status not in {ClientInvoice.Status.DRAFT, ClientInvoice.Status.SENT, ClientInvoice.Status.PARTIALLY_PAID} or not invoice.client.email:
                messages.error(request, "This invoice cannot be sent in its current state, or the client has no email address.")
            else:
                from .invoices import queue_invoice_email
                try:
                    delivery = queue_invoice_email(invoice, profile, purpose="issue" if invoice.status == ClientInvoice.Status.DRAFT else "resend")
                except ValidationError as exc:
                    messages.error(request, "; ".join(exc.messages))
                else:
                    if invoice.status == ClientInvoice.Status.DRAFT:
                        invoice.status, invoice.sent_at = ClientInvoice.Status.SENT, timezone.now()
                        invoice.save(update_fields=["status", "sent_at"])
                    InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="email_queued", description=f"Invoice email outbox #{delivery.pk}: {delivery.get_status_display()}.")
                    messages.success(request, f"Invoice email status: {delivery.get_status_display()}.")
        elif action == "void":
            if invoice.status in {ClientInvoice.Status.PAID, ClientInvoice.Status.VOID} or invoice.amount_paid > 0 or invoice.credits.exists() or invoice.payments.exists():
                messages.error(request, "Paid, partially paid, or already void invoices cannot be voided.")
            else:
                invoice.status = ClientInvoice.Status.VOID; invoice.save(update_fields=["status"])
                InvoiceActivity.objects.create(photographer=profile, invoice=invoice, action="voided", description="Invoice voided.")
                messages.success(request, "Invoice voided.")
        elif action in {"payment_review", "payment_resume"}:
            from .financial_actions import save_payment_draft, payment_draft_snapshot
            from .financial_automation import receipt_content
            from django.core import signing
            try:
                if action == "payment_resume":
                    draft = get_object_or_404(InvoicePayment.objects.for_photographer(profile),
                        invoice=invoice, pk=request.POST.get("payment_id"), status=InvoicePayment.Status.PENDING)
                else:
                    if request.studio_access.membership is not None and not request.studio_access.allows_action("financials.update"):
                        raise PermissionDenied
                    draft = save_payment_draft(profile, invoice.pk, request.POST)
                draft.refresh_from_db()
                context = _invoice_context(request, invoice)
                context.update(payment=draft, remaining=invoice.balance-draft.amount,
                    payment_methods=InvoicePayment.Method.choices,
                    payment_date=timezone.localtime(draft.paid_at).date().isoformat(),
                    receipt=receipt_content(draft),
                    review_token=signing.dumps(payment_draft_snapshot(draft), salt="invoice-payment-review"))
                return render(request, "photographer_workspace/invoices/payment_review.html", context)
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
        elif action == "payment_discard":
            draft = get_object_or_404(InvoicePayment.objects.for_photographer(profile),
                invoice=invoice, pk=request.POST.get("payment_id"), status=InvoicePayment.Status.PENDING)
            draft.status = InvoicePayment.Status.CANCELED
            draft.save(update_fields=["status"])
            messages.success(request, "Payment draft discarded.")
        elif action == "payment":
            from django.core import signing
            from .financial_actions import confirm_payment_draft
            try:
                data = signing.loads(request.POST.get("review_token", ""), salt="invoice-payment-review", max_age=1800)
                intent = request.POST.get("intent")
                if intent not in {"send", "save"}:
                    raise ValidationError("Choose how to confirm the payment.")
                payment, duplicate = confirm_payment_draft(profile, invoice.pk, data["id"], data, send_receipt=intent == "send")
            except signing.BadSignature:
                messages.error(request, "Payment review expired or invalid. Review the payment again.")
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
            else:
                messages.success(request, "Payment already recorded." if duplicate else "Payment recorded.")
        elif action == "payment_reverse":
            from .financial_actions import reverse_payment
            try:
                if request.POST.get("confirmed") != "yes":
                    raise ValidationError("Confirm the reversal before continuing.")
                reverse_payment(profile, invoice.pk, request.POST.get("payment_id"), request.POST.get("reason"), request.user)
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
            else:
                messages.success(request, "Payment reversed. No funds were transferred. Review any previously sent receipt.")
        elif action == "receipt":
            from .financial_automation import queue_receipt
            payment = get_object_or_404(InvoicePayment.objects.for_photographer(profile),
                                        pk=request.POST.get("payment_id"), invoice=invoice,
                                        status=InvoicePayment.Status.COMPLETED)
            delivery = queue_receipt(payment)
            if delivery:
                messages.success(request, f"Receipt email status: {delivery.get_status_display()}.")
            else:
                messages.error(request, "Receipt could not be queued. Check the client email.")
    return redirect("photographer_workspace:invoice_view", pk=pk)


@photographer_workspace_required
@require_GET
def invoice_download(request, pk):
    invoice = get_object_or_404(ClientInvoice.objects.for_photographer(request.studio).select_related("client").prefetch_related("line_items"), pk=pk)
    html = render_to_string("photographer_workspace/invoices/print.html", {"invoice": invoice})
    response = HttpResponse(html, content_type="text/html")
    response["Content-Disposition"] = f'attachment; filename="{invoice.invoice_number}.html"'
    return response


@photographer_workspace_required
@require_GET
def module_placeholder(request, module_key):
    module = MODULE_BY_KEY[module_key]
    context = _dashboard_context(request, module_key, module["title"])
    context["module"] = module | {"url": _reverse_module(module)}
    return render(request, "photographer_workspace/placeholder.html", context)


TEAM_PAGES = {
    "team_overview": ("Overview", "Monitor team workload, availability, assignments, capacity, and recent activity.", "bi-grid-1x2"),
    "team_members": ("Members", "Manage team members, invitations, profiles, roles, permissions, locations, working hours, and time off.", "bi-person-badge"),
    "team_performance": ("Performance", "Review productivity, booking contribution, revenue contribution, turnaround times, client experience, workload trends, and team activity.", "bi-graph-up-arrow"),
}


@photographer_workspace_required
@require_GET
def team_placeholder(request, page_key):
    if page_key == "team_overview":
        return team_overview(request)
    if page_key == "team_members":
        return team_members(request)
    if page_key == "team_performance":
        return team_performance(request)
    title, subtitle, icon = TEAM_PAGES[page_key]
    context = _dashboard_context(request, page_key, title)
    context["team_page"] = {"title": title, "subtitle": subtitle, "icon": icon}
    return render(request, "photographer_workspace/team/temporary_page.html", context)


def team_performance(request):
    can_view_financials = request.studio_access.allows_view("financials")
    report = team_performance_report(request.studio_access.studio, request.GET,
                                     can_view_financials=can_view_financials)
    preserved = request.GET.copy()
    preserved.pop("page", None)
    preserved.pop("export", None)
    report["filter_query"] = preserved.urlencode()
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="team-performance-{report["start"]}-{report["end"]}.csv"'
        writer = csv.writer(response)
        headers = ["Team member", "Role", "Location", "Bookings", "Completed", "Completion rate", "Hours", "Galleries delivered", "Average turnaround days"]
        if can_view_financials:
            headers.append("Revenue contribution")
        writer.writerow(headers)
        # Export the complete filtered comparison, not merely the visible page.
        for row in report["export_rows"]:
            values = [row["name"], row["role"], row["location"], row["bookings"], row["completed"], row["completion_rate"] if row["completion_rate"] is not None else "", row["hours"], row["galleries"], row["turnaround"] if row["turnaround"] is not None else ""]
            if can_view_financials:
                values.append(row["revenue"])
            writer.writerow(values)
        return response
    context = _dashboard_context(request, "team_performance", "Team Performance")
    context.update(report)
    return render(request, "photographer_workspace/team/performance.html", context)


@photographer_workspace_required
@require_GET
def team_performance_member(request, pk):
    """Read-only performance drill-down; source tools remain the place for edits."""
    studio = request.studio_access.studio
    membership = get_object_or_404(StudioMembership.objects.select_related("user"), studio=studio, pk=pk)
    can_view_financials = request.studio_access.allows_view("financials")
    report = team_performance_report(studio, {**request.GET.dict(), "member": str(pk), "status": membership.status},
                                     can_view_financials=can_view_financials)
    start, end = report["start"], report["end"]
    prior_start, prior_end = _comparison_dates(start, end, "previous")
    current = calculate_period_metrics(studio, [membership], start, end, include_financials=can_view_financials)
    previous = calculate_period_metrics(studio, [membership], prior_start, prior_end,
                                        include_financials=can_view_financials)
    active_team = list(StudioMembership.objects.filter(studio=studio, status=StudioMembership.Status.ACTIVE))
    team = calculate_period_metrics(studio, active_team, start, end, include_financials=can_view_financials)
    member_query = urlencode({"member": pk})
    urls = {"bookings": f'{reverse("photographer_workspace:bookings")}?{member_query}',
            "galleries": f'{reverse("photographer_workspace:galleries")}?{member_query}',
            "schedule": f'{reverse("photographer_workspace:schedule")}?{member_query}',
            "profile": reverse("photographer_workspace:team_member_detail", args=[pk]), "activity": "#activity"}
    upcoming = list(ClientSession.objects.for_photographer(studio).filter(
        assigned_members=membership, starts_at__gte=timezone.now()).exclude(
        status=ClientSession.Status.CANCELLED).select_related("client").order_by("starts_at")[:6])
    period_sessions = sorted(current["sessions"], key=lambda item: item.starts_at, reverse=True)
    completed = [item for item in period_sessions if item.status == ClientSession.Status.COMPLETED]
    activity = [{"title": event.action.replace("_", " ").title(), "detail": "Member profile update",
                 "at": event.occurred_at, "icon": "bi-person-gear"} for event in membership.change_events.all()[:8]]
    activity += [{"title": session.get_status_display(), "detail": session.session_type or "Assigned booking",
                  "at": session.starts_at, "icon": "bi-calendar-check"} for session in period_sessions[:5]]
    activity.sort(key=lambda item: item["at"], reverse=True)
    name = membership.user.full_name if membership.user_id else membership.email
    context = _dashboard_context(request, "team_performance", f"{name} Performance")
    context.update(report)
    context.update({"membership": membership, "member_name": name,
                    "member_initials": "".join(part[0] for part in name.split()[:2]).upper() or "TM",
                    "current": current, "previous": previous, "upcoming": upcoming,
                    "completed_assignments": completed[:6], "member_activity": activity[:10], "source_urls": urls,
                    "insights": build_member_insights(current, previous, team, urls), "insight_rules": INSIGHT_RULES,
                    "prior_start": prior_start, "prior_end": prior_end})
    return render(request, "photographer_workspace/team/performance_member.html", context)


def team_members(request):
    """Paginated, owner-scoped directory backed by memberships and user records."""
    profile = request.studio_access.studio
    StudioMembership.objects.filter(studio=profile, status=StudioMembership.Status.INVITED,
                                    invitation_expires_at__lte=timezone.now()).update(
        status=StudioMembership.Status.EXPIRED, invitation_token_digest="", updated_at=timezone.now())
    query = (request.GET.get("q", "") or "").strip()[:150]
    role = request.GET.get("role", "")
    status = request.GET.get("status", "")
    location_filter = (request.GET.get("location", "") or "").strip()[:150]
    availability = request.GET.get("availability", "")
    specialty = request.GET.get("specialty", "")
    sort = request.GET.get("sort", "name")
    valid_roles = {"", "owner", *(choice[0] for choice in StudioMembership.Role.choices)}
    valid_statuses = {"", *(choice[0] for choice in StudioMembership.Status.choices)}
    if role not in valid_roles: role = ""
    if status not in valid_statuses: status = ""
    if availability not in {"", *(choice[0] for choice in StudioMembership.Availability.choices)}: availability = ""
    if sort not in {"name", "role", "status", "location", "recent"}: sort = "name"

    from apps.dashboard.team_operations import directory_metrics, directory_row_metrics
    from apps.dashboard.access import StudioAccess
    metrics = directory_metrics(profile, timezone.now())
    owner_user = profile.user
    owner_membership = StudioMembership.objects.filter(studio=profile, user=owner_user).first()
    owner_availability = owner_membership.availability if owner_membership else StudioMembership.Availability.UNKNOWN
    name = owner_user.full_name or profile.display_name or owner_user.email
    location = ", ".join(part for part in (profile.city, profile.state, profile.country) if part)
    # Keep directory locations concise while retaining the persisted value for filtering and tooltips.
    us_states = {"Kansas": "KS", "Oregon": "OR"}
    compact_state = us_states.get(profile.state, profile.state)
    compact_location = ", ".join(part for part in (profile.city, compact_state) if part) or "Not configured"
    owner = {
        "name": name,
        "email": owner_user.email,
        "initials": "".join(part[0] for part in name.split()[:2]).upper() or "LP",
        "role": "Owner",
        "permission_summary": ACCESS_SUMMARIES[StudioMembership.Role.OWNER],
        "status": "Active" if owner_user.can_login else "Inactive",
        "location": compact_location,
        "full_location": location or "Not configured",
        "availability": owner_membership.get_availability_display() if owner_membership else "Not configured",
        "availability_code": owner_availability,
        "status_code": "active" if owner_user.can_login else "inactive",
        "specialties": list(profile.specialties.values_list("name", flat=True)),
        "assignment": "No assignment recorded",
        "last_active": owner_user.last_login,
        "is_owner": True,
        "can_manage": True,
    }
    owner["working_hours"] = f"{owner_membership.working_hours_start:%H:%M}–{owner_membership.working_hours_end:%H:%M}" if owner_membership and owner_membership.working_hours_start and owner_membership.working_hours_end else ""
    owner["time_zone"] = owner_membership.time_zone if owner_membership else ""
    owner["effective_permissions"] = StudioAccess(profile, StudioMembership.Role.OWNER).effective_permissions if owner_user.can_login else []
    owner.update(directory_row_metrics(metrics.get(None) if owner_user.can_login else None))
    owner_matches = (
        (not query or query.casefold() in f"{name} {owner_user.email}".casefold())
        and (not role or role == "owner")
        and (not status or status == owner["status"].casefold())
        and (not location_filter or location_filter == (location or "Not configured"))
        and (not availability or availability == owner_availability)
        and (not specialty or specialty in {str(pk) for pk in profile.specialties.values_list("pk", flat=True)})
    )
    memberships = StudioMembership.objects.filter(studio=profile).exclude(
        status=StudioMembership.Status.INVITED
    ).exclude(user=owner_user).select_related("user", "access_role").prefetch_related("specialties")
    if query:
        memberships = memberships.filter(Q(user__first_name__icontains=query) | Q(user__last_name__icontains=query) |
                                         Q(user__email__icontains=query) | Q(invitation_email__icontains=query))
    if role and role != "owner": memberships = memberships.filter(role=role)
    elif role == "owner": memberships = memberships.none()
    if status: memberships = memberships.filter(status=status)
    if location_filter: memberships = memberships.filter(primary_location=location_filter)
    if availability: memberships = memberships.filter(availability=availability)
    if specialty: memberships = memberships.filter(specialties__pk=specialty)
    ordering = {"name": ("user__first_name", "user__last_name", "invitation_email"), "role": ("role",),
                "status": ("status",), "location": ("primary_location",), "recent": ("-created_at",)}[sort]
    memberships = memberships.order_by(*ordering).distinct()
    paginator = Paginator(memberships, 23 if owner_matches else 24)
    page_obj = paginator.get_page(request.GET.get("page"))
    members = [owner] if owner_matches and page_obj.number == 1 else []
    for membership in page_obj.object_list:
        member_user = membership.user
        member_name = (member_user.full_name or member_user.email) if member_user else membership.invitation_email
        members.append({
            "id": membership.pk,
            "name": member_name, "email": membership.email,
            "initials": "".join(part[0] for part in member_name.split()[:2]).upper() or "LP",
            "role": membership.access_role.name if membership.access_role_id else membership.get_role_display(), "status": membership.get_status_display(),
            "permission_summary": "Current effective access" if membership.access_role_id else ACCESS_SUMMARIES[membership.role],
            "location": (membership.primary_location or "Not configured").replace(", Kansas, United States", ", KS").replace(", Oregon, United States", ", OR"),
            "full_location": membership.primary_location or "Not configured",
            "availability": {
                StudioMembership.Availability.LIMITED: "Unavailable",
                StudioMembership.Availability.AWAY: "On leave",
            }.get(membership.availability, membership.get_availability_display()),
            "availability_code": membership.availability,
            "status_code": membership.status,
            "specialties": [item.name for item in membership.specialties.all()],
            **directory_row_metrics(metrics.get(membership.pk)),
            "effective_permissions": StudioAccess(profile, membership.role, membership).effective_permissions if membership.status == StudioMembership.Status.ACTIVE and member_user and member_user.can_login else [],
            "working_hours": f"{membership.working_hours_start:%H:%M}–{membership.working_hours_end:%H:%M}" if membership.working_hours_start and membership.working_hours_end else "",
            "time_zone": membership.time_zone,
            "last_active": member_user.last_login if member_user else None,
            "is_owner": False, "can_manage": True,
        })
    locations = list(StudioMembership.objects.filter(studio=profile).exclude(primary_location="")
                     .order_by("primary_location").values_list("primary_location", flat=True).distinct())
    owner_location = location or "Not configured"
    if owner_location not in locations: locations.insert(0, owner_location)
    base_params = request.GET.copy(); base_params.pop("page", None)
    active_filters = []
    labels = {"q": query, "role": dict(StudioMembership.Role.choices).get(role, "Owner" if role == "owner" else ""),
              "status": dict(StudioMembership.Status.choices).get(status, ""), "location": location_filter,
              "availability": dict(StudioMembership.Availability.choices).get(availability, "")}
    for key, label in labels.items():
        if label:
            params = base_params.copy(); params.pop(key, None)
            active_filters.append({"label": label, "url": f"?{params.urlencode()}" if params else request.path})
    context = _dashboard_context(request, "team_members", "Team Members")
    from .role_services import ensure_default_roles
    if request.studio_access.membership is None:
        context["studio_role_choices"] = [r for r in ensure_default_roles(request.user, profile).values() if not r.protected and not r.archived]
        from .models import StudioRole
        context["studio_role_choices"] = StudioRole.objects.filter(studio=profile, archived=False, protected=False).exclude(code="owner").order_by("name")
    pending_invitations = StudioMembership.objects.filter(
        studio=profile, status=StudioMembership.Status.INVITED
    ).select_related("invited_by").order_by("-invitation_sent_at")
    context.update({
        "members": members,
        "owner": owner,
        "query": query,
        "selected_role": role,
        "selected_status": status,
        "selected_location": location_filter, "selected_availability": availability,
        "selected_specialty": specialty, "selected_sort": sort,
        "role_choices": [choice for choice in StudioMembership.Role.choices if choice[0] != StudioMembership.Role.OWNER],
        "status_choices": StudioMembership.Status.choices,
        "availability_choices": [
            (value, {StudioMembership.Availability.LIMITED: "Unavailable",
                     StudioMembership.Availability.AWAY: "On leave"}.get(value, label))
            for value, label in StudioMembership.Availability.choices
        ], "locations": locations,
        "specialty_choices": profile.specialties.model.objects.all().order_by("name"),
        "active_filters": active_filters, "page_obj": page_obj,
        "pagination_query": base_params.urlencode(), "total_members": paginator.count + (1 if owner_matches else 0),
        "is_solo": not StudioMembership.objects.filter(studio=profile).exclude(user=owner_user).exists(), "can_invite": True,
        "invitation_form": InvitationForm(studio=profile),
        "role_summaries": ROLE_SUMMARIES,
        "pending_invitations": pending_invitations,
        "summary": {
            "total": StudioMembership.objects.filter(studio=profile).exclude(user=owner_user).count() + 1,
            "active": sum(row["id"] is not None for row in metrics.values()) + int(owner_user.can_login),
            "managers": StudioMembership.objects.filter(studio=profile, role="studio_manager").count(),
            "photographers": StudioMembership.objects.filter(studio=profile, role="photographer").count(),
            "pending": StudioMembership.objects.filter(studio=profile, status="invited").count(),
            "inactive": StudioMembership.objects.filter(studio=profile, status__in=("inactive", "access_suspended")).exclude(user=owner_user).count() + (0 if owner_user.can_login else 1),
        },
    })
    return render(request, "photographer_workspace/team/members.html", context)


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
def team_owner_detail(request):
    profile = request.studio_access.studio
    access_for(request.user, studio=profile, require="manage_members")
    if request.user.pk != profile.user_id:
        raise PermissionDenied
    if request.method == "POST":
        if request.POST.get("action") != "initialize":
            return HttpResponseBadRequest("Unsupported owner action.")
        with transaction.atomic():
            PhotographerProfile.objects.select_for_update().get(pk=profile.pk)
            member, _ = StudioMembership.objects.get_or_create(studio=profile, user=profile.user,
                defaults={"role": StudioMembership.Role.OWNER, "status": StudioMembership.Status.ACTIVE})
        return redirect(reverse("photographer_workspace:team_member_detail", args=[member.pk]) + "#availability")
    member = StudioMembership.objects.filter(studio=profile, user=profile.user).first()
    if member:
        return redirect("photographer_workspace:team_member_detail", pk=member.pk)
    return render(request, "photographer_workspace/team/owner_setup.html",
        _dashboard_context(request, "team_members", "Owner Profile") | {"owner_user": profile.user})


@photographer_workspace_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def team_member_detail(request, pk, manage=False):
    """Show and update studio-owned member metadata without touching account credentials."""
    profile = request.studio_access.studio
    actor_access = access_for(request.user, studio=profile, require="manage_members")
    membership = get_object_or_404(
        StudioMembership.objects.select_related("user").prefetch_related("specialties", "change_events__actor"),
        pk=pk, studio=profile,
    )
    errors = {}
    if request.method == "POST" and manage:
        from .schedule_mutations import lock_studio
        lock_studio(profile)
        membership = get_object_or_404(StudioMembership.objects.select_for_update(of=("self",)), pk=pk, studio=profile)
        if actor_access.membership is not None and membership.access_role_id and membership.access_role.explicit_authorization:
            raise PermissionDenied("Only the studio owner may manage an explicitly delegated role.")
    if request.method == "POST" and not manage:
        return HttpResponse(status=405)
    if request.method == "POST":
        PhotographerProfile.objects.select_for_update().get(pk=profile.pk)
        membership = get_object_or_404(StudioMembership.objects.select_for_update(), pk=pk, studio=profile)
        if membership.user_id == profile.user_id and request.user.pk != profile.user_id:
            raise PermissionDenied
        action = request.POST.get("action", "save")
        before = {
            "role": membership.role, "status": membership.status,
            "primary_location": membership.primary_location,
            "additional_locations": membership.additional_locations,
            "specialties": list(membership.specialties.values_list("name", flat=True)),
            "internal_title": membership.internal_title, "internal_notes": membership.internal_notes,
            "working_days": membership.working_days, "working_hours_start": str(membership.working_hours_start or ""),
            "working_hours_end": str(membership.working_hours_end or ""), "time_zone": membership.time_zone,
            "availability": membership.availability,
        }
        if action in {"activate", "deactivate", "suspend", "reactivate"}:
            if actor_access.membership is not None and (membership.role == StudioMembership.Role.MANAGER or (membership.access_role_id and membership.access_role.explicit_authorization)):
                raise PermissionDenied("Only the studio owner can change manager access.")
            if membership.user_id == request.user.id:
                errors["access"] = "You cannot change your own access or role."
            if request.POST.get("confirm") != "yes":
                errors["confirm"] = "Confirm this sensitive access change to continue."
            target_status = {
                "activate": StudioMembership.Status.ACTIVE,
                "reactivate": StudioMembership.Status.ACTIVE,
                "deactivate": StudioMembership.Status.INACTIVE,
                "suspend": StudioMembership.Status.SUSPENDED,
            }[action]
            if (membership.role == StudioMembership.Role.OWNER or membership.user_id == profile.user_id) and target_status != StudioMembership.Status.ACTIVE:
                errors["owner"] = "Owner access can only be changed through an ownership transfer."
            if target_status == StudioMembership.Status.ACTIVE and (not membership.user_id or membership.status == StudioMembership.Status.INVITED):
                errors["access"] = "The individual must accept a valid invitation before access can be activated."
            if not errors and membership.user_id:
                from .personal_availability import lock_people, reactivation_conflicts
                lock_people([membership.user_id])
                if target_status == StudioMembership.Status.ACTIVE and membership.status != target_status and reactivation_conflicts(membership):
                    errors["access"] = "Existing assignments conflict with personal availability. Reassign them before restoring access."
            if not errors:
                membership.status = target_status
                membership.save(update_fields=["status", "updated_at"])
        elif action == "assign_booking":
            if not actor_access.allows("assignments") or not actor_access.allows_action("bookings.update") or not actor_access.allows_view("bookings"):
                raise PermissionDenied
            with transaction.atomic():
                PhotographerProfile.objects.select_for_update().get(pk=profile.pk)
                membership = get_object_or_404(StudioMembership.objects.select_for_update(), pk=pk, studio=profile)
                booking = get_object_or_404(scope_assigned(ClientSession.objects.all(), actor_access).select_for_update(of=("self",)),
                    pk=request.POST.get("booking_id"), event_kind=ClientSession.EventKind.BOOKING,
                    status__in=[ClientSession.Status.TENTATIVE, ClientSession.Status.CONFIRMED])
                if membership.status != StudioMembership.Status.ACTIVE or not membership.user or not membership.user.can_login:
                    errors["assignment"] = "Only active members can be assigned."
                elif booking.starts_at < timezone.now() or hasattr(booking, "platform_booking"):
                    errors["assignment"] = "Select a future non-marketplace booking."
                else:
                    old_ids = set(booking.assigned_members.values_list("pk", flat=True))
                    new_ids = old_ids | {membership.pk}
                    if new_ids != old_ids:
                        result = availability_for(studio=profile, starts_at=booking.starts_at,
                            duration_minutes=booking.duration_minutes, member_ids=new_ids, exclude_pk=booking.pk, lock=True)
                        if not result["available"]:
                            errors["assignment"] = "The selected team has a scheduling conflict or is unavailable."
                        else:
                            booking.assigned_members.add(membership)
                            ClientActivity.objects.create(photographer=profile, actor=request.user,
                                client=booking.client, booking=booking, event_type=ClientActivity.EventType.BOOKING_UPDATED,
                                description="Team assignment updated.",
                                metadata={"changes": {"member_ids": {"before": sorted(old_ids), "after": sorted(new_ids)}}})
                            StudioMembershipEvent.objects.create(membership=membership, actor=request.user,
                                action="assign_booking", changes={"booking_id": booking.pk})
                    if not errors:
                        messages.success(request, "Booking assignment saved.")
                        return redirect("photographer_workspace:team_members")
        elif action == "assign_role":
            return HttpResponseBadRequest("Manage roles in Roles & Permissions.")
        elif action == "save":
            role = membership.role
            if request.POST.get("role", role) != role:
                return HttpResponseBadRequest("Manage roles in Roles & Permissions.")
            availability = request.POST.get("availability", "")
            if role not in StudioMembership.Role.values: errors["role"] = "Choose a valid role."
            if membership.user_id == request.user.id and role != membership.role:
                errors["role"] = "You cannot change your own role."
            if (membership.role == StudioMembership.Role.OWNER or membership.user_id == profile.user_id) and role != membership.role:
                errors["role"] = "Transfer ownership before changing the Owner role."
            if role == StudioMembership.Role.OWNER and membership.user_id != profile.user_id:
                errors["role"] = "Only an Owner can assign Owner access."
            if role != membership.role and request.POST.get("confirm") != "yes":
                errors["confirm"] = "Confirm this sensitive role change to continue."
            if availability not in StudioMembership.Availability.values: errors["availability"] = "Choose a valid availability."
            start, end = request.POST.get("working_hours_start", ""), request.POST.get("working_hours_end", "")
            if bool(start) != bool(end): errors["working_hours"] = "Enter both a start and end time."
            from datetime import time as clock_time
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            try:
                if start and end and clock_time.fromisoformat(start) >= clock_time.fromisoformat(end):
                    errors["working_hours"] = "End time must be later than start time."
            except ValueError:
                errors["working_hours"] = "Enter valid working hours."
            zone = request.POST.get("time_zone", "").strip()
            if zone:
                try:
                    ZoneInfo(zone)
                except (ValueError, ZoneInfoNotFoundError):
                    errors["time_zone"] = "Enter a valid IANA time zone, such as America/Chicago."
            days = [day for day in request.POST.getlist("working_days") if day in {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}]
            if not errors:
                if role != membership.role:
                    if actor_access.membership is not None:
                        raise PermissionDenied
                    membership.access_role = None
                membership.role, membership.availability = role, availability
                membership.primary_location = request.POST.get("primary_location", "").strip()[:150]
                membership.additional_locations = [v.strip()[:150] for v in request.POST.get("additional_locations", "").split(",") if v.strip()]
                membership.internal_title = request.POST.get("internal_title", "").strip()[:150]
                membership.internal_notes = request.POST.get("internal_notes", "").strip()[:4000]
                membership.working_days, membership.working_hours_start, membership.working_hours_end = days, start or None, end or None
                membership.time_zone = request.POST.get("time_zone", "").strip()[:64]
                membership.save()
                membership.specialties.set(profile.specialties.model.objects.filter(pk__in=request.POST.getlist("specialties")))

        else:
            return HttpResponseBadRequest("Unsupported member action.")
        if not errors:
            after = {**before, "role": membership.role, "status": membership.status,
                     "primary_location": membership.primary_location, "additional_locations": membership.additional_locations,
                     "specialties": list(membership.specialties.values_list("name", flat=True)),
                     "internal_title": membership.internal_title, "internal_notes": membership.internal_notes,
                     "working_days": membership.working_days, "working_hours_start": str(membership.working_hours_start or ""),
                     "working_hours_end": str(membership.working_hours_end or ""), "time_zone": membership.time_zone,
                     "availability": membership.availability}
            changes = {key: {"from": before.get(key), "to": value} for key, value in after.items() if before.get(key) != value}
            StudioMembershipEvent.objects.create(membership=membership, actor=request.user, action=action, changes=changes)
            messages.success(request, "Member profile updated.")
            return redirect("photographer_workspace:team_members")
    user = membership.user
    from .access import StudioAccess
    from .models import StudioRole
    from .role_services import ensure_default_roles
    protected_owner = membership.user_id == profile.user_id or membership.role == StudioMembership.Role.OWNER
    permissions = StudioAccess(profile, membership.role, None if membership.user_id == profile.user_id else membership).effective_permissions if membership.status == StudioMembership.Status.ACTIVE and user and user.can_login else {}
    if manage and actor_access.membership is None:
        ensure_default_roles(request.user, profile)
    role_choices = StudioRole.objects.filter(studio=profile, archived=False, protected=False).exclude(code="owner").order_by("name")
    selected_role_id = membership.access_role_id or role_choices.filter(code=membership.role).values_list("pk", flat=True).first()
    permission_groups = [
        ("Clients", "clients"), ("Bookings", "bookings"), ("Galleries", "galleries"),
        ("Financial", "financials"), ("Growth", "growth"), ("Analytics", "analytics"),
        ("Team", "team"), ("Settings", "settings"),
    ]
    from apps.dashboard.scheduling import resource_query
    resource = resource_query([membership.pk], profile)
    upcoming_assignments = list(
        scope_assigned(ClientSession.objects.all(), actor_access).filter(
            resource, starts_at__gte=timezone.now(),
        ).exclude(status=ClientSession.Status.CANCELLED).select_related("client").order_by("starts_at")[:6]
    )
    from apps.dashboard.team_operations import directory_metrics, directory_row_metrics
    operational = directory_row_metrics(directory_metrics(profile, timezone.now()).get(None if membership.user_id == profile.user_id else membership.pk))
    constraints = ScheduleConstraint.objects.filter(studio=profile, ends_at__gt=timezone.now()).filter(
        Q(entire_team=True) | resource).distinct().order_by("starts_at")[:10]
    assignment_choices = scope_assigned(ClientSession.objects.all(), actor_access).filter(
        event_kind=ClientSession.EventKind.BOOKING, starts_at__gte=timezone.now(),
        status__in=[ClientSession.Status.TENTATIVE, ClientSession.Status.CONFIRMED]
    ).exclude(assigned_members=membership).select_related("client").order_by("starts_at")[:100]
    if not actor_access.allows_view("bookings"):
        operational = {}
    if not actor_access.allows_view("schedule"):
        constraints = []
    if not actor_access.allows_action("bookings.update"):
        assignment_choices = assignment_choices.none()
    context = _dashboard_context(request, "team_members", "Member Profile")
    context.update({"membership": membership, "member_user": user, "errors": errors, "manage_member": manage,
                    "permission_summary": ACCESS_SUMMARIES[membership.role],
                    "operational": operational, "constraints": constraints, "assignment_choices": assignment_choices,
                    "can_assign": actor_access.allows_view("bookings") and actor_access.allows_action("bookings.update") and membership.status == StudioMembership.Status.ACTIVE and bool(user and user.can_login),
                    "permission_groups": [(label, key in permissions) for label, key in permission_groups],
                    "is_protected_owner": protected_owner,
                    "studio_role_choices": role_choices, "selected_role_id": selected_role_id,
                    "can_change_role": actor_access.membership is None and not protected_owner,
                    "upcoming_assignments": upcoming_assignments,
                    "future_assignment_count": scope_assigned(membership.assigned_bookings.all(), actor_access).filter(starts_at__gte=timezone.now()).exclude(status__in=[ClientSession.Status.CANCELLED, ClientSession.Status.COMPLETED]).count(),
                    "specialty_choices": profile.specialties.model.objects.all().order_by("name"),
                    "selected_specialties": set(membership.specialties.values_list("pk", flat=True)),
                    "day_choices": [("mon", "Monday"), ("tue", "Tuesday"), ("wed", "Wednesday"), ("thu", "Thursday"),
                                    ("fri", "Friday"), ("sat", "Saturday"), ("sun", "Sunday")],
                    "schedule_url": reverse("photographer_workspace:schedule") + f"?member={membership.pk}"})
    if manage:
        from zoneinfo import available_timezones
        context["member_time_zones"] = sorted(available_timezones())
    return render(request, "photographer_workspace/team/member_manage.html" if manage else "photographer_workspace/team/member_detail.html", context)


@photographer_workspace_required
@require_POST
def invite_member(request):
    profile = request.studio_access.studio
    actor_access = access_for(request.user, studio=profile, require="manage_members")
    if actor_access.membership is not None and request.POST.get("role") == StudioMembership.Role.MANAGER:
        raise PermissionDenied("Only the studio owner can invite a manager.")
    from .models import StudioRole
    selected_role = None
    if request.POST.get("access_role"):
        if actor_access.membership is not None:
            raise PermissionDenied
        selected_role = get_object_or_404(StudioRole, studio=profile, pk=request.POST["access_role"], archived=False, protected=False)
        if selected_role.code == "owner":
            raise PermissionDenied
    form = InvitationForm(request.POST, studio=profile)
    if not form.is_valid():
        # Do not disclose accounts outside this studio; errors only concern studio membership records.
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect("photographer_workspace:team_members")
    with transaction.atomic():
        PhotographerProfile.objects.select_for_update().get(pk=profile.pk)
        form = InvitationForm(request.POST, studio=profile)
        if not form.is_valid():
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, error)
            return redirect("photographer_workspace:team_members")
        membership = StudioMembership.objects.create(
            studio=profile, invitation_email=form.cleaned_data["email"],
            invitation_first_name=form.cleaned_data["first_name"].strip(),
            invitation_last_name=form.cleaned_data["last_name"].strip(),
            invitation_phone=form.cleaned_data["phone"].strip(),
            invitation_message=form.cleaned_data["message"].strip(),
            primary_location=form.cleaned_data["primary_location"].strip(),
            role=form.cleaned_data["role"], access_role=selected_role, invited_by=request.user,
        )
        if selected_role:
            StudioMembershipEvent.objects.create(membership=membership, actor=request.user, action="invite_role", changes={"role_id": selected_role.pk})
        specialty_names = [value.strip() for value in form.cleaned_data["specialties"].split(",") if value.strip()]
        if specialty_names:
            membership.specialties.set(profile.specialties.model.objects.filter(name__in=specialty_names))
    try:
        with transaction.atomic():
            membership = StudioMembership.objects.select_for_update().get(pk=membership.pk, studio=profile, status=StudioMembership.Status.INVITED)
            token = issue_token(membership)
            send_invitation(request, membership, token)
            record(membership, request.user, StudioInvitationEvent.Action.SENT)
    except RuntimeError:
        messages.error(request, "The invitation was saved, but could not be sent. You can resend it below.")
    else:
        messages.success(request, f"Invitation queued for {membership.invitation_email}.")
    return redirect("photographer_workspace:team_members")


@photographer_workspace_required
@require_POST
@transaction.atomic
def invitation_action(request, pk, action):
    profile = request.studio_access.studio
    membership = get_object_or_404(StudioMembership.objects.select_for_update(), pk=pk, studio=profile,
                                   status=StudioMembership.Status.INVITED)
    if action == "revoke":
        membership.status = StudioMembership.Status.INACTIVE
        membership.invitation_token_digest = ""
        membership.previous_invitation_digest = ""
        membership.previous_invitation_expires_at = None
        membership.save(update_fields=["status", "invitation_token_digest", "previous_invitation_digest", "previous_invitation_expires_at", "updated_at"])
        record(membership, request.user, StudioInvitationEvent.Action.REVOKED)
        messages.success(request, "Invitation revoked.")
    elif action == "resend":
        if (membership.invitation_sent_at and
                timezone.now() - membership.invitation_sent_at < INVITATION_RESEND_COOLDOWN):
            messages.error(request, "Please wait one minute before resending this invitation.")
            return redirect("photographer_workspace:team_members")
        try:
            from .invitation_delivery import rotate_invitation_after_delivery
            with transaction.atomic():
                rotate_invitation_after_delivery(request, membership)
                record(membership, request.user, StudioInvitationEvent.Action.RESENT)
        except RuntimeError:
            messages.error(request, "The invitation could not be sent. Please try again.")
        else:
            messages.success(request, "Replacement invitation queued.")
    else:
        return HttpResponse(status=404)
    return redirect("photographer_workspace:team_members")


@require_http_methods(["GET", "POST"])
def invitation_accept(request, token):
    membership = find_valid_invitation(token)
    if not membership:
        return render(request, "photographer_workspace/team/invitation_invalid.html", status=410)
    invited_email = User.objects.normalize_email(membership.invitation_email).lower()
    if not request.user.is_authenticated:
        return render(request, "photographer_workspace/team/invitation_accept.html", {
            "membership": membership, "role_summary": ROLE_SUMMARIES[membership.role], "token": token,
            "login_url": f'{reverse("accounts:login")}?{urlencode({"next": request.get_full_path()})}',
            "signup_url": f'{reverse("accounts:photographer-signup")}?{urlencode({"next": request.get_full_path()})}',
        })
    email_matches = User.objects.normalize_email(request.user.email).lower() == invited_email
    if request.method == "POST" and email_matches:
        if not request.user.email_verified or not request.user.can_login:
            return HttpResponse(status=403)
        choice = request.POST.get("decision")
        if choice not in {"accept", "decline"}:
            return HttpResponse(status=400)
        with transaction.atomic():
            current = find_valid_invitation(token, lock=True)
            if not current:
                return render(request, "photographer_workspace/team/invitation_invalid.html", status=410)
            if User.objects.normalize_email(current.invitation_email).lower() != User.objects.normalize_email(request.user.email).lower():
                return HttpResponse(status=403)
            current.invitation_token_digest = ""
            current.previous_invitation_digest = ""
            current.previous_invitation_expires_at = None
            if choice == "accept":
                if current.studio.user_id == request.user.pk:
                    return render(request, "photographer_workspace/team/invitation_invalid.html", status=409)
                duplicate = StudioMembership.objects.filter(studio=current.studio, user=request.user).exclude(pk=current.pk).exists()
                if duplicate:
                    return render(request, "photographer_workspace/team/invitation_invalid.html", status=409)
                if current.access_role_id and (current.access_role.archived or current.access_role.protected or current.access_role.studio_id != current.studio_id):
                    return render(request, "photographer_workspace/team/invitation_invalid.html", status=410)
                current.user = request.user
                current.status = StudioMembership.Status.ACTIVE
                current.save(update_fields=["user", "status", "invitation_token_digest", "previous_invitation_digest", "previous_invitation_expires_at", "updated_at"])
                record(current, request.user, StudioInvitationEvent.Action.ACCEPTED)
            else:
                current.status = StudioMembership.Status.INACTIVE
                current.save(update_fields=["status", "invitation_token_digest", "previous_invitation_digest", "previous_invitation_expires_at", "updated_at"])
                record(current, request.user, StudioInvitationEvent.Action.DECLINED)
        return render(request, "photographer_workspace/team/invitation_result.html", {"accepted": choice == "accept", "membership": current})
    return render(request, "photographer_workspace/team/invitation_accept.html", {
        "membership": membership, "role_summary": ROLE_SUMMARIES[membership.role], "token": token,
        "email_mismatch": not email_matches,
    })


def team_overview(request):
    """Owner-scoped team snapshot built only from records that exist today."""
    profile = request.studio_access.studio
    filters = parse_team_filters(request.GET)
    selected_date, selected_location = filters["date"], filters["location"]
    search_term, selected_role, selected_availability = filters["q"], filters["role"], filters["availability"]
    locations, day_sessions, upcoming, day_start, day_end = studio_sessions(profile, selected_date, selected_location)
    upcoming_end = day_end + timedelta(days=14)

    from apps.dashboard.team_operations import snapshot
    now = timezone.now()
    metrics = snapshot(profile, day_start, day_end, upcoming_end, now)
    owner_name = profile.user.full_name or profile.display_name or profile.user.email
    initials = "".join(part[0] for part in owner_name.split()[:2]).upper() or "LP"
    owner_location = ", ".join(part for part in (profile.city, profile.state, profile.country) if part) or "Location not configured"
    workload_rows = metrics["rows"]
    confirmed = sum(session.status == ClientSession.Status.CONFIRMED for session in day_sessions)
    member_matches = True

    def assignment_row(session):
        ids = metrics["assigned"].get(session.pk, {None})
        names = [metrics["names"][pk] for pk in ids if pk in metrics["names"]]
        conflict = session.pk in metrics["conflicts"]
        missing = not ids or any(pk not in metrics["names"] for pk in ids)
        attention = session.status != ClientSession.Status.COMPLETED and (conflict or missing or not session.location.strip())
        return {"session": session, "assigned_names": names, "missing_assignment": missing, "needs_attention": attention,
                "status": "Conflict" if conflict else "Unassigned" if missing else session.get_status_display(),
                "tone": "danger" if conflict else "warning" if missing else "success"}

    today_assignments = [assignment_row(s) for s in day_sessions]
    upcoming_assignments = [assignment_row(s) for s in upcoming if s.status != ClientSession.Status.COMPLETED and s.event_kind == ClientSession.EventKind.BOOKING]
    upcoming_assignments.sort(key=lambda row: (not row["needs_attention"], row["session"].starts_at))
    alerts = []
    for row in today_assignments + upcoming_assignments:
        if not row["needs_attention"]:
            continue
        session = row["session"]
        alerts.append({"severity": "Attention", "tone": "attention", "icon": "bi-calendar2-x",
            "title": row["status"] if row["status"] in ("Conflict", "Unassigned") else "Location missing",
            "explanation": "Review assignment, scheduling conflicts or missing location.",
            "affected": session.display_title, "action": "Review booking",
            "url": reverse("photographer_workspace:booking_detail", args=[session.pk])})
    for row in workload_rows:
        if row["available_hours"] is None:
            alerts.append({"severity": "Information", "tone": "information", "icon": "bi-info-circle",
                "title": "Availability not configured", "explanation": "Configure working hours to calculate capacity.",
                "affected": row["name"], "action": "View members",
                "url": reverse("photographer_workspace:team_members")})
    activity = [{"title": event.action.replace("_", " ").title(),
                 "description": event.membership.email, "at": event.occurred_at, "icon": "bi-person-gear"}
                for event in StudioMembershipEvent.objects.filter(membership__studio=profile)
                .select_related("membership__user").order_by("-occurred_at")[:10]]
    unassigned = sum(row["missing_assignment"] and row["session"].status != ClientSession.Status.COMPLETED and row["session"].event_kind == ClientSession.EventKind.BOOKING for row in today_assignments)
    kpis = [
        {"label": "Active Team Members", "value": metrics["active_count"], "status": "Current", "icon": "bi-people"},
        {"label": "Available Today", "value": sum(row["ready"] for row in workload_rows), "status": "Configured capacity only", "icon": "bi-person-check"},
        {"label": "On Assignment", "value": sum(row["busy"] for row in workload_rows), "status": "In progress", "icon": "bi-camera"},
        {"label": "Unassigned shoots", "value": unassigned, "status": "Needs review" if unassigned else "Clear", "icon": "bi-exclamation-diamond"},
    ]
    upcoming_assignments = upcoming_assignments[:5]

    preview_events = _schedule_booking_events([row["session"] for row in upcoming_assignments], owner_name, can_view_financials=request.studio_access.allows_view("financials"), can_view_contracts=request.studio_access.membership is None)
    for event in preview_events:
        event["drawer_id"] = f"team-booking-{event['id']}"
        event["duration"] = str(round((event["ends_at"] - event["starts_at"]).total_seconds() / 60)) + " min"
        event["actions"] = [
            {"label": "Open Full Booking", "type": "link", "url": event["url"], "priority": "primary", "icon": "bi-arrow-right"},
            *([{"label": "Edit Booking", "type": "edit", "priority": "secondary", "icon": "bi-pencil"}] if not event["marketplace_booking"] and event["status_key"] != ClientSession.Status.CANCELLED else []),
        ]

    context = _dashboard_context(request, "team_overview", "Team Overview")
    context.update({
        "schedule_events": preview_events,
        "event_form_types": [("booking", "Booking", "bi-camera")],
        "booking_clients": scope_assigned(Client.objects.all(), request.studio_access).order_by("first_name", "last_name"),
        "schedule_members": StudioMembership.objects.filter(studio=profile, status=StudioMembership.Status.ACTIVE).select_related("user"),
        "studio_timezone": str(studio_timezone(profile)),
        "booking_status_options": ClientSession.Status.choices,
        "selected_date": selected_date,
        "is_today": selected_date == timezone.localdate(),
        "selected_location": selected_location,
        "search_term": search_term,
        "selected_role": selected_role,
        "selected_availability": selected_availability,
        "display_state": "ready",
        "member_matches": member_matches,
        "owner_location": owner_location,
        "kpis": kpis,
        "locations": locations,
        "day_sessions": day_sessions,
        "today_assignments": today_assignments,
        "upcoming_sessions": upcoming,
        "upcoming_assignments": upcoming_assignments,
        "upcoming_end": upcoming_end.date(),
        "recent_activity": activity,
        "workload_rows": workload_rows,
        "team_alerts": alerts,
        "owner_name": owner_name,
        "owner_initials": initials,
        "confirmed_count": confirmed,
        "tentative_count": sum(session.status == ClientSession.Status.TENTATIVE for session in day_sessions),
        "capacity_percent": None,
        "total_hours": None,
        "last_updated": timezone.now(),
        "is_solo": metrics["active_count"] <= 1,
        "is_multi_location": len(locations) > 1,
    })
    return render(request, "photographer_workspace/team/overview.html", context)
