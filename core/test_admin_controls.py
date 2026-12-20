from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import ActionLog, PlatformConfiguration, Property, Tenant, TenantAccount
from .permissions import accessible_properties, can_view_property


class AdministratorControlTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="control-admin", password="safe-test-password", is_staff=True)
        self.manager = User.objects.create_user(username="control-manager", password="safe-test-password")
        self.tenant_user = User.objects.create_user(username="control-tenant", password="safe-test-password")
        self.tenant = Tenant.objects.create(company_name="Control Tenant")
        self.client.force_login(self.admin)

    def test_admin_can_promote_manager_and_action_is_audited(self):
        self.client.post(reverse("admin_account_role", args=[self.manager.pk]), {"role": "administrator"})
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_staff)
        event = ActionLog.objects.get(action_type="admin.account_role_changed")
        self.assertEqual(event.payload_snapshot["previous_role"], "Property Manager")
        self.assertEqual(event.payload_snapshot["new_role"], "Administrator")

    def test_admin_can_assign_tenant_role_to_linked_record(self):
        response = self.client.post(reverse("admin_account_role", args=[self.tenant_user.pk]), {
            "role": "tenant", "tenant_id": self.tenant.pk,
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(TenantAccount.objects.get(user=self.tenant_user).tenant, self.tenant)

    def test_last_active_admin_cannot_be_demoted(self):
        self.client.post(reverse("admin_account_role", args=[self.admin.pk]), {"role": "manager"})
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_staff)

    def test_admin_can_suspend_and_restore_property(self):
        prop = Property.objects.create(owner=self.manager, name="Suspension House", address="2 Status Road")
        self.client.post(reverse("admin_property_status", args=[prop.pk]), {
            "action": "suspend", "reason": "Policy review",
        })
        prop.refresh_from_db()
        self.assertTrue(prop.is_suspended)
        self.assertFalse(can_view_property(self.manager, prop))
        self.assertNotIn(prop, accessible_properties(self.manager))
        self.assertIn(prop, accessible_properties(self.admin))
        self.assertTrue(ActionLog.objects.filter(action_type="admin.property_suspended").exists())
        self.client.post(reverse("admin_property_status", args=[prop.pk]), {"action": "restore"})
        prop.refresh_from_db()
        self.assertFalse(prop.is_suspended)

    def test_platform_configuration_is_saved_and_audited(self):
        self.client.post(reverse("admin_platform_configuration"), {
            "support_email": "support@example.test",
            "default_currency": "PHP",
            "default_lease_duration": "24",
            "default_maintenance_priority": "URGENT",
            "announcement_enabled": "on",
            "announcement_message": "Scheduled maintenance",
        })
        config = PlatformConfiguration.objects.get()
        self.assertEqual(config.default_lease_duration, "24")
        self.assertEqual(config.updated_by, self.admin)
        self.assertTrue(config.announcement_enabled)
        self.assertTrue(ActionLog.objects.filter(action_type="admin.platform_configuration_updated").exists())

    def test_manager_cannot_use_admin_control_endpoints(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse("admin_property_status", args=[1]), {"action": "restore"})
        self.assertEqual(response.status_code, 403)

    def test_tenant_role_cannot_be_assigned_to_property_owner(self):
        Property.objects.create(owner=self.manager, name="Owned Building", address="Owner Road")
        self.client.post(reverse("admin_account_role", args=[self.manager.pk]), {
            "role": "tenant", "tenant_id": self.tenant.pk,
        })
        self.manager.refresh_from_db()
        self.assertFalse(TenantAccount.objects.filter(user=self.manager).exists())
        self.assertFalse(self.manager.is_staff)

    def test_configuration_section_renders_for_administrator(self):
        response = self.client.get(reverse("admin_console"), {"tab": "configuration"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "System configuration")
        self.assertContains(response, "Default currency")
