import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import Resolver404, resolve, reverse
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.internal_ops.iw13_security import observe, observe_privileged_login

from .decorators import safe_next_url
from .forms import ClientSignupForm, EmailAuthenticationForm, PhotographerSignupForm
from .models import ClientProfile, PhotographerProfile, User
from .login_throttle import begin as begin_login_attempt, finish as finish_login_attempt, ThrottleUnavailable
from config.auth_throttle_policy import InvalidIngress
from .services import (
    EmailDeliveryError,
    create_client_profile,
    create_photographer_workspace,
    email_verification_token,
    normalize_signup_intent,
    send_verification_email,
)

SIGNUP_INTENT_SESSION_KEY = "signup_intent"
AUTH_NEXT_SESSION_KEY = "auth_next_url"
PENDING_USER_SESSION_KEY = "pending_verification_user_id"
VERIFICATION_DELIVERY_SESSION_KEY = "verification_email_delivery_status"
logger = logging.getLogger(__name__)


def _login_admission_unavailable():
    logger.warning("Login admission unavailable")
    response = HttpResponse("Login is temporarily unavailable. Please try again later.", status=503)
    response["Cache-Control"] = "no-store"
    response["Retry-After"] = "5"
    return response


def _post_login_url(request, next_url=""):
    url = reverse("accounts:post-login-redirect")
    safe = safe_next_url(request, next_url)
    return f"{url}?next={safe}" if safe else url


def _store_auth_flow(request, *, intent="general", next_url="", persist_default=True):
    intent = normalize_signup_intent(intent)
    # A plain Get Started visit does not need an otherwise empty session.
    # Once a flow exists, retain the existing reset-to-general semantics.
    if persist_default or intent != "general" or SIGNUP_INTENT_SESSION_KEY in request.session:
        if request.session.get(SIGNUP_INTENT_SESSION_KEY) != intent:
            request.session[SIGNUP_INTENT_SESSION_KEY] = intent
    safe = safe_next_url(request, next_url)
    if safe:
        if request.session.get(AUTH_NEXT_SESSION_KEY) != safe:
            request.session[AUTH_NEXT_SESSION_KEY] = safe
    elif AUTH_NEXT_SESSION_KEY in request.session:
        request.session.pop(AUTH_NEXT_SESSION_KEY)
    return safe


def _pending_user(request):
    if request.user.is_authenticated:
        return request.user
    user_id = request.session.get(PENDING_USER_SESSION_KEY)
    if not user_id:
        return None
    return User.objects.filter(pk=user_id).first()


def _remember_pending_user(request, user):
    request.session[PENDING_USER_SESSION_KEY] = str(user.pk)


def _set_verification_delivery_status(request, status):
    request.session[VERIFICATION_DELIVERY_SESSION_KEY] = status


def _clear_auth_flow(request):
    for key in (SIGNUP_INTENT_SESSION_KEY, AUTH_NEXT_SESSION_KEY, PENDING_USER_SESSION_KEY, VERIFICATION_DELIVERY_SESSION_KEY):
        request.session.pop(key, None)


def _is_client_account(user):
    return user.is_client


def _is_photographer_account(user):
    return user.is_photographer


def _client_destination_url(request, user, fallback_route="clients:dashboard"):
    if not user.has_client_profile and not _is_client_account(user):
        return None
    profile, _ = ClientProfile.objects.get_or_create(user=user)
    if not profile.onboarding_completed:
        return reverse("clients:setup-dashboard")
    return reverse(fallback_route)


def _photographer_destination_url(request, user, fallback_route="photographer_workspace:dashboard"):
    from apps.dashboard.workspace_selection import preferred_access, studio_destination
    from apps.dashboard.access import available_studio_accesses
    if fallback_route == "photographer_workspace:dashboard" and user.preferred_studio_id:
        accesses = available_studio_accesses(user)
        selected = preferred_access(user, accesses) or (accesses[0] if accesses else None)
        if selected is not None:
            return studio_destination(selected)
        # A stale selection is not authorization and must not create a studio.
        return None
    # Repair legacy photographer accounts whose profile was not provisioned.
    if not user.has_photographer_profile and _is_photographer_account(user):
        create_photographer_workspace(user)
    if user.has_photographer_profile:
        if not user.photographer_profile.onboarding_completed:
            return reverse("photographers:setup-dashboard")
        return reverse(fallback_route)
    if not user.studio_memberships.filter(status="active").exists():
        return None
    return reverse(fallback_route)


