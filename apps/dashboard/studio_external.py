"""Only named photographer-side operations are eligible for scoped dispatch."""
from django.urls import Resolver404, resolve

OWNER_ROUTES = {
    "galleries": frozenset({
        "prepare_client_gallery_invitation", "send_saved_gallery_invitations",
        "resend_client_gallery_invitation", "issue_client_gallery_share_link",
    }),
    "visual_search": frozenset({
        "ai-discovery-settings", "semantic-search", "private-access-inbox",
        "private-access-invite", "private-access-revoke", "private-access-review",
        "face-deletion-page", "face-deletion-inbox", "face-review-photos",
        "face-review-crops", "face-review-assess", "face-deletion-confirm",
    }),
}


def is_scoped_external_match(match):
    return match.url_name in OWNER_ROUTES.get(match.namespace, ())


def is_scoped_external_path(path):
    if not path.startswith(("/galleries/", "/api/visual-search/")):
        return False
    try:
        return is_scoped_external_match(resolve(path))
    except Resolver404:
        return False
