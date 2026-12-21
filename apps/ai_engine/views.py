from django.shortcuts import render

from apps.core.views import public_page, add

add("ai_photo_search", "AI Photo Search", "Products", description="Explain LumisPixel AI photo discovery for faster gallery search and client self-service.")
add("ai_editing_culling", "AI Editing & Culling", "Products", description="Preview AI-assisted editing and culling workflows designed to reduce photographer production time.")


def editing_culling(request):
    return render(request, "ai_editing_culling.html")


def ai_photo_search(request):
    return render(request, "ai_photo_search.html")
