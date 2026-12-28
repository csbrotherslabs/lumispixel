"""Local SS1 operator CLI. Never launched by the HTTP gateway."""
import argparse
from io import BytesIO
import json
import re
from uuid import UUID

from django.conf import settings
from django.http import HttpRequest
from PIL import Image

from .ss1_stage import LOCAL, Selection, configure, profile_problems, read_only, verify


def validate_storage(profile):
    """Require positive development identification before writing any preview."""
    from .ss1_stage import validate_dev

    validate_dev(profile)
    if getattr(profile, "SS1_SITE_FIXTURE", False):
        return
    buckets = (profile.B2_BUCKET_NAME, profile.B2_SITE_BUCKET_NAME,
               profile.B2_PRIVATE_UPLOAD_BUCKET_NAME)
    if len(set(buckets)) != 3 or not all(
        re.search(r"(^|[._-])dev(elopment)?([._-]|$)", bucket, re.I)
        and "prod" not in bucket.lower() for bucket in buckets
    ):
        raise ValueError("Use three distinct development-labelled B2 buckets. No preview written.")


def candidates():
    from apps.galleries.sharing_policy import preference, public_preview
    from .service import galleries, resolve

    rows = galleries().filter(visibility="public", status__in=("published", "delivered"),
                              archived_at=None, deleted_at=None).order_by("pk")
    if getattr(settings, "SS1_SITE_FIXTURE", False):
        from .ss1_stage import SITE_TITLE
        rows = rows.filter(name=SITE_TITLE)
    return [{"gallery": str(g.public_id), "title": g.name, "cover_ready_for_generation": bool(resolve(g))}
            for g in rows if public_preview(g) and preference(g, "show_title")]


def prepare(key, title):
    from apps.galleries.sharing_policy import preference
    from .imaging import LIMIT, SIZE
    from .service import current, galleries, refresh, resolve
    from .views import image

    with read_only():
        gallery = galleries().filter(public_id=key).first()
        source = resolve(gallery)
        if not source or not preference(gallery, "show_title") or gallery.name != title:
            raise ValueError("Expected a listed public test gallery with matching title and approved cover.")
    outcome = refresh(key)
    if outcome not in ("generated", "unchanged"):
        raise ValueError("Preview unavailable or changed. Recheck gallery eligibility.")
    with read_only():
        row = current(key)
        if not row or row.revision != source.revision:
            raise ValueError("Gallery changed. Select it again.")
        item = Selection(key, row.pk)
        request = HttpRequest()
        request.method = "GET"
        response = image(request, key, row.pk)
        data = response.content
        if response.status_code != 200 or len(data) >= LIMIT:
            raise ValueError("Stored preview could not be verified.")
        with Image.open(BytesIO(data)) as photo:
            if photo.format != "JPEG" or photo.size != SIZE or photo.getexif():
                raise ValueError("Stored preview did not pass JPEG validation.")
            photo.load()
    print(f"Verified {outcome} JPEG, 1200 x 630, {len(data)} bytes, no EXIF.")
    print(f"python -m apps.social_previews.ss1_stage --gallery {key} --cover {item.version}")
    print(f"http://{LOCAL}{item.path}")
    return item


def validate_candidate(bucket, site, private):
    for reserved, role in ((site, "site media"), (private, "private uploads")):
        if reserved and bucket.casefold() == reserved.strip().casefold():
            raise ValueError(f"That bucket is reserved for {role}. Select a separate private development gallery bucket.")
    if not re.fullmatch(r"[a-zA-Z0-9-]{6,63}", bucket) or not re.search(
            r"(^|-)dev(elopment)?(-|$)", bucket, re.I) or "prod" in bucket.lower():
        raise ValueError("Specify the separate development-labelled gallery bucket.")


def session_environment(parent, bucket, key_id, secret):
    """Only the child CMD and processes it starts receive these overrides."""
    validate_candidate(bucket, parent.get("B2_SITE_BUCKET_NAME"), parent.get("B2_PRIVATE_UPLOAD_BUCKET_NAME"))
    if not key_id.strip() or not secret.strip():
        raise ValueError("Both development B2 key fields are required.")
    return dict(parent, B2_BUCKET_NAME=bucket, B2_ACCESS_KEY_ID=key_id,
                B2_SECRET_ACCESS_KEY=secret, SOCIAL_PREVIEWS_ENABLED="False",
                CELERY_BROKER_URL="memory://", CELERY_RESULT_BACKEND="cache+memory://",
                DJANGO_EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend",
                EMAIL_DEV_LIVE_ENABLED="False", EMAIL_BREVO_PRODUCTION_ENABLED="False",
                DJANGO_SETTINGS_MODULE="config.settings", PROMPT="[SS1 DEV] $P$G ")


