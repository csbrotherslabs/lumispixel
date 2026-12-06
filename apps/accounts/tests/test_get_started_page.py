from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class GetStartedPageTests(TestCase):
    def test_get_started_renders_new_choice_cards_for_anonymous_user(self):
        response = self.client.get(reverse("accounts:get-started"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Choose your experience.")
        self.assertContains(response, 'id="get-started-photographer"')
        self.assertContains(response, 'id="get-started-photos"')
        self.assertContains(response, 'id="get-started-hire"')
        self.assertContains(response, '<h2>I’m a photographer</h2>', html=True)
        self.assertContains(response, '<h2>I’m here for my photos</h2>', html=True)
        self.assertContains(response, '<h2>I need a photographer</h2>', html=True)
        self.assertContains(response, 'href="' + reverse("accounts:photographer-signup") + '"')
        self.assertContains(response, 'href="' + reverse("accounts:client-signup") + '?intent=find_photos"')
        self.assertContains(response, 'href="' + reverse("accounts:client-signup") + '?intent=marketplace"')
        self.assertContains(response, "View my photos")
        self.assertContains(response, "Find a photographer")
        self.assertContains(response, 'class="lpp-entry-card__illustration"', count=3)
        self.assertContains(response, 'class="lpp-entry-card__features"', count=3)
        self.assertContains(response, "Manage bookings and clients")
        self.assertContains(response, "Access your photo galleries")
        self.assertContains(response, "Explore styles and portfolios")

    def test_get_started_keeps_authenticated_account_context(self):
        user_model = get_user_model()
        user = user_model.objects.create_user(email="get-started@example.com", password="test-password-123")
        self.client.force_login(user)

        response = self.client.get(reverse("accounts:get-started"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your existing access stays connected.")
        self.assertContains(response, "css/public_get_started.css")
        self.assertContains(response, "css/public_account.bundle.css")
        self.assertContains(response, "css/public_shell.bundle.css")
        self.assertNotContains(response, "css/public_get_started.bundle.css")
        html = response.content.decode()
        self.assertLess(html.index("css/public_get_started.css"), html.index("css/public_account.bundle.css"))
        self.assertLess(html.index("css/public_account.bundle.css"), html.index("css/public_shell.bundle.css"))
        self.assertNotContains(response, "Already have an account?")
        self.assertContains(response, "Signed in as")
        self.assertContains(response, user.email)
        self.assertContains(response, 'action="' + reverse("accounts:enable-photographer-workspace") + '"')
        self.assertContains(response, 'action="' + reverse("accounts:enable-client-profile") + '"')
        self.assertNotContains(response, 'href="' + reverse("accounts:photographer-signup") + '"')
