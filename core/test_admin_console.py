from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import ActionLog, Property, PropertyMembership


class AdminConsoleAccessTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="console-admin", password="safe-test-password", is_staff=True)
        self.manager = User.objects.create_user(username="console-manager", password="safe-test-password")
        self.tenant = User.objects.create_user(username="console-tenant", password="safe-test-password")
        self.client.force_login(self.admin)

    def test_admin_can_view_console_sections(self):
        for tab in ("overview", "accounts", "properties", "roles", "audit"):
            response = self.client.get(reverse("admin_console"), {"tab": tab})
            self.assertEqual(response.status_code, 200)

    def test_manager_is_forbidden_from_console(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.client.get(reverse("admin_console")).status_code, 403)

    def test_tenant_is_forbidden_from_console(self):
        self.client.force_login(self.tenant)
        self.assertEqual(self.client.get(reverse("admin_console")).status_code, 403)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("admin_console"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_admin_can_deactivate_and_reactivate_non_admin_account(self):
        response = self.client.post(reverse("admin_account_status", args=[self.manager.pk]), {"action": "deactivate"})
        self.assertRedirects(response, reverse("admin_console") + "?tab=accounts")
        self.manager.refresh_from_db()
        self.assertFalse(self.manager.is_active)
        self.assertTrue(ActionLog.objects.filter(user=self.admin, action_type="admin.account_deactivated").exists())

        self.client.post(reverse("admin_account_status", args=[self.manager.pk]), {"action": "activate"})
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_active)

    def test_admin_cannot_deactivate_self(self):
        response = self.client.post(reverse("admin_account_status", args=[self.admin.pk]), {"action": "deactivate"})
        self.assertRedirects(response, reverse("admin_console") + "?tab=accounts")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_admin_can_deactivate_another_admin_but_not_self(self):
        other_admin = get_user_model().objects.create_user(
            username="console-second-admin", password="safe-test-password", is_staff=True
        )
        response = self.client.post(
            reverse("admin_account_status", args=[other_admin.pk]), {"action": "deactivate"}
        )
        self.assertRedirects(response, reverse("admin_console") + "?tab=accounts")
        other_admin.refresh_from_db()
        self.assertFalse(other_admin.is_active)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_property_overview_distinguishes_owner_from_members(self):
        prop = Property.objects.create(owner=self.manager, name="Console House", address="1 Console Road")
        PropertyMembership.objects.create(property=prop, user=self.tenant, role=PropertyMembership.Role.VIEWER)
        response = self.client.get(reverse("admin_console"), {"tab": "properties"})
        self.assertContains(response, "Console House")
        self.assertContains(response, "console-manager")
        self.assertContains(response, "1")

    def test_status_endpoint_rejects_get(self):
        response = self.client.get(reverse("admin_account_status", args=[self.manager.pk]))
        self.assertEqual(response.status_code, 405)
