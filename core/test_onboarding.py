from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Property, Unit, UserPreference


class OnboardingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="onboarding-owner",
            password="test-password",
        )
        self.client.force_login(self.user)

    def test_guide_shows_record_setup_steps_and_current_progress(self):
        property_record = Property.objects.create(
            owner=self.user,
            name="Guide Property",
            address="1 Setup Road",
        )
        Unit.objects.create(property=property_record, unit_number="1A", sq_ft=650)

        response = self.client.get(reverse("onboarding"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["completed_steps"], 2)
        self.assertEqual(response.context["total_steps"], 6)
        self.assertContains(response, "Add a property")
        self.assertContains(response, "Register rental units")
        self.assertContains(response, "Review settings")

    def test_getting_guide_does_not_mark_it_complete(self):
        self.client.get(reverse("onboarding"))
        preferences = UserPreference.objects.get(user=self.user)
        self.assertFalse(preferences.onboarding_completed)

    def test_finish_action_persists_completion_for_current_user(self):
        response = self.client.post(reverse("onboarding"))

        self.assertRedirects(response, reverse("dashboard"))
        self.assertTrue(UserPreference.objects.get(user=self.user).onboarding_completed)

    def test_completion_is_isolated_between_accounts(self):
        self.client.post(reverse("onboarding"))
        other_user = get_user_model().objects.create_user(username="other-onboarding-owner")
        other_preferences, _created = UserPreference.objects.get_or_create(user=other_user)

        self.assertTrue(UserPreference.objects.get(user=self.user).onboarding_completed)
        self.assertFalse(other_preferences.onboarding_completed)

    def test_dashboard_prompt_disappears_after_completion(self):
        response = self.client.get(reverse("dashboard"))
        self.assertTrue(response.context["show_onboarding_prompt"])
        preferences, _created = UserPreference.objects.get_or_create(user=self.user)
        preferences.onboarding_completed = True
        preferences.save(update_fields=["onboarding_completed"])
        response = self.client.get(reverse("dashboard"))
        self.assertFalse(response.context["show_onboarding_prompt"])
