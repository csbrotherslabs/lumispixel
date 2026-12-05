from django.test import SimpleTestCase
from .email_formatting import branded_html


class BrandedEmailTests(SimpleTestCase):
    def test_plain_text_gets_branded_and_escaped(self):
        html = branded_html(event_key="workflow.gallery.expiry:1", subject="Gallery expires",
                            plain_body="First line\n<script>alert(1)</script>")
        self.assertIn("lumispixel-email-shell:v1", html)
        self.assertIn("Gallery expires", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)

    def test_trusted_fragment_preserved_without_double_escape(self):
        html = branded_html(event_key="payment.receipt:1", subject="Receipt",
                            plain_body="Receipt", html_body="<p>A &amp; B</p>")
        self.assertIn("lumispixel-email-shell:v1", html)
        self.assertIn("<p>A &amp; B</p>", html)
        self.assertNotIn("&amp;amp;", html)

    def test_existing_complete_document_not_nested(self):
        original = "<!doctype html><html><body>Existing</body></html>"
        self.assertEqual(branded_html(event_key="account.verify:1", subject="Verify",
                                    plain_body="Verify", html_body=original), original)
