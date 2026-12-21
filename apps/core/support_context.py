"""Privacy-minimized support diagnostics and signed submission keys."""
import re
import uuid
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.core import signing

TOKEN_SALT = "support.intake.v2"
TOKEN_MAX_AGE = 86400
# Only known page shapes; never store arbitrary paths, slugs, bearer links or query strings.
SAFE_PATH = re.compile(
    r"/(?:photographer/workspace/(?:studios/[0-9]+/)?"
    r"(?:(?:galleries|albums|clients|bookings|leads|invoices|contracts)(?:/[0-9]+)?(?:/edit)?/|"
    r"(?:dashboard|settings|schedule|crm|billing|payments|help)/)?|"
    r"client/(?:dashboard|bookings|galleries|contracts|invoices|settings)/|"
    r"(?:pricing|products|solutions|resources)/?)"
)


def safe_related_url(request, value):
    if not value or len(value) > 2048:
        return ""
    try:
        parts = urlsplit(value)
        public = urlsplit(getattr(settings, "PUBLIC_BASE_URL", "") or "https://lumispixel.com")
        allowed = {"lumispixel.com", "www.lumispixel.com", public.netloc.lower(), request.get_host().lower()}
        if parts.scheme not in {"http", "https"} or parts.netloc.lower() not in allowed:
            return ""
        if not SAFE_PATH.fullmatch(parts.path):
            return ""
        result = urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, "", ""))
        return result if len(result) <= 200 else ""
    except ValueError:
        return ""


def new_submission_token(user):
    return signing.dumps({"uid": str(user.pk), "nonce": uuid.uuid4().hex}, salt=TOKEN_SALT)


def submission_key(user, token):
    if not token or len(token) > 512:
        raise signing.BadSignature("Invalid submission token")
    data = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_MAX_AGE)
    if not isinstance(data, dict) or data.get("uid") != str(user.pk) or not isinstance(data.get("nonce"), str) or not re.fullmatch(r"[0-9a-f]{32}", data["nonce"]):
        raise signing.BadSignature("Invalid support submission")
    return data["nonce"]


def diagnostics(request, related_url):
    # Coarse families only, not the raw User-Agent, IP, fingerprint or exact version.
    ua = request.META.get("HTTP_USER_AGENT", "")[:1024].lower()
    browser = next((label for marker, label in (
        ("edg", "Edge"), ("opr/", "Opera"), ("fxios", "Firefox"), ("firefox", "Firefox"),
        ("crios", "Chrome"), ("chrome", "Chrome"), ("safari", "Safari")
    ) if marker in ua), "Unknown")
    os_name = next((label for marker, label in (
        ("android", "Android"), ("iphone", "iOS"), ("ipad", "iOS"),
        ("windows", "Windows"), ("mac os", "macOS"), ("linux", "Linux")
    ) if marker in ua), "Unknown")
    device = "Tablet" if "ipad" in ua or "tablet" in ua or ("android" in ua and "mobile" not in ua) else (
        "Mobile" if "mobile" in ua or "iphone" in ua else "Desktop" if ua else "Unknown")
    data = {"browser": browser, "os": os_name, "device": device}
    if related_url:
        data["page"] = related_url
    workspace = request.session.get("support_workspace_context", {})
    if workspace.get("uid") == str(request.user.pk):
        # Only accept server-recorded workspace identity with a short lifetime.
        from django.utils import timezone
        if 0 <= timezone.now().timestamp() - workspace.get("at", 0) <= 1800:
            data["studio_id"] = workspace["studio_id"]
    return data


def new_reply_token(user, ticket, action="reply"):
    return signing.dumps({"uid": str(user.pk), "ticket": ticket.reference,
                          "action": action, "nonce": uuid.uuid4().hex}, salt="support.reply.v1")


def reply_key(user, ticket, action, token):
    if not token or len(token) > 512:
        raise signing.BadSignature("Invalid reply token")
    data = signing.loads(token, salt="support.reply.v1", max_age=TOKEN_MAX_AGE)
    if (not isinstance(data, dict) or data.get("uid") != str(user.pk) or data.get("ticket") != ticket.reference
            or data.get("action") != action or not isinstance(data.get("nonce"), str)
            or not re.fullmatch(r"[0-9a-f]{32}", data["nonce"])):
        raise signing.BadSignature("Invalid reply token")
    return data["nonce"]
