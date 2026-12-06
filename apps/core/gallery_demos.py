"""Public illustrative gallery pages; never query private gallery data."""
from django.http import Http404
from django.shortcuts import render

DESIGNS = (
    {"key": "standard", "name": "Standard Filterable", "description": "Clean, considered, easy to explore. A structured photo grid with album navigation."},
    {"key": "story", "name": "Story", "description": "Every photograph has its place in the story. An editorial sequence with generous image spacing and chapter-like captions."},
    {"key": "masonry", "name": "Masonry", "description": "Let every composition breathe. An expressive arrangement of varied image proportions."},
    {"key": "cinematic", "name": "Cinematic", "description": "An immersive, image-led experience with expansive photographs and a darker presentation."},
)


def gallery_demo(request, design):
    demo = next((item for item in DESIGNS if item["key"] == design), None)
    if demo is None:
        raise Http404("Unknown gallery design")
    # Fixed origin choices only; never accept a caller-supplied return URL.
    from_client_galleries = request.GET.get("from") == "client-galleries"
    return render(request, "gallery_demo.html", {
        "demo": demo, "designs": DESIGNS,
        "from_client_galleries": from_client_galleries,
    })
