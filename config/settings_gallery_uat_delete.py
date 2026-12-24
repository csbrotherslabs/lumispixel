"""Local disposable gallery rehearsal only. Never imported by ordinary settings."""
import sys

from django.core.exceptions import ImproperlyConfigured

from .settings_gallery_uat import *  # noqa: F401,F403

if (sys.argv[1:3] != ["runserver", "127.0.0.1:8018"]
        or "--noreload" not in sys.argv
        or not GALLERY_DELETION_REQUESTS_ENABLED
        or not GALLERY_ASSET_REMOVAL_ENABLED):
    raise ImproperlyConfigured(
        "Deletion rehearsal requires the local review stage and runserver 127.0.0.1:8018 --noreload."
    )

GALLERY_DELETION_EXECUTION_ENABLED = True
print("LOCAL UAT ONLY - permanent deletion enabled for", DATABASES["default"]["NAME"])
