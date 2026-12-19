import contextvars
import logging
import re
import uuid


_request_id = contextvars.ContextVar("request_id", default="-")
_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")
# Header values can contain whitespace (Bearer, Basic) or semicolon-separated
# cookie values. Conservatively redact the rest of that log line.
_HEADERS = re.compile(
    r"""(?i)((?:proxy-authorization|authorization|set-cookie|cookie)\b["']?\s*[=:][ \t]*)[^\r\n]*"""
)
_SENSITIVE = re.compile(
    r"""(?i)(password|passwd|secret|token|api[_-]?key|access[_-]?key)"""
    r"""(["']?\s*[=:][ \t]*)(?:"(?:\\[^\r\n]|[^"\\\r\n])*"?|'(?:\\[^\r\n]|[^'\\\r\n])*'?|[^\s,;]+)"""
)


def redact(value):
    if value is None:
        return value
    value = _HEADERS.sub(lambda match: match.group(1) + "[REDACTED]", str(value))
    return _SENSITIVE.sub(lambda match: f"{match.group(1)}{match.group(2)}[REDACTED]", value)


def safe_request_id(value):
    return value if isinstance(value, str) and _REQUEST_ID.fullmatch(value) else None


class SensitiveDataFilter(logging.Filter):
    """Attach safe correlation data and redact common secret assignments."""

    def filter(self, record):
        record.request_id = safe_request_id(getattr(record, "request_id", None)) or _request_id.get()
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact(rendered)
        record.args = ()
        # Python's standard Formatter appends exception and stack text after
        # getMessage(). Cache a redacted rendering while retaining exc_info
        # for exception type/correlation. Custom sinks require their own policy.
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


class RequestIDMiddleware:
    header_name = "HTTP_X_REQUEST_ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        supplied = request.META.get(self.header_name, "").strip()
        request_id = safe_request_id(supplied[:128]) or uuid.uuid4().hex
        token = _request_id.set(request_id)
        request.request_id = request_id
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request_id
            return response
        finally:
            _request_id.reset(token)