def _authenticated_destination_url(request, user):
    if user.required_password_reset:
        return reverse("accounts:password-reset-required")
    if not user.email_verified:
        _remember_pending_user(request, user)
        return reverse("accounts:email-verification-required")
    if user.last_active_workspace == User.Workspace.PHOTOGRAPHER:
        photographer_destination = _photographer_destination_url(request, user)
        if photographer_destination:
            return photographer_destination
    if user.last_active_workspace == User.Workspace.CLIENT:
        client_destination = _client_destination_url(request, user)
        if client_destination:
            return client_destination
    photographer_destination = _photographer_destination_url(request, user)
    if photographer_destination:
        return photographer_destination
    client_destination = _client_destination_url(request, user)
    if client_destination:
        return client_destination
    workspace_routes = {
        User.Workspace.CLIENT: "clients:dashboard",
        User.Workspace.PHOTOGRAPHER: "photographer_workspace:dashboard",
        User.Workspace.MARKETPLACE: "accounts:marketplace-dashboard",
        User.Workspace.OPERATIONS: "accounts:operations-dashboard",
    }
    route = workspace_routes.get(user.last_active_workspace)
    if user.preferred_studio_id and route == "photographer_workspace:dashboard":
        return reverse("accounts:account-settings")
    if route:
        return reverse(route)
    return reverse("accounts:post-login-redirect")


def _post_verification_redirect(request, user):
    next_url = safe_next_url(request, request.session.get(AUTH_NEXT_SESSION_KEY, ""))
    intent = normalize_signup_intent(request.session.get(SIGNUP_INTENT_SESSION_KEY, "general"))
    _clear_auth_flow(request)
    if next_url:
        return next_url
    destination = _authenticated_destination_url(request, user)
    if destination:
        return destination
    client_destination = _client_destination_url(request, user)
    if client_destination:
        return client_destination
    if intent == "marketplace":
        return reverse("accounts:marketplace-request-placeholder")
    return reverse("clients:dashboard")


