"""Workspace links scoped to the authorized request, never to session state."""
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit, urlunsplit

from django.shortcuts import redirect as django_redirect
from django.urls import get_script_prefix, reverse as django_reverse

_active_studio = ContextVar("workspace_link_studio", default=None)


@contextmanager
def workspace_link_context(studio_id):
    token = _active_studio.set(studio_id)
    try:
        yield
    finally:
        _active_studio.reset(token)


def scope_workspace_url(url, *, studio_id=None):
    """Scope local workspace URLs while preserving queries and fragments.

    External links, explicit studio links and global invitation acceptance
    links are intentionally unchanged. This is URL generation, not authorization.
    """
    studio_id = _active_studio.get() if studio_id is None else studio_id
    if studio_id is None or not isinstance(url, str) or not url.startswith("/"):
        return url
    parts = urlsplit(url)
    if parts.scheme or parts.netloc or url.startswith("//"):
        return url
    script = get_script_prefix().rstrip("/")
    prefix = script + "/photographer/workspace/"
    if not parts.path.startswith(prefix):
        from .studio_external import is_scoped_external_path
        relative = parts.path[len(script):] if parts.path.startswith(script + "/") else ""
        if is_scoped_external_path(relative):
            return urlunsplit(("", "", f"{prefix}studios/{studio_id}/external{relative}", parts.query, parts.fragment))
        return url
    tail = parts.path[len(prefix):]
    if tail.startswith(("studios/", "team/invitations/accept/")):
        return url
    return urlunsplit(("", "", f"{prefix}studios/{studio_id}/{tail}",
                       parts.query, parts.fragment))


def reverse(*args, **kwargs):
    return scope_workspace_url(django_reverse(*args, **kwargs))


def redirect(*args, **kwargs):
    response = django_redirect(*args, **kwargs)
    response["Location"] = scope_workspace_url(response["Location"])
    return response
