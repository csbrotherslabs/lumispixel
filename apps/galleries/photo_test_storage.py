"""Isolate uploaded test originals without deleting persisted GalleryPhoto files."""
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.storage import FileSystemStorage

from django.test import override_settings

from .models import GalleryPhoto


def isolate_photo_storage(case):
    directory = case.enterContext(TemporaryDirectory())
    case.enterContext(override_settings(PRIVATE_MEDIA_ROOT=directory))
    case.enterContext(patch.object(GalleryPhoto._meta.get_field("file"), "storage",
                                   FileSystemStorage(location=directory)))
