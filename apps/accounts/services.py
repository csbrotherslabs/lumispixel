from dataclasses import dataclass
from smtplib import SMTPException

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .models import ClientProfile, PhotographerProfile

SIGNUP_INTENTS = {"find_photos", "marketplace", "general"}
PHOTOGRAPHER_FIRST_ONBOARDING_STEP = 1

User = get_user_model()


class DuplicateEmailError(Exception):
    pass


class EmailDeliveryError(Exception):
    """Raised when a verification email cannot be handed off to the email backend."""


class EmailVerificationTokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}{user.password}{user.email}{user.email_verified}{user.email_verified_at}{timestamp}"

    def check_token(self, user, token):
        """Validate verification tokens with their own bounded lifetime.

        Django's PasswordResetTokenGenerator otherwise uses PASSWORD_RESET_TIMEOUT,
        which couples two security flows that should be independently configurable.
        """
        if not (user and token):
            return False
        try:
            ts_b36, _ = token.split("-")
            timestamp = int(ts_b36, 36)
        except (TypeError, ValueError):
            return False
        if not super().check_token(user, token):
            return False
        age = self._num_seconds(self._now()) - timestamp
        return age <= settings.EMAIL_VERIFICATION_TIMEOUT_SECONDS


email_verification_token = EmailVerificationTokenGenerator()


def normalize_signup_intent(intent):
    return intent if intent in SIGNUP_INTENTS else "general"


@dataclass(frozen=True)
class SignupPayload:
    first_name: str
    last_name: str
    email: str
    password: str


def _create_base_user(payload, role):
    return User.objects.create_user(
        email=payload.email,
        password=payload.password,
        first_name=payload.first_name,
        last_name=payload.last_name,
        primary_role=role,
        last_active_workspace=User.Workspace.PHOTOGRAPHER if role == User.PrimaryRole.PHOTOGRAPHER else User.Workspace.CLIENT,
        account_status=User.AccountStatus.PENDING_EMAIL_VERIFICATION,
        email_verified=False,
        onboarding_completed=False,
        terms_accepted_at=timezone.now(),
        privacy_policy_accepted_at=timezone.now(),
    )


def create_client_account(payload):
    try:
        with transaction.atomic():
            if User.objects.filter(email__iexact=payload.email).exists():
                raise DuplicateEmailError
            user = _create_base_user(payload, User.PrimaryRole.CLIENT)
            ClientProfile.objects.get_or_create(user=user)
            return user
    except IntegrityError as exc:
        raise DuplicateEmailError from exc


def create_client_profile(user):
    """Add personal photo access without changing professional capabilities."""
    with transaction.atomic():
        profile, created = ClientProfile.objects.get_or_create(
            user=user,
            defaults={"display_name": user.display_name},
        )
        if user.last_active_workspace != User.Workspace.CLIENT:
            user.last_active_workspace = User.Workspace.CLIENT
            user.save(update_fields=["last_active_workspace", "updated_at"])
        return profile, created


def create_photographer_account(payload):
    try:
        with transaction.atomic():
            if User.objects.filter(email__iexact=payload.email).exists():
                raise DuplicateEmailError
            user = _create_base_user(payload, User.PrimaryRole.PHOTOGRAPHER)
            profile, created = PhotographerProfile.objects.get_or_create(
                user=user,
                defaults={
                    "display_name": user.display_name,
                    "verification_status": PhotographerProfile.VerificationStatus.NOT_STARTED,
                    "onboarding_step": PHOTOGRAPHER_FIRST_ONBOARDING_STEP,
                },
            )
            if created:
                from apps.internal_ops.iw14_events import capture_creation
                capture_creation("workspace.signup", source_id=profile.pk, workspace_id=profile.pk)
            return user
    except IntegrityError as exc:
        raise DuplicateEmailError from exc


def create_photographer_workspace(user):
    """Add an owned photography workspace without replacing personal access."""
    with transaction.atomic():
        profile, created = PhotographerProfile.objects.get_or_create(
            user=user,
            defaults={
                "display_name": user.display_name,
                "verification_status": PhotographerProfile.VerificationStatus.NOT_STARTED,
                "onboarding_step": PHOTOGRAPHER_FIRST_ONBOARDING_STEP,
            },
        )
        if created:
            from apps.internal_ops.iw14_events import capture_creation
            capture_creation("workspace.enabled", source_id=profile.pk, workspace_id=profile.pk)
        if user.last_active_workspace != User.Workspace.PHOTOGRAPHER:
            user.last_active_workspace = User.Workspace.PHOTOGRAPHER
            user.save(update_fields=["last_active_workspace", "updated_at"])
        return profile, created


def build_public_url(request, path="/"):
    normalized_path = path if path.startswith("/") else f"/{path}"
    if settings.PUBLIC_BASE_URL:
        return f"{settings.PUBLIC_BASE_URL}{normalized_path}"
    return request.build_absolute_uri(normalized_path)


def build_verification_url(request, user):
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    path = reverse("accounts:verify-email", kwargs={"uidb64": uidb64, "token": token})
    return build_public_url(request, path)


def send_verification_email(request, user):
    verification_url = build_verification_url(request, user)
    from hashlib import sha256
    from apps.notifications.intents import require_email
    event_key = f"account.verify:{user.pk}:{sha256(verification_url.encode()).hexdigest()}"
    require_email(event_key=event_key, recipients=[user.email], kind="account.verify")
    context = {
        "user": user,
        "verification_url": verification_url,
        "brand_name": "LumisPixel",
        "site_url": build_public_url(request),
    }
    subject = "Verify your LumisPixel email address"
    text_body = render_to_string("accounts/email/verify_email.txt", context)
    html_body = render_to_string("accounts/email/verify_email.html", context)

    from hashlib import sha256
    from datetime import timedelta
    from django.utils.crypto import salted_hmac
    from django.utils import timezone
    state = salted_hmac("email-lifecycle-account", str(user.pk) + "|" + user.email + "|" + str(user.password) + "|" + str(getattr(user, "email_verified_at", ""))).hexdigest()
    from apps.notifications.email_delivery import queue_transactional_email
    from django.core.exceptions import ValidationError
    try:
        delivery = queue_transactional_email(
            event_key=event_key,
            subject=subject, plain_body=text_body, html_body=html_body, recipients=[user.email],
            sensitive=True, expires_at=timezone.now()+timedelta(seconds=min(settings.EMAIL_VERIFICATION_TIMEOUT_SECONDS, settings.PASSWORD_RESET_TIMEOUT)),
            supersession_scope=f"account.verify:{user.pk}", lifecycle_kind="account.verify", lifecycle_context={"user_id": str(user.pk), "state": state})
    except (ValueError, ValidationError, ImproperlyConfigured) as exc:
        raise EmailDeliveryError("Verification email could not be queued.") from exc
    if not delivery:
        raise EmailDeliveryError("Verification email could not be queued.")

    return True
