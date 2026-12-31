"""A gallery viewing grant never substitutes for a recipient or an owner."""
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_POST

from .models import GalleryPassword


@sensitive_variables()
def prepare_password(gallery, password):
    if gallery.visibility != "password":
        return None
    if not password and GalleryPassword.objects.filter(gallery=gallery).exists():
        return None
    if not 15 <= len(password) <= 128 or not password.strip() or password != password.strip():
        raise ValidationError("Use 15–128 characters without leading or trailing spaces.")
    validate_password(password)
    return make_password(password)


def _key(gallery):
    return "gallery_lock_" + str(gallery.public_id)


def _stamp(lock):
    return salted_hmac("gallery-view", f"{lock.pk}:{lock.encoded}", algorithm="sha256").hexdigest()


def unlocked(request, gallery):
    grant = request.session.get(_key(gallery))
    if not grant or grant.get("until", 0) <= timezone.now().timestamp():
        return False
    lock = GalleryPassword.objects.filter(gallery_id=gallery.pk).only("encoded").first()
    return bool(lock and grant.get("stamp") == _stamp(lock))


def _photo(request):
    value = (request.POST if request.method == "POST" else request.GET).get("photo", "")
    return value if value.isascii() and value.isdigit() and len(value) <= 18 else ""


@never_cache
def challenge(request, gallery, error="", status=200):
    response = render(request, "galleries/password_gate.html",
                      {"gallery_id": gallery.public_id, "error": error, "photo": _photo(request)}, status=status)
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "same-origin"
    return response


@transaction.atomic
@sensitive_variables()
def verify(gallery, password, address):
    # Bound the number of hashes across processes, even if cookies are cleared.
    lock = GalleryPassword.objects.select_for_update().filter(gallery=gallery).first()
    if not lock:
        return None
    now = timezone.now()
    if not lock.window or now >= lock.window + timedelta(minutes=5):
        lock.window, lock.failures = now, {}
    bucket = salted_hmac("gallery-attempt", address or "unknown").hexdigest()
    attempts = lock.failures.get(bucket, 0)
    if attempts >= 5 or sum(lock.failures.values()) >= 50:
        return "limited"
    if 15 <= len(password) <= 128 and check_password(password, lock.encoded):
        lock.failures.pop(bucket, None)
        result = _stamp(lock)
    else:
        lock.failures[bucket] = attempts + 1
        result = None
    lock.save(update_fields=["window", "failures"])
    return result


@never_cache
@require_POST
@sensitive_post_parameters("gallery_password")
@csrf_protect
def unlock(request, public_id):
    from apps.dashboard.tenant_integrity import consistent
    from apps.galleries.models import Gallery
    from apps.galleries.views import _delivery_configuration

    gallery = get_object_or_404(
        consistent(Gallery.objects.all()), public_id=public_id, visibility="password",
        archived_at__isnull=True, deleted_at__isnull=True,
        status__in=[Gallery.Status.PUBLISHED, Gallery.Status.DELIVERED],
    )
    policy, _ = _delivery_configuration(gallery)
    if not policy.view_gallery or (gallery.expires_at and gallery.expires_at <= timezone.now()
                                   and policy.automatic_gallery_lock):
        raise Http404
    stamp = verify(gallery, request.POST.get("gallery_password", ""), request.META.get("REMOTE_ADDR"))
    if stamp == "limited":
        response = challenge(request, gallery, "Too many attempts. Try again in five minutes.", 429)
        response["Retry-After"] = "300"
        return response
    if not stamp:
        return challenge(request, gallery, "Couldn’t unlock this gallery. Check the password or contact the photographer.", 403)
    request.session.cycle_key()
    request.session[_key(gallery)] = {
        "stamp": stamp, "until": int((timezone.now() + timedelta(hours=8)).timestamp()),
    }
    url = reverse("galleries:stable_gallery_access", args=[public_id])
    photo = _photo(request)
    return redirect(url + ("?photo=" + photo if photo else ""))
