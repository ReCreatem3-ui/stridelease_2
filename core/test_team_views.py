from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Property, PropertyMembership, Tenant, TenantAccount


class RoleAwareTeamManagementTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="team-owner", email="owner@example.com", password="test-pass")
        self.manager = User.objects.create_user(username="team-manager", email="manager@example.com", password="test-pass")
        self.viewer = User.objects.create_user(username="team-viewer", email="viewer@example.com", password="test-pass")
        self.admin_member = User.objects.create_user(username="team-admin-member", email="property-admin@example.com", password="test-pass")
        self.staff = User.objects.create_user(username="platform-admin", email="platform@example.com", password="test-pass", is_staff=True)
        self.property = Property.objects.create(owner=self.owner, name="Team House", address="1 Team Road")
        self.new_member = User.objects.create_user(username="new-team-member", email="new-member@example.com", password="test-pass")
        self.membership = PropertyMembership.objects.create(
            property=self.property, user=self.manager, role=PropertyMembership.Role.MANAGER
        )
        self.viewer_membership = PropertyMembership.objects.create(
            property=self.property, user=self.viewer, role=PropertyMembership.Role.VIEWER
        )
        self.admin_membership = PropertyMembership.objects.create(
            property=self.property, user=self.admin_member, role=PropertyMembership.Role.ADMIN
        )

    def test_owner_can_manage_team_and_assign_property_admin(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("teams"), {
            "email": "new-member@example.com", "role": PropertyMembership.Role.ADMIN,
        })
        self.assertRedirects(response, reverse("teams") + "?property_id=" + str(self.property.pk))
        self.assertTrue(PropertyMembership.objects.filter(property=self.property, role="ADMIN", user__email="new-member@example.com").exists())

    def test_manager_can_add_manager_but_cannot_assign_property_admin(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse("teams"), {
            "email": "new-member@example.com", "role": PropertyMembership.Role.MANAGER,
        })
        self.assertRedirects(response, reverse("teams") + "?property_id=" + str(self.property.pk))
        self.assertTrue(PropertyMembership.objects.filter(property=self.property, role="MANAGER", user__email="new-member@example.com").exists())
        response = self.client.post(reverse("teams"), {
            "email": "another-member@example.com", "role": PropertyMembership.Role.ADMIN,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(PropertyMembership.objects.filter(property=self.property, user__email="another-member@example.com").exists())

    def test_manager_cannot_revoke_or_change_property_admin(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse("remove_team_member", args=[self.property.pk, self.admin_membership.pk]))
        self.assertEqual(response.status_code, 403)
        self.admin_membership.refresh_from_db()
        self.assertEqual(self.admin_membership.role, PropertyMembership.Role.ADMIN)

    def test_viewer_can_view_team_but_cannot_manage_members(self):
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("teams"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_property"], self.property)
        self.assertFalse(response.context["can_manage_team"])
        self.assertContains(response, "Current members")

    def test_tenant_cannot_open_team_management(self):
        tenant_user = get_user_model().objects.create_user(username="tenant-user", email="tenant@example.com", password="test-pass")
        tenant = Tenant.objects.create(owner=self.owner, company_name="Tenant Co")
        TenantAccount.objects.create(user=tenant_user, tenant=tenant)
        self.client.force_login(tenant_user)
        response = self.client.get(reverse("teams"))
        self.assertRedirects(response, reverse("tenant_portal"))

    def test_platform_admin_can_view_and_manage_any_property_team(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("teams"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_property"], self.property)
        self.assertEqual(response.context["team_access_level"], "platform_admin")
