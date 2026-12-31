"""Presentation identifiers for browser-local gallery layout preferences."""
from hashlib import sha256

from django import template

register = template.Library()


@register.simple_tag
def gallery_layout_key(gallery, preview=False):
    """Keep raw gallery identifiers and links out of the layout controls."""
    identifier = getattr(gallery, "public_id", None)
    if not identifier:
        return ""
    scope = "preview" if preview else "viewer"
    return sha256(f"lp-glass:{scope}:{identifier}".encode()).hexdigest()[:32]