@require_http_methods(["GET", "POST"])
def login_view(request):
    raw_next = request.POST.get("next") or request.GET.get("next") or ""
    next_url = safe_next_url(request, raw_next)
    if request.user.is_authenticated:
        return redirect(_post_login_url(request, next_url))
    submitted_email = request.POST.get("email", "") if request.method == "POST" else ""
    reservation = None
    if request.method == "POST" and submitted_email:
        try:
            reservation = begin_login_attempt(
                request.META, User.objects.normalize_email(submitted_email).casefold()
            )
        except InvalidIngress:
            response = HttpResponse("Invalid login request.", status=400)
            response["Cache-Control"] = "no-store"
            return response
        except ThrottleUnavailable:
            return _login_admission_unavailable()
        if reservation is None:
            observe("login_throttled")
            response = HttpResponse("Too many login attempts. Please try again later.", status=429)
            response["Cache-Control"] = "no-store"
            return response
    form = EmailAuthenticationForm(request, data=request.POST or None)
    valid = request.method == "POST" and form.is_valid()
    if reservation is not None:
        try:
            finish_login_attempt(reservation, successful=valid)
        except ThrottleUnavailable:
            return _login_admission_unavailable()
    if valid:
        if reservation is None:
            return _login_admission_unavailable()
        user = form.get_user()
        if not user.email_verified:
            observe("verify_required")
            _remember_pending_user(request, user)
            _store_auth_flow(request, next_url=next_url, intent=request.session.get(SIGNUP_INTENT_SESSION_KEY, "general"))
            messages.info(request, "Please verify your email address before continuing.")
            return redirect("accounts:verification-pending")
        login(request, user)
        observe_privileged_login(user)
        request.session.set_expiry(
            settings.SESSION_COOKIE_AGE if form.cleaned_data.get("remember") else 0
        )
        return redirect(_post_login_url(request, next_url))
    if request.method == "POST" and submitted_email:
        observe("login_rejected")
    return render(request, "login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("core:index")


@require_GET
def get_started(request):
    safe = _store_auth_flow(request, next_url=request.GET.get("next", ""),
                            intent=request.GET.get("intent", "general"), persist_default=False)
    context = {"next": safe}
    if request.user.is_authenticated:
        owned_profile = request.user.photographer_profile if request.user.has_photographer_profile else None
        has_team_membership = request.user.studio_memberships.filter(status="active").exists()
        context.update({
            "has_client_profile": request.user.has_client_profile,
            "owned_photographer_profile": owned_profile,
            "has_team_membership": has_team_membership,
            "photographer_destination": (
                reverse("photographers:setup-dashboard")
                if owned_profile and not owned_profile.onboarding_completed
                else reverse("photographer_workspace:dashboard")
            ) if owned_profile or has_team_membership else "",
        })
    return render(request, "accounts/get_started.html", context)


def _authenticated_signup_redirect(request, account_type):
    next_url = safe_next_url(request, request.GET.get("next", ""))
    if next_url:
        return redirect(next_url)
    return redirect(_authenticated_destination_url(request, request.user))


def _signup_view(request, form_class, template_name, account_type):
    intent = normalize_signup_intent(request.GET.get("intent") or request.POST.get("intent") or "general")
    next_url = _store_auth_flow(request, intent=intent, next_url=request.GET.get("next") or request.POST.get("next") or "")
    if request.user.is_authenticated:
        return _authenticated_signup_redirect(request, account_type)
    form = form_class(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        if user:
            _remember_pending_user(request, user)
            try:
                send_verification_email(request, user)
            except EmailDeliveryError:
                _set_verification_delivery_status(request, "failed")
                messages.warning(request, "We could not queue the verification email right now. Please try again.")
            else:
                _set_verification_delivery_status(request, "sent")
                messages.success(request, "We sent a verification email. Please check your inbox to continue.")
            return redirect("accounts:verification-pending")
    return render(request, template_name, {"form": form, "intent": intent, "next": next_url})


@require_http_methods(["GET", "POST"])
def client_signup(request):
    return _signup_view(request, ClientSignupForm, "accounts/signup_client.html", "client")


@require_http_methods(["GET", "POST"])
def photographer_signup(request):
    raw_next = request.GET.get("next") or request.POST.get("next") or ""
    invitation_next = safe_next_url(request, raw_next)
    try:
        is_team_invitation = resolve(invitation_next).view_name == "photographer_workspace:invitation_accept"
    except Resolver404:
        is_team_invitation = False
    if is_team_invitation:
        return _signup_view(request, ClientSignupForm, "accounts/signup_client.html", "client")
    return _signup_view(request, PhotographerSignupForm, "accounts/signup_photographer.html", "photographer")


@require_GET
def verification_pending(request):
    user = _pending_user(request)
    email = user.email if user else ""
    is_verified = bool(user and user.email_verified)
    delivery_status = request.session.get(VERIFICATION_DELIVERY_SESSION_KEY, "unknown")
    return render(
        request,
        "accounts/verification_pending.html",
        {
            "pending_email": email,
            "is_verified": is_verified,
            "can_resend": bool(user and not is_verified),
            "continue_url": _authenticated_destination_url(request, user) if is_verified else "",
            "delivery_status": delivery_status,
        },
    )


@require_GET
def verify_email(request, uidb64, token):
    try:
        user_id = force_str(urlsafe_base64_decode(uidb64))
    except (TypeError, ValueError, OverflowError):
        return render(request, "accounts/verification_result.html", {"success": False}, status=400)

    with transaction.atomic():
        try:
            user = User.objects.select_for_update().filter(pk=user_id).first()
        except (TypeError, ValueError, ValidationError):
            return render(request, "accounts/verification_result.html", {"success": False}, status=400)
        if not user:
            return render(request, "accounts/verification_result.html", {"success": False}, status=400)
        if user.email_verified:
            messages.info(request, "Your email address is already verified.")
            return redirect(_post_verification_redirect(request, user))
        if not email_verification_token.check_token(user, token):
            return render(request, "accounts/verification_result.html", {"success": False}, status=400)
        user.mark_email_verified()
        from apps.internal_ops.iw14_events import _enabled, capture_creation
        if _enabled("IW14_EVENT_CAPTURE_ENABLED"):
            from .models import PhotographerProfile
            workspace_id = PhotographerProfile.objects.filter(user=user).values_list("pk", flat=True).first()
            if workspace_id is not None:
                capture_creation("owner.verified", source_id=workspace_id, workspace_id=workspace_id)

    login(request, user)
    messages.success(request, "Your email address has been verified.")
    return redirect(_post_verification_redirect(request, user))


@require_POST
def resend_verification(request):
    user = _pending_user(request)
    if user and not user.email_verified:
        key = f"email-verification-resend:{user.pk}"
        if not cache.get(key):
            try:
                send_verification_email(request, user)
            except EmailDeliveryError:
                _set_verification_delivery_status(request, "failed")
                messages.warning(request, "We could not queue the verification email right now. Please try again.")
            else:
                _set_verification_delivery_status(request, "sent")
                cache.set(key, True, 60)
                messages.success(request, "A new verification email was sent.")
        else:
            messages.info(request, "A verification email was sent recently. Please wait a minute before trying again.")
    return redirect("accounts:verification-pending")


@login_required
def post_login_redirect(request):
    next_url = safe_next_url(request, request.GET.get("next", ""))
    if next_url:
        return redirect(next_url)
    return redirect(_authenticated_destination_url(request, request.user))


@login_required
def photographer_onboarding_entry(request):
    return redirect(_authenticated_destination_url(request, request.user))


@login_required
@require_POST
def enable_photographer_workspace(request):
    profile, _ = create_photographer_workspace(request.user)
    from apps.dashboard.access import access_for
    from apps.dashboard.workspace_selection import remember_workspace, studio_destination
    access = access_for(request.user, studio=profile)
    remember_workspace(request.user, access=access)
    if profile.onboarding_completed:
        return redirect(studio_destination(access))
    return redirect("photographers:setup-dashboard")


@login_required
@require_POST
def enable_client_profile(request):
    profile, _ = create_client_profile(request.user)
    if profile.onboarding_completed:
        return redirect("clients:dashboard")
    return redirect("clients:setup-dashboard")


@login_required
def client_dashboard(request):
    client_destination = _client_destination_url(request, request.user)
    if client_destination and client_destination != request.path:
        return redirect(client_destination)
    return redirect("clients:dashboard")


@require_http_methods(["GET", "HEAD"])
def photo_access_guide(request):
    """Public instructions only; actual gallery and dashboard access remains protected."""
    return render(request, "accounts/photo_access_guide.html")


@login_required
def placeholder_view(request, title):
    return render(request, "accounts/placeholder.html", {"title": title})
