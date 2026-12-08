"""Keep historical support attachments inaccessible through Django debug media."""
from pathlib import Path

from django.http import Http404
from django.views.static import serve


def serve_public_media(request, path, document_root=None, **kwargs):
    root = Path(document_root).resolve()
    try:
        candidate = (root / path).resolve()
    except (OSError, RuntimeError, ValueError):
        raise Http404
    if not candidate.is_relative_to(root):
        raise Http404
    relative = candidate.relative_to(root)
    if relative.parts and relative.parts[0].casefold() == "support-attachments":
        raise Http404
    return serve(request, path, document_root=document_root, **kwargs)
