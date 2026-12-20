from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Property, PropertyMembership, Unit


class PropertyRolePermissionTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="workspace-owner", email="owner@example.com", password="pass")
        self.member = User.objects.create_user(username="workspace-member", email="member@example.com", password="pass")
        self.property = Property.objects.create(owner=self.owner, name="Shared Plaza", address="1 Shared Road")
        self.unit = Unit.objects.create(property=self.property, unit_number="101", sq_ft=700)
        self.client.force_login(self.member)

    def set_role(self, role):
        return PropertyMembership.objects.update_or_create(
            property=self.property,
            user=self.member,
            defaults={"role": role, "invited_by": self.owner},
        )[0]

    def test_viewer_can_read_shared_records_but_cannot_create(self):
        self.set_role(PropertyMembership.Role.VIEWER)
        page = self.client.get(reverse("records", args=["units"]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Shared Plaza")
        response = self.client.post(reverse("records", args=["units"]), {
            "property": self.property.pk,
            "unit_number": "102",
            "monthly_rent": "12000.00",
            "status": "VACANT",
            "sq_ft": "700",
            "base_tax_rate": "0",
            "floor": "",
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Unit.objects.filter(unit_number="102").exists())

    def test_manager_can_create_but_cannot_delete(self):
        self.set_role(PropertyMembership.Role.MANAGER)
        response = self.client.post(reverse("records", args=["units"]), {
            "property": self.property.pk,
            "unit_number": "102",
            "monthly_rent": "12000.00",
            "status": "VACANT",
            "sq_ft": "700",
            "base_tax_rate": "0",
            "floor": "",
        })
        self.assertRedirects(response, reverse("records", args=["units"]))
        new_unit = Unit.objects.get(unit_number="102")
        denied = self.client.post(reverse("delete_record", args=["units", new_unit.pk]))
        self.assertEqual(denied.status_code, 403)
        self.assertTrue(Unit.objects.filter(pk=new_unit.pk).exists())

    def test_admin_can_delete_property_records(self):
        self.set_role(PropertyMembership.Role.ADMIN)
        response = self.client.post(reverse("delete_record", args=["units", self.unit.pk]))
        self.assertRedirects(response, reverse("records", args=["units"]))
        self.assertFalse(Unit.objects.filter(pk=self.unit.pk).exists())

    def test_revoking_membership_removes_access(self):
        membership = self.set_role(PropertyMembership.Role.VIEWER)
        self.assertEqual(self.client.get(reverse("records", args=["units"])).status_code, 200)
        self.client.force_login(self.owner)
        response = self.client.post(reverse("remove_team_member", args=[self.property.pk, membership.pk]))
        self.assertRedirects(response, reverse("teams") + "?property_id=" + str(self.property.pk))
        self.client.force_login(self.member)
        page = self.client.get(reverse("records", args=["units"]))
        self.assertNotContains(page, "Shared Plaza")

    def test_property_admin_can_manage_team_members(self):
        self.set_role(PropertyMembership.Role.ADMIN)
        response = self.client.get(reverse("teams"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_property"], self.property)
        self.assertEqual(response.context["team_access_level"], "property_admin")
        self.assertTrue(response.context["can_manage_team"])

    def test_owner_can_edit_and_delete_owned_property(self):
        response = self.client.get(reverse("records", args=["properties"]))
        self.assertEqual(response.status_code, 200)
        self.client.force_login(self.owner)
        response = self.client.post(reverse("edit_record", args=["properties", self.property.pk]), {
            "name": "Renamed Plaza",
            "address": "2 Shared Road",
        })
        self.assertRedirects(response, reverse("records", args=["properties"]))
        self.property.refresh_from_db()
        self.assertEqual(self.property.name, "Renamed Plaza")

        empty_property = Property.objects.create(owner=self.owner, name="Empty Plaza", address="3 Shared Road")
        response = self.client.post(reverse("delete_record", args=["properties", empty_property.pk]))
        self.assertRedirects(response, reverse("records", args=["properties"]))
        self.assertFalse(Property.objects.filter(pk=empty_property.pk).exists())
