from io import BytesIO
from unittest.mock import patch
from django.test import SimpleTestCase
from django.http import JsonResponse
from .management.commands.run_brevo_webhook import application, PATH, MAX_BODY


class RestrictedWebhookTests(SimpleTestCase):
    def invoke(self, path=PATH, method="POST", length="2"):
        environ = {"PATH_INFO": path, "REQUEST_METHOD": method,
                   "CONTENT_LENGTH": length, "CONTENT_TYPE": "application/json",
                   "wsgi.input": BytesIO(b"{}")}
        statuses = []
        application(environ, lambda status, headers: statuses.append(status))
        return int(statuses[0].split()[0])

    def test_main_application_not_exposed(self):
        self.assertEqual(self.invoke(path="/"), 404)
        self.assertEqual(self.invoke(path="/admin/"), 404)

    def test_wrong_method(self):
        self.assertEqual(self.invoke(method="GET"), 405)

    def test_body_limit(self):
        self.assertEqual(self.invoke(length=str(MAX_BODY + 1)), 413)

    def test_invalid_length(self):
        self.assertEqual(self.invoke(length="-1"), 400)
        self.assertEqual(self.invoke(length="invalid"), 400)

    @patch("apps.notifications.management.commands.run_brevo_webhook.close_old_connections")
    @patch("apps.notifications.management.commands.run_brevo_webhook.brevo_transactional")
    def test_delegates_to_authenticated_handler(self, handler, close):
        handler.return_value = JsonResponse({"error": "Unauthorized"}, status=401)
        self.assertEqual(self.invoke(), 401)
        handler.assert_called_once()
