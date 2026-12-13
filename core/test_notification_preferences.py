from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import UserPreference


class NotificationPreferenceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="notification-manager",
            password="test-password",
        )
        self.client.force_login(self.user)
        self.preferences, _created = UserPreference.objects.get_or_create(user=self.user)

    @patch("core.views._build_notifications")
    def test_master_notification_toggle_hides_all_alerts(self, build):
        build.return_value = [
            {"id": "lease:1", "type": "lease", "title": "Lease", "message": "", "url": "/", "date": "2026-12-13"},
        ]
        self.preferences.in_app_notifications = False
        self.preferences.save(update_fields=["in_app_notifications"])

        response = self.client.get(reverse("notifications"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["notifications"], [])

    @patch("core.views._build_notifications")
    def test_payment_received_and_vacancy_categories_follow_preferences(self, build):
        build.return_value = [
            {"id": "payment-received:1", "type": "payment_received", "title": "Paid", "message": "", "url": "/", "date": "2026-12-13"},
            {"id": "vacancy:1", "type": "vacancy", "title": "Vacant", "message": "", "url": "/", "date": "2026-12-13"},
        ]
        response = self.client.get(reverse("notifications"))
        self.assertEqual(response.json()["notifications"], [])

        self.preferences.payment_received_alerts = True
        self.preferences.vacancy_alerts = True
        self.preferences.save(update_fields=["payment_received_alerts", "vacancy_alerts"])

        response = self.client.get(reverse("notifications"))
        self.assertEqual(
            {item["type"] for item in response.json()["notifications"]},
            {"payment_received", "vacancy"},
        )

    @patch("core.views._build_notifications")
    def test_lease_and_maintenance_categories_can_be_disabled(self, build):
        build.return_value = [
            {"id": "lease:1", "type": "lease", "title": "Lease", "message": "", "url": "/", "date": "2026-12-13"},
            {"id": "maintenance:1", "type": "maintenance", "title": "Repair", "message": "", "url": "/", "date": "2026-12-13"},
        ]
        self.preferences.lease_expiry_alerts = False
        self.preferences.maintenance_updates = False
        self.preferences.save(update_fields=["lease_expiry_alerts", "maintenance_updates"])

        response = self.client.get(reverse("notifications"))

        self.assertEqual(response.json()["notifications"], [])