def prompt_bucket(profile):
    print("Choose the private development gallery bucket in region", profile.B2_REGION)
    print("Excluded site media bucket:", profile.B2_SITE_BUCKET_NAME)
    print("Excluded private uploads bucket:", profile.B2_PRIVATE_UPLOAD_BUCKET_NAME)
    bucket = input("Development gallery bucket name: ").strip()
    validate_candidate(bucket, profile.B2_SITE_BUCKET_NAME, profile.B2_PRIVATE_UPLOAD_BUCKET_NAME)
    return bucket


def site_environment(parent):
    # No gallery bucket assignment. Django's private upload backend owns the test cover.
    return dict(parent, GALLERY_STORAGE_BACKEND="local", B2_BUCKET_NAME="",
                B2_ACCESS_KEY_ID="", B2_SECRET_ACCESS_KEY="", SS1_SITE_FIXTURE="1",
                SOCIAL_PREVIEWS_ENABLED="False", SOCIAL_PHOTO_EXPORTS_ENABLED="False",
                CELERY_BROKER_URL="memory://", CELERY_RESULT_BACKEND="cache+memory://",
                DJANGO_EMAIL_BACKEND="django.core.mail.backends.dummy.EmailBackend",
                EMAIL_DEV_LIVE_ENABLED="False", EMAIL_BREVO_PRODUCTION_ENABLED="False",
                DJANGO_SETTINGS_MODULE="config.settings", PROMPT="[SS1 SITE] $P$G ")


def session(site=False):
    import getpass
    import os
    import subprocess
    import sys
    import warnings

    if os.name != "nt" or not sys.stdin.isatty():
        raise ValueError("Start --session from an interactive Windows Command Prompt.")
    # Read the normal profile before overriding B2_BUCKET_NAME in the subprocess.
    parent = os.environ.copy()
    if site:
        env = site_environment(parent)
    else:
        os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
        bucket = prompt_bucket(settings)
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key_id = getpass.getpass("Development application key ID (hidden): ").strip()
            secret = getpass.getpass("Development application key (hidden): ").strip()
        env = session_environment(parent, bucket, key_id, secret)
    for module, flag in (("ss1_prepare", "--diagnose"), ("ss1_stage", "--check")):
        code = subprocess.call([sys.executable, "-m", "apps.social_previews." + module, flag], env=env)
        if code:
            raise SystemExit(code)
    print("SS1 session ready. Use exit to return to the parent shell.", flush=True)
    shell = os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe")
    raise SystemExit(subprocess.call([shell, "/d"], env=env))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--site-session", action="store_true")
    action.add_argument("--session", action="store_true")
    action.add_argument("--diagnose", action="store_true")
    action.add_argument("--list", action="store_true")
    action.add_argument("--prepare", type=UUID, metavar="GALLERY_UUID")
    args = parser.parse_args()
    if args.session or args.site_session:
        try:
            return session(site=args.site_session)
        except ValueError as exc:
            parser.error(str(exc))
    if args.diagnose:
        from .ss1_stage import load_profile
        load_profile()
        problems = profile_problems(settings)
        if problems:
            parser.error("SS1 profile blocked - " + ", ".join(problems))
        try:
            validate_storage(settings)
        except ValueError as exc:
            parser.error(str(exc))
        print("Development profile and bucket labels passed. No remote access attempted.")
        return
    try:
        configure(None, None, prepare=bool(args.prepare))
        verify(None)
        if args.list:
            with read_only():
                rows = candidates()
            print(json.dumps(rows, indent=2) if rows else "No eligible public test galleries.")
            return
        validate_storage(settings)
        title = input("Enter the exact title of the approved public test gallery: ")
        if not title.strip():
            parser.error("A test gallery title is required.")
        prepare(args.prepare, title)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
