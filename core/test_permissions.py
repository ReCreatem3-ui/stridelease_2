from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Lease, Property, PropertyMembership, Tenant, TenantAccount, Unit
from .permissions import accessible_properties, can_change_property, role_for_property


class PropertyPermissionMatrixTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="scope-owner", password="safe-test-password")
        self.admin = User.objects.create_user(username="scope-admin", password="safe-test-password", is_staff=True)
        self.manager = User.objects.create_user(username="scope-manager", password="safe-test-password")
        self.viewer = User.objects.create_user(username="scope-viewer", password="safe-test-password")
        self.outsider = User.objects.create_user(username="scope-outsider", password="safe-test-password")
        self.prop = Property.objects.create(owner=self.owner, name="Scoped House", address="1 Scope Road")
        self.other_prop = Property.objects.create(owner=self.outsider, name="Private House", address="2 Private Road")
        self.unit = Unit.objects.create(property=self.prop, unit_number="A1", sq_ft=700)
        self.tenant = Tenant.objects.create(owner=self.owner, company_name="Scoped Tenant")
        self.lease = Lease.objects.create(
            unit=self.unit, tenant=self.tenant,
            start_date=date.today(), end_date=date.today() + timedelta(days=90),
            monthly_rent=Decimal("10000.00"),
        )
        PropertyMembership.objects.create(property=self.prop, user=self.manager, role=PropertyMembership.Role.MANAGER)
        PropertyMembership.objects.create(property=self.prop, user=self.viewer, role=PropertyMembership.Role.VIEWER)

    def test_property_role_matrix_limits_viewer_to_read_only(self):
        self.assertEqual(role_for_property(self.viewer, self.prop), PropertyMembership.Role.VIEWER)
        self.assertTrue(can_change_property(self.manager, self.prop, "create"))
        self.assertTrue(can_change_property(self.manager, self.prop, "edit"))
        self.assertFalse(can_change_property(self.manager, self.prop, "delete"))
        self.assertFalse(can_change_property(self.viewer, self.prop, "create"))
        self.assertFalse(can_change_property(self.viewer, self.prop, "edit"))
        self.assertFalse(can_change_property(self.viewer, self.prop, "delete"))

    def test_platform_staff_has_platform_wide_property_access(self):
        self.assertIn(self.other_prop.pk, accessible_properties(self.admin).values_list("pk", flat=True))
        self.assertEqual(role_for_property(self.admin, self.other_prop), "PLATFORM_ADMIN")
        self.assertTrue(can_change_property(self.admin, self.other_prop, "delete"))

    def test_manager_and_viewer_only_see_assigned_properties(self):
        self.assertQuerySetEqual(
            accessible_properties(self.manager).order_by("pk"),
            [self.prop],
        )
        self.assertFalse(accessible_properties(self.viewer).filter(pk=self.other_prop.pk).exists())

    def test_viewer_cannot_open_edit_form_or_submit_record_changes(self):
        self.client.force_login(self.viewer)
        response = self.client.get(reverse("edit_record", args=["units", self.unit.pk]))
        self.assertEqual(response.status_code, 403)

    def test_tenant_account_cannot_enter_manager_record_pages(self):
        tenant_user = get_user_model().objects.create_user(username="scope-tenant", password="safe-test-password")
        TenantAccount.objects.create(user=tenant_user, tenant=self.tenant)
        self.client.force_login(tenant_user)
        response = self.client.get(reverse("records", args=["units"]))
        self.assertRedirects(response, reverse("tenant_portal"))

    def test_staff_can_view_records_across_property_ownership_boundaries(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("records", args=["units"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A1")

    def test_staff_can_edit_tenant_records_without_changing_original_owner(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("edit_record", args=["tenants", self.tenant.pk]),
            {"company_name": "Updated Tenant", "contact_name": "", "email": "", "phone": ""},
        )
        self.assertRedirects(response, reverse("records", args=["tenants"]))
        self.tenant.refresh_from_db()
        self.assertEqual(self.tenant.company_name, "Updated Tenant")
        self.assertEqual(self.tenant.owner_id, self.owner.pk)

    def test_tenant_accounts_have_no_property_scope(self):
        tenant_user = get_user_model().objects.create_user(username="scope-tenant-scope")
        TenantAccount.objects.create(user=tenant_user, tenant=self.tenant)
        self.assertFalse(accessible_properties(tenant_user).exists())
        self.assertIsNone(role_for_property(tenant_user, self.prop))
