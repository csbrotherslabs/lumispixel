"""Development-only webhook listener; never exposes the main Django URLconf."""
from wsgiref.simple_server import make_server, WSGIRequestHandler
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.handlers.wsgi import WSGIRequest
from django.db import close_old_connections
from apps.notifications.brevo_webhook import brevo_transactional, MAX_BODY

PATH = "/api/webhooks/brevo/transactional/"


def application(environ, start_response):
    def reject(status):
        start_response(status, [("Content-Type", "text/plain"), ("Content-Length", "0")])
        return [b""]

    if environ.get("PATH_INFO") != PATH:
        return reject("404 Not Found")
    if environ.get("REQUEST_METHOD") != "POST":
        return reject("405 Method Not Allowed")
    if environ.get("HTTP_TRANSFER_ENCODING"):
        return reject("400 Bad Request")
    try:
        length = int(environ.get("CONTENT_LENGTH") or "0")
    except ValueError:
        return reject("400 Bad Request")
    if length <= 0:
        return reject("400 Bad Request")
    if length > MAX_BODY:
        return reject("413 Payload Too Large")
    close_old_connections()
    try:
        response = brevo_transactional(WSGIRequest(environ))
        body = response.content
        headers = list(response.items())
        headers.append(("Content-Length", str(len(body))))
        start_response(f"{response.status_code} {response.reason_phrase}", headers)
        return [body]
    finally:
        close_old_connections()


class QuietHandler(WSGIRequestHandler):
    def log_message(self, format, *args):
        # Do not log query strings, credentials or provider payloads.
        pass


class Command(BaseCommand):
    help = "Run a restricted development Brevo webhook listener on 127.0.0.1:8001."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Development listener requires DEBUG=True.")
        if not settings.BREVO_WEBHOOK_TOKEN:
            raise CommandError("Configure BREVO_WEBHOOK_TOKEN first.")
        with make_server("127.0.0.1", 8001, application, handler_class=QuietHandler) as server:
            self.stdout.write("Restricted webhook listener: http://127.0.0.1:8001" + PATH)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
