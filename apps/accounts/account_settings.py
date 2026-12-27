from django import forms
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from apps.dashboard.workspace_selection import workspace_settings_destination
from django.views.decorators.http import require_http_methods

from apps.clients.forms import ClientOnboardingProfileForm

from .models import ClientProfile
from .erasure import assess_account_erasure


class AccountSettingsForm(ClientOnboardingProfileForm):
    """Account-only upload constraints; keep onboarding behavior unchanged."""

    def clean_profile_photo(self):
        photo = self.cleaned_data.get("profile_photo")
        if self.files.get(self.add_prefix("profile_photo")) and photo:
            if photo.size > 5 * 1024 * 1024:
                raise forms.ValidationError("Choose an image no larger than 5 MB.")
            if getattr(getattr(photo, "image", None), "format", None) not in {"JPEG", "PNG", "WEBP"}:
                raise forms.ValidationError("Choose a JPG, PNG or WebP image.")
        return photo


@login_required
@require_http_methods(["GET", "POST"])
def account_settings(request):
    """Person-level settings shared by every LumisPixel role/context."""
    user = request.user
    if not user.can_login:
        return redirect("accounts:post-login-redirect")

    # ClientProfile currently owns the personal photo/location/preferences fields.
    # Reuse it as a compatibility store even for photographer-only accounts while
    # User remains authoritative for the person's name and sign-in identity.
    profile, _ = ClientProfile.objects.get_or_create(user=user)
    account_photo_url = profile.profile_photo.url if profile.profile_photo else ""
    account_name = user.full_name or user.email
    account_initials = "".join(part[0].upper() for part in (user.first_name, user.last_name) if part) or user.email[:1].upper()
    form = AccountSettingsForm(
        request.POST if request.method == "POST" else None,
        request.FILES or None,
        instance=profile,
        user=user,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        section = "#preferences" if request.POST.get("settings_section") == "preferences" else ""
        return redirect(f"{reverse('accounts:account-settings')}?saved=1{section}")

    return render(request, "accounts/account_settings.html", {
        "form": form,
        "profile": profile,
        "account_photo_url": account_photo_url,
        "photo_clear_requested": bool(request.POST.get("profile_photo-clear")) and not request.FILES.get("profile_photo"),
        "account_name": account_name,
        "account_initials": account_initials,
        "saved": request.GET.get("saved") == "1",
        "back_url": reverse("accounts:post-login-redirect"),
        "workspace_settings_url": workspace_settings_destination(user),
        "erasure_dependencies": assess_account_erasure(user),
    })
