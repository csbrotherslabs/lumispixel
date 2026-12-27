"""Presentation only. Input is the already authorized, filtered activity page."""
from datetime import timedelta

from django.utils import timezone

_ICONS = {
    "gear": "M12 2l9 5v10l-9 5-9-5V7zM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
    "person-check": "M12 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M2 20a6 6 0 0 1 12 0m0-8 3 3 5-6",
    "trash": "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
    "envelope": "M2 5h20v14H2zM2 5l10 8L22 5",
    "share": "M9 12L21 4m-6 0h6v6M11 5H4v15h16v-6",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
    "eye": "M2 12Q12-3 22 12Q12 27 2 12zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "check-circle": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M7 12l3 3 7-7",
    "cloud-upload": "M12 20V6m-5 5 5-5 5 5M4 15v5h16v-5",
    "heart": "M12 21L3 12C-2 4 8 0 12 7C16 0 26 4 21 12Z",
    "chat": "M3 4h18v13H9l-6 4z",
    "sliders": "M3 6h5m4 0h9M3 17h10m4 0h4M8 4h4v4H8zM13 15h4v4h-4z",
    "file-text": "M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 4h6",
}



def _symbol(event):
    title = event.title.lower()
    kind = event.event_type
    if event.actor_type == "system":
        return "neutral", "gear"
    if "approval" in title or "ownership" in title:
        return "amber", "person-check"
    if "removal" in title or "deleted" in kind:
        return "red", "trash"
    if kind in {"client_invited", "gallery_shared", "photo_downloaded", "gallery_downloaded"}:
        return "purple", "envelope" if kind == "client_invited" else "share" if kind == "gallery_shared" else "download"
    if kind == "client_viewed":
        return "green", "eye"
    if kind in {"ai_completed", "gallery_published"}:
        return "green", "check-circle"
    return "blue", {"photos_uploaded": "cloud-upload", "client_favorited": "heart",
                    "client_commented": "chat", "settings_changed": "sliders"}.get(kind, "file-text")


def activity_timeline(page):
    today = timezone.localdate()
    groups = []
    for event in page:
        day = timezone.localdate(event.created_at)
        if not groups or groups[-1]["day"] != day:
            relative = {today: "Today", today - timedelta(days=1): "Yesterday"}
            groups.append({"day": day, "relative": relative.get(day), "rows": []})
        rows = groups[-1]["rows"]
        if (rows and event.event_type == "client_viewed" and event.actor_id
                and rows[-1]["first"].event_type == event.event_type
                and rows[-1]["first"].actor_id == event.actor_id
                and rows[-1]["first"].gallery_id == event.gallery_id):
            rows[-1]["events"].append(event)
            rows[-1]["oldest"] = event
            continue
        if event.actor:
            name = event.actor.full_name or event.actor.email
        else:
            name = event.get_actor_type_display()
        words = name.split()
        initials = (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper() if words else "?"
        tone, icon = _symbol(event)
        rows.append({"first": event, "events": [event], "name": name,
                     "initials": initials, "tone": tone, "icon": _ICONS[icon]})
    return groups
