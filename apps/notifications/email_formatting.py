"""Brand newly queued transactional mail without changing transport or payload policy."""
import re

from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

DOCUMENT = re.compile(r"<!doctype\s+html\b|<html(?:\s|>)", re.IGNORECASE)
CATEGORIES = {
    "account": "Account security",
    "employee": "Employee access",
    "gallery": "Gallery delivery",
    "booking": "Booking update",
    "contract": "Photography agreement",
    "invoice": "Invoice delivery",
    "payment": "Payment confirmation",
    "support": "LumisPixel Support",
    "workflow": "Workflow notification",
    "team": "Studio team",
}


def branded_html(*, event_key, subject, plain_body, html_body=""):
    """Preserve complete documents; wrap trusted producer fragments or escaped text.

    html_body is already the producer's rendered, escaped HTML, not raw user input.
    Plain-text bodies remain unchanged in the original MIME part.
    """
    if html_body and DOCUMENT.search(html_body):
        return html_body
    prefix = event_key.split(":", 1)[0].split(".", 1)[0]
    return render_to_string("email/transactional_fallback.html", {
        "subject": subject,
        "category": CATEGORIES.get(prefix, "LumisPixel notification"),
        "plain_body": plain_body,
        "fragment": mark_safe(html_body) if html_body else "",
    })
