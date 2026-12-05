"""Release check must reject an absent or invalid email cutover without sending mail."""
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings


@override_settings(TRANSACTIONAL_EMAIL_TRANSPORT="smtp",
                   PUBLIC_BASE_URL="https://lumispixel.example",
                   DEFAULT_FROM_EMAIL="noreply@lumispixel.example",
                   EMAIL_PAYLOAD_KEYS="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
                   EMAIL_TERMINAL_PAYLOAD_RETENTION_DAYS=0)
class EmailCutoverConfigurationTests(SimpleTestCase):
    def test_release_requires_cutover(self):
        for value in ("", "invalid", "2020-01-01T00:00:00", "2999-01-01T00:00:00+00:00"):
            with self.subTest(value=value), override_settings(EMAIL_RECONCILIATION_START=value):
                with self.assertRaisesMessage(CommandError, "Business reconciliation cutover"):
                    call_command("check_email_configuration", require_cutover=True, stdout=StringIO())

    @override_settings(EMAIL_RECONCILIATION_START="2020-01-01T00:00:00+00:00")
    def test_valid_cutover_is_accepted(self):
        out = StringIO()
        call_command("check_email_configuration", require_cutover=True, stdout=out)
        self.assertIn("Business reconciliation cutover: PASS", out.getvalue())
        self.assertNotIn("AAAAAAAAAAAAAAAA", out.getvalue())
