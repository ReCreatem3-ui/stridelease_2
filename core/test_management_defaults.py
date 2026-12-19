from calendar import monthrange
from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .forms import LeaseForm, MaintenanceRequestForm
from .models import UserPreference


class ManagementDefaultTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="defaults-manager",
            password="test-password",
        )
        self.client.force_login(self.user)
        UserPreference.objects.get_or_create(user=self.user)

    def test_dashboard_respects_default_landing_page(self):
        preferences = UserPreference.objects.get(user=self.user)
        preferences.default_landing_page = UserPreference.LandingPage.PORTFOLIO
        preferences.save(update_fields=["default_landing_page"])

        response = self.client.get(reverse("dashboard"))

        self.assertRedirects(response, reverse("portfolio"))

    def test_portfolio_uses_saved_filter_when_query_parameter_is_absent(self):
        preferences = UserPreference.objects.get(user=self.user)
        preferences.default_portfolio_filter = UserPreference.PortfolioFilter.VACANT
        preferences.save(update_fields=["default_portfolio_filter"])

        response = self.client.get(reverse("portfolio"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["status_filter"], "vacant")

    def test_explicit_portfolio_filter_overrides_saved_default(self):
        preferences = UserPreference.objects.get(user=self.user)
        preferences.default_portfolio_filter = UserPreference.PortfolioFilter.VACANT
        preferences.save(update_fields=["default_portfolio_filter"])

        response = self.client.get(reverse("portfolio"), {"status": "all"})

        self.assertEqual(response.context["status_filter"], "all")

    def test_new_lease_form_uses_saved_duration(self):
        preferences = UserPreference.objects.get(user=self.user)
        preferences.default_lease_duration = UserPreference.LeaseDuration.SIX
        preferences.save(update_fields=["default_lease_duration"])

        form = LeaseForm(user=self.user)
        start = form.fields["start_date"].initial
        end = form.fields["end_date"].initial
        month_index = start.year * 12 + start.month - 1 + 6
        year, month = divmod(month_index, 12)
        month += 1
        expected = date(year, month, min(start.day, monthrange(year, month)[1]))

        self.assertEqual(end, expected)

    def test_new_maintenance_form_uses_saved_priority(self):
        preferences = UserPreference.objects.get(user=self.user)
        preferences.default_maintenance_priority = UserPreference.MaintenancePriority.URGENT
        preferences.save(update_fields=["default_maintenance_priority"])

        form = MaintenanceRequestForm(user=self.user)

        self.assertEqual(
            form.fields["priority"].initial,
            UserPreference.MaintenancePriority.URGENT,
        )
