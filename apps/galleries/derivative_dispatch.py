"""Dispatch only display derivative jobs locally in the isolated single-process UAT server."""
import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import connections, transaction

_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gallery-uat")


def _generate(task, pk):
    try:
        task.run(pk)
    except Exception:
        logging.getLogger(__name__).exception("Local gallery derivative generation failed")
    finally:
        connections.close_all()


def enqueue_after_commit(task, pk):
    if (getattr(settings, "GALLERY_UAT_ISOLATED", False) is True
            and settings.DEBUG and settings.GALLERY_STORAGE_BACKEND == "local"
            and settings.SETTINGS_MODULE in ("config.settings_gallery_uat", "config.settings_gallery_uat_delete")):
        transaction.on_commit(lambda: _worker.submit(_generate, task, pk), robust=True)
    else:
        transaction.on_commit(lambda: task.delay(pk), robust=True)
