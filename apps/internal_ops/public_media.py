"""Keep historical support attachments inaccessible through Django debug media."""
from pathlib import Path

from django.http import Http404
from django.views.static import serve


def serve_public_media(request, path, document_root=None, **kwargs):
    root = Path(document_root).resolve()
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(root):
        raise Http404
    relative = candidate.relative_to(root)
    if relative.parts and relative.parts[0].casefold() == "support-attachments":
        raise Http404
    return serve(request, path, document_root=document_root, **kwargs)
