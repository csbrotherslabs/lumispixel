"""Explicit opt-in for persistent synchronous clients of a transaction pool."""
import re

from django.core.exceptions import ImproperlyConfigured


def pool_client_age(environ):
    value = environ.get("DB_POOL_CLIENT_CONN_MAX_AGE", "0")
    if not re.fullmatch(r"[0-9]{1,2}", value) or int(value) > 60:
        raise ImproperlyConfigured("DB_POOL_CLIENT_CONN_MAX_AGE must be 0–60 seconds.")
    return int(value)
