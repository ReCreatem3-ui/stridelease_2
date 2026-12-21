from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from django.urls import reverse

from .auth_forms import SignUpForm
from .dsa import LeaseExpiryTree, PaymentHistory, RenewalQueue
from .models import ActionLog, Expense, Lease, MaintenanceAttachment, MaintenanceHistory, MaintenanceRequest, NotificationReadState, Payment, Property, PropertyMembership, Tenant, TenantAccount, Unit, UserPreference


class LandingPageTests(TestCase):
    def test_homepage_is_public_and_links_to_login(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "COMMERCIAL PROPERTY, MADE CLEARER")
        self.assertContains(response, reverse("login"))
        self.assertNotContains(response, "Sign in to your account")

    def test_authenticated_users_are_sent_to_their_workspace(self):
        user = get_user_model().objects.create_user(username="landing-manager", password="safe-test-password")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertRedirects(response, reverse("dashboard"))


class DataStructureTests(TestCase):
    def test_expiry_tree_returns_leases_in_date_order(self):
        tree = LeaseExpiryTree()
        tree.insert(date(2027, 3, 1), "later")
        tree.insert(date(2027, 1, 1), "earlier")
        tree.insert(date(2027, 2, 1), "middle")

        self.assertEqual(tree.in_order(), ["earlier", "middle", "later"])

    def test_payment_history_traverses_in_both_directions(self):
        history = PaymentHistory()
        history.append("first")
        history.append("second")
        history.append("third")

        self.assertEqual(list(history.chronological()), ["first", "second", "third"])
        self.assertEqual(list(history.newest_first()), ["third", "second", "first"])

    def test_renewal_queue_is_fifo_and_empty_safe(self):
        queue = RenewalQueue()
        queue.enqueue("first")
        queue.enqueue("second")

        self.assertEqual(queue.dequeue(), "first")
        self.assertEqual(queue.dequeue(), "second")
        self.assertIsNone(queue.dequeue())


class DashboardTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="manager", password="safe-test-password")
        self.client.force_login(self.user)
        self.property = Property.objects.create(
            owner=self.user,
            name="Harbor House",
            address="10 Market Street",
        )
        self.unit = Unit.objects.create(
            property=self.property,
            unit_number="4A",
            sq_ft=1200,
            status=Unit.Status.VACANT,
        )
        self.tenant = Tenant.objects.create(owner=self.user, company_name="Northstar Studio")
        self.lease = Lease.objects.create(
            unit=self.unit,
            tenant=self.tenant,
            start_date=date.today() - timedelta(days=365),
            end_date=date.today() + timedelta(days=20),
            monthly_rent=Decimal("2500.00"),
        )

    def test_dashboard_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_dashboard_renders_live_portfolio_and_payment_data(self):
        Payment.objects.create(
            lease=self.lease,
            payment_date=date.today(),
            amount=Decimal("2500.00"),
            status=Payment.Status.PAID,
        )

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Harbor House")
        self.assertContains(response, "Northstar Studio")
        self.assertContains(response, "₱2,500.00")
        self.assertContains(response, "100")

    def test_cash_flow_chart_includes_full_month_labels_and_interaction_controls(self):
        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-cash-chart-wrap')
        self.assertContains(response, 'id="cash-chart-tooltip"')
        self.assertContains(response, 'id="chart-date-label-data"')
        self.assertContains(response, "Drag across the chart")
        self.assertEqual(len(response.context["chart_date_labels"]), 6)
        self.assertEqual(len(response.context["chart_values"]), 6)

    def test_lease_can_be_updated_and_renewal_reminder_queued(self):
        updated = self.client.post(
            reverse("edit_record", args=["leases", self.lease.pk]),
            {
                "unit": self.unit.pk,
                "tenant": self.tenant.pk,
                "start_date": (date.today() - timedelta(days=365)).isoformat(),
                "end_date": (date.today() + timedelta(days=400)).isoformat(),
                "monthly_rent": "2750.00",
                "cam_share_pct": "0.00",
                "status": Lease.Status.ACTIVE,
            },
        )
        self.assertRedirects(updated, reverse("records", args=["leases"]))
        self.lease.refresh_from_db()
        self.assertEqual(self.lease.monthly_rent, Decimal("2750.00"))

        queued = self.client.post(reverse("queue_renewal", args=[self.lease.pk]))
        self.assertEqual(queued.status_code, 302)
        self.assertEqual(self.lease.notices.count(), 1)

    def test_lease_end_date_must_not_precede_start_date(self):
        response = self.client.post(
            reverse("records", args=["leases"]),
            {
                "unit": self.unit.pk,
                "tenant": self.tenant.pk,
                "start_date": "2027-01-02",
                "end_date": "2027-01-01",
                "monthly_rent": "2500.00",
                "cam_share_pct": "0.00",
                "status": Lease.Status.ACTIVE,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Lease.objects.count(), 1)
        self.assertContains(response, "must be on or after")

    def test_empty_create_submission_shows_required_field_errors(self):
        response = self.client.post(reverse("records", args=["properties"]), data={})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].is_bound)
        self.assertIn("name", response.context["form"].errors)

    def test_linked_tenant_cannot_be_deleted(self):
        response = self.client.post(reverse("delete_record", args=["tenants", self.tenant.pk]))

        self.assertRedirects(response, reverse("records", args=["tenants"]))
        self.assertTrue(Tenant.objects.filter(pk=self.tenant.pk).exists())

    def test_user_cannot_view_another_users_records(self):
        other_user = get_user_model().objects.create_user(username="another-manager")
        other_property = Property.objects.create(
            owner=other_user,
            name="Private Plaza",
            address="20 Other Street",
        )

        property_list = self.client.get(reverse("records", args=["properties"]))
        dashboard = self.client.get(reverse("dashboard"))
        private_detail = self.client.get(
            reverse("edit_record", args=["properties", other_property.pk])
        )

        self.assertContains(property_list, "Harbor House")
        self.assertNotContains(property_list, "Private Plaza")
        self.assertNotContains(dashboard, "Private Plaza")
        self.assertEqual(private_detail.status_code, 404)

    def test_lease_form_rejects_another_users_unit_and_tenant(self):
        other_user = get_user_model().objects.create_user(username="another-manager")
        other_property = Property.objects.create(
            owner=other_user,
            name="Private Plaza",
            address="20 Other Street",
        )
        other_unit = Unit.objects.create(
            property=other_property,
            unit_number="2B",
            sq_ft=1000,
        )
        other_tenant = Tenant.objects.create(owner=other_user, company_name="Secret Company")

        response = self.client.post(
            reverse("records", args=["leases"]),
            {
                "unit": other_unit.pk,
                "tenant": other_tenant.pk,
                "start_date": date.today().isoformat(),
                "end_date": (date.today() + timedelta(days=30)).isoformat(),
                "monthly_rent": "1000.00",
                "cam_share_pct": "0.00",
                "status": Lease.Status.ACTIVE,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Lease.objects.count(), 1)
        self.assertIn("unit", response.context["form"].errors)
        self.assertIn("tenant", response.context["form"].errors)

    def test_notifications_endpoint_returns_only_this_users_alerts(self):
        other_user = get_user_model().objects.create_user(username="another-manager")
        other_property = Property.objects.create(
            owner=other_user,
            name="Private Plaza",
            address="20 Other Street",
        )
        other_unit = Unit.objects.create(
            property=other_property,
            unit_number="2B",
            sq_ft=1000,
        )
        other_tenant = Tenant.objects.create(owner=other_user, company_name="Secret Company")
        Lease.objects.create(
            unit=other_unit,
            tenant=other_tenant,
            start_date=date.today(),
            end_date=date.today(),
            monthly_rent=Decimal("1000.00"),
        )

        response = self.client.get(reverse("notifications"))
        alerts = response.json()["notifications"]

        self.assertEqual(response.status_code, 200)
        self.assertTrue(any("Northstar Studio" in alert["title"] for alert in alerts))
        self.assertFalse(any("Secret Company" in alert["title"] for alert in alerts))

    def test_portfolio_add_unit_saves_monthly_rent_and_status(self):
        response = self.client.post(
            reverse("portfolio"),
            {
                "property": self.property.pk,
                "unit_number": "12B",
                "monthly_rent": "18500.00",
                "status": Unit.Status.VACANT,
                "floor": "",
                "sq_ft": "1",
                "base_tax_rate": "0",
            },
        )

        self.assertRedirects(response, reverse("portfolio"))
        unit = Unit.objects.get(property=self.property, unit_number="12B")
        self.assertEqual(unit.monthly_rent, Decimal("18500.00"))
        self.assertEqual(unit.status, Unit.Status.VACANT)

    def test_portfolio_property_filter_is_scoped_to_current_user(self):
        other_user = get_user_model().objects.create_user(username="other-portfolio-user")
        other_property = Property.objects.create(
            owner=other_user,
            name="Other Portfolio",
            address="99 Other Road",
        )
        Unit.objects.create(property=other_property, unit_number="99A", sq_ft=1000)

        response = self.client.get(reverse("portfolio"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "4A")
        self.assertNotContains(response, "99A")

    def test_notification_center_renders_owned_alerts(self):
        response = self.client.get(reverse("notification_center"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Notifications")
        self.assertContains(response, "Northstar Studio")

    def test_switch_account_logs_out_and_returns_to_login(self):
        response = self.client.post(reverse("logout"))

        self.assertRedirects(response, reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)


class SignUpTests(TestCase):
    def test_registration_creates_account_and_signs_user_in(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "new-manager",
                "first_name": "Avery",
                "last_name": "Chen",
                "email": "avery@example.com",
                "password1": "M!ghty-Long-Passphrase-984",
                "password2": "M!ghty-Long-Passphrase-984",
            },
        )

        user = get_user_model().objects.get(username="new-manager")
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertEqual(user.email, "avery@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_registration_rejects_duplicate_email(self):
        get_user_model().objects.create_user(
            username="existing",
            email="avery@example.com",
            password="another-safe-password",
        )

        form = SignUpForm(
            {
                "username": "new-manager",
                "first_name": "Avery",
                "last_name": "Chen",
                "email": "AVERY@example.com",
                "password1": "M!ghty-Long-Passphrase-984",
                "password2": "M!ghty-Long-Passphrase-984",
            }
        )

        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_login_page_offers_public_account_registration(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, reverse("signup"))


class LoginFlowTests(TestCase):
    def test_property_manager_can_log_in_with_email(self):
        user = get_user_model().objects.create_user(
            username="manager-email",
            email="manager@example.com",
            password="safe-test-password",
        )
        response = self.client.post(
            reverse("login"),
            {"username": "MANAGER@example.com", "password": "safe-test-password", "role": "manager"},
        )
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_manager_cannot_use_admin_login_selector(self):
        get_user_model().objects.create_user(
            username="ordinary-manager",
            email="ordinary@example.com",
            password="safe-test-password",
        )
        response = self.client.post(
            reverse("login"),
            {"username": "ordinary@example.com", "password": "safe-test-password", "role": "admin"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(response, "does not have administrator access")

    def test_staff_account_uses_admin_login_selector(self):
        admin = get_user_model().objects.create_user(
            username="site-admin",
            email="admin@example.com",
            password="safe-test-password",
            is_staff=True,
        )
        response = self.client.post(
            reverse("login"),
            {"username": "admin@example.com", "password": "safe-test-password", "role": "admin"},
        )
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), admin.pk)


class AccountSwitcherTests(TestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user(
            username="switch-manager",
            email="manager@switch.test",
            first_name="Morgan",
            password="safe-test-password",
        )
        self.admin = get_user_model().objects.create_user(
            username="switch-admin",
            email="admin@switch.test",
            first_name="Avery",
            password="safe-test-password",
            is_staff=True,
        )
        self.tenant = get_user_model().objects.create_user(
            username="switch-tenant",
            email="tenant@switch.test",
            first_name="Taylor",
            password="safe-test-password",
        )
        property_record = Property.objects.create(
            owner=self.manager, name="Switcher Test Property", address="1 Switch Road"
        )
        tenant_record = Tenant.objects.create(
            owner=self.manager, company_name="Switcher Tenant", email=self.tenant.email
        )
        TenantAccount.objects.create(user=self.tenant, tenant=tenant_record)

    def test_profile_bubble_opens_account_menu_instead_of_signing_out(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-account-switcher-toggle')
        self.assertContains(response, 'data-account-switcher-menu')
        self.assertContains(response, 'Administrator · Currently signed in')
        self.assertContains(response, 'action="' + reverse("logout") + '"')

    def test_login_can_be_prefilled_for_a_previous_account_and_role(self):
        response = self.client.get(
            reverse("login"), {"account_email": self.tenant.email, "role": "tenant"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'value="{self.tenant.email}"')
        self.assertContains(response, 'value="tenant" checked')

    def test_authenticated_user_can_open_add_another_account_login_form(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("login"), {"add_account": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Add another account to this device")
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertNotContains(response, 'data-account-switcher-toggle')

    def test_tenant_can_open_previous_account_login_form_without_losing_current_session(self):
        self.client.force_login(self.tenant)
        response = self.client.get(reverse("login"), {
            "account_email": self.manager.email,
            "role": "manager",
            "add_account": "1",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.tenant.pk)
        self.assertContains(response, self.manager.email)

    def test_tenant_cannot_open_normal_login_route_while_authenticated(self):
        self.client.force_login(self.tenant)
        response = self.client.get(reverse("login"))
        self.assertRedirects(response, reverse("tenant_portal"))

    def test_account_menu_renders_history_mount_for_remembered_accounts(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, 'data-account-switcher-history')

    def test_account_switcher_does_not_embed_passwords_or_tokens(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "safe-test-password")
        self.assertNotContains(response, "_auth_user_id")


class TenantPortalTests(TestCase):
    def setUp(self):
        self.manager = get_user_model().objects.create_user(
            username="portal-manager", email="manager@portal.test", password="safe-test-password"
        )
        self.tenant_user = get_user_model().objects.create_user(
            username="portal-tenant", email="tenant@portal.test", password="safe-test-password"
        )
        self.property = Property.objects.create(owner=self.manager, name="Tenant House", address="1 Portal Road")
        self.unit = Unit.objects.create(property=self.property, unit_number="2B", sq_ft=700)
        self.tenant = Tenant.objects.create(
            owner=self.manager, company_name="Portal Tenant", contact_name="Taylor Tenant",
            email="tenant@portal.test"
        )
        self.lease = Lease.objects.create(
            unit=self.unit, tenant=self.tenant, start_date=date.today()-timedelta(days=10),
            end_date=date.today()+timedelta(days=300), monthly_rent=Decimal("1200.00")
        )
        TenantAccount.objects.create(user=self.tenant_user, tenant=self.tenant)

    def test_tenant_role_logs_into_separate_portal(self):
        response = self.client.post(reverse("login"), {
            "username": "tenant@portal.test", "password": "safe-test-password", "role": "tenant"
        })
        self.assertRedirects(response, reverse("tenant_portal"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.tenant_user.pk)

    def test_unlinked_user_cannot_select_tenant_login(self):
        response = self.client.post(reverse("login"), {
            "username": "manager@portal.test", "password": "safe-test-password", "role": "tenant"
        })
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(response, "has not been linked to a tenant record")

    def test_tenant_portal_shows_only_linked_tenant_data(self):
        other = Tenant.objects.create(owner=self.manager, company_name="Different Tenant")
        other_property = Property.objects.create(owner=self.manager, name="Other Tenant Property", address="2 Portal Road")
        other_unit = Unit.objects.create(property=other_property, unit_number="9Z", sq_ft=600)
        Lease.objects.create(
            unit=other_unit, tenant=other, start_date=date.today(),
            end_date=date.today()+timedelta(days=90), monthly_rent=Decimal("990.00")
        )
        self.client.force_login(self.tenant_user)
        response = self.client.get(reverse("tenant_portal"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tenant House")
        self.assertNotContains(response, "Other Tenant Property")

    def test_tenant_is_redirected_away_from_management_routes(self):
        self.client.force_login(self.tenant_user)
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, reverse("tenant_portal"))
        response = self.client.get(reverse("settings"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["is_tenant"])

    def test_tenant_can_submit_maintenance_for_linked_active_unit_only(self):
        self.client.force_login(self.tenant_user)
        response = self.client.post(reverse("tenant_portal"), {
            "issue": "Bathroom light not working", "details": "The ceiling light stopped working."
        })
        self.assertRedirects(response, f"{reverse('tenant_portal')}?section=maintenance")
        item = MaintenanceRequest.objects.get(issue="Bathroom light not working")
        self.assertEqual(item.unit, self.unit)
        self.assertEqual(item.history.first().note, "Submitted by tenant")


    def test_tenant_sections_render_as_separate_workspace_views(self):
        self.client.force_login(self.tenant_user)
        for section, active_page in (
            ("dashboard", "tenant_dashboard"),
            ("lease", "tenant_lease"),
            ("payments", "tenant_payments"),
            ("maintenance", "tenant_maintenance"),
        ):
            response = self.client.get(reverse("tenant_portal"), {"section": section})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context["tenant_section"], section)
            self.assertEqual(response.context["active_page"], active_page)
            self.assertContains(response, 'class="app-shell"')
            self.assertContains(response, 'class="mobile-bottom-nav"')

    def test_tenant_settings_only_show_tenant_preferences(self):
        self.client.force_login(self.tenant_user)
        response = self.client.get(reverse("settings"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tenant")
        self.assertNotContains(response, "Management Defaults")
        self.assertNotContains(response, "Team &amp; Roles")
        self.assertContains(response, "Maintenance updates")

    def test_tenant_can_save_personal_settings_without_manager_fields(self):
        self.client.force_login(self.tenant_user)
        response = self.client.post(reverse("settings"), {
            "theme": "dark",
            "currency": "USD",
            "date_format": "DD/MM/YYYY",
            "time_format": "24h",
            "dashboard_density": "compact",
            "language": "en",
            "reminder_rent_days": "7",
            "maintenance_updates": "on",
            "in_app_notifications": "on",
        })
        self.assertRedirects(response, reverse("settings"))
        preferences = UserPreference.objects.get(user=self.tenant_user)
        self.assertEqual(preferences.theme, "dark")
        self.assertEqual(preferences.currency, "USD")
        self.assertEqual(preferences.reminder_rent_days, 7)
        self.assertTrue(preferences.maintenance_updates)
        self.assertTrue(preferences.in_app_notifications)


class ExpenseLedgerTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="expense-manager", password="safe-test-password")
        self.client.force_login(self.user)
        self.property = Property.objects.create(owner=self.user, name="Cedar Plaza", address="1 Cedar Road")
        self.unit = Unit.objects.create(property=self.property, unit_number="1A", sq_ft=900)
        self.other_user = get_user_model().objects.create_user(username="other-expense-manager")
        self.other_property = Property.objects.create(owner=self.other_user, name="Private Property", address="2 Private Road")
        self.other_unit = Unit.objects.create(property=self.other_property, unit_number="9Z", sq_ft=700)

    def test_user_can_record_expense_and_monthly_cash_flow_uses_it(self):
        response = self.client.post(
            reverse("cash_flow"),
            {
                "entry_type": "expense",
                "property": self.property.pk,
                "unit": self.unit.pk,
                "category": Expense.Category.MAINTENANCE,
                "expense_date": date.today().isoformat(),
                "amount": "1250.50",
                "notes": "Replaced hallway light",
            },
        )
        self.assertRedirects(response, reverse("cash_flow"))
        expense = Expense.objects.get(property=self.property)
        self.assertEqual(expense.amount, Decimal("1250.50"))
        page = self.client.get(reverse("cash_flow"))
        self.assertEqual(page.context["expenses"], Decimal("1250.50"))
        self.assertEqual(page.context["net_cash_flow"], Decimal("-1250.50"))
        self.assertContains(page, "Replaced hallway light")

    def test_expense_form_rejects_another_users_property_and_unit(self):
        response = self.client.post(
            reverse("cash_flow"),
            {
                "entry_type": "expense",
                "property": self.other_property.pk,
                "unit": self.other_unit.pk,
                "category": Expense.Category.UTILITIES,
                "expense_date": date.today().isoformat(),
                "amount": "500.00",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Expense.objects.count(), 0)
        self.assertIn("property", response.context["expense_form"].errors)
        self.assertIn("unit", response.context["expense_form"].errors)

    def test_expense_unit_must_belong_to_selected_property(self):
        response = self.client.post(
            reverse("cash_flow"),
            {
                "entry_type": "expense",
                "property": self.property.pk,
                "unit": self.other_unit.pk,
                "category": Expense.Category.OTHER,
                "expense_date": date.today().isoformat(),
                "amount": "99.00",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Expense.objects.count(), 0)
        self.assertIn("unit", response.context["expense_form"].errors)

    def test_expenses_from_other_users_are_not_in_cash_flow(self):
        Expense.objects.create(
            property=self.other_property,
            expense_date=date.today(),
            amount=Decimal("800.00"),
            category=Expense.Category.OTHER,
        )
        page = self.client.get(reverse("cash_flow"))
        self.assertEqual(page.context["expenses"], Decimal("0.00"))
        self.assertNotContains(page, "Private Property")


class MaintenanceWorkflowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="maintenance-manager", password="safe-test-password")
        self.client.force_login(self.user)
        self.property = Property.objects.create(owner=self.user, name="Maintenance Plaza", address="10 Service Road")
        self.unit = Unit.objects.create(property=self.property, unit_number="2A", sq_ft=850)
        from .models import MaintenanceRequest
        self.request = MaintenanceRequest.objects.create(
            unit=self.unit,
            issue="Leaking kitchen tap",
            priority=MaintenanceRequest.Priority.NORMAL,
            details="Please inspect the tap.",
        )
        self.other_user = get_user_model().objects.create_user(username="other-maintenance-manager")
        self.other_property = Property.objects.create(owner=self.other_user, name="Private Building", address="99 Private Road")
        self.other_unit = Unit.objects.create(property=self.other_property, unit_number="9B", sq_ft=700)
        self.other_request = MaintenanceRequest.objects.create(
            unit=self.other_unit,
            issue="Private maintenance issue",
        )

    def test_owner_can_progress_request_from_open_to_in_progress_to_done(self):
        response = self.client.post(
            reverse("update_maintenance_status", args=[self.request.pk]),
            {"status": "IN_PROGRESS"},
        )
        self.assertRedirects(response, reverse("maintenance"))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "IN_PROGRESS")

        response = self.client.post(
            reverse("update_maintenance_status", args=[self.request.pk]),
            {"status": "DONE"},
        )
        self.assertRedirects(response, reverse("maintenance"))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "DONE")

    def test_owner_can_reopen_completed_request(self):
        self.request.status = "DONE"
        self.request.save(update_fields=["status"])
        response = self.client.post(
            reverse("update_maintenance_status", args=[self.request.pk]),
            {"status": "OPEN"},
        )
        self.assertRedirects(response, reverse("maintenance"))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "OPEN")

    def test_user_cannot_update_another_users_maintenance_request(self):
        response = self.client.post(
            reverse("update_maintenance_status", args=[self.other_request.pk]),
            {"status": "DONE"},
        )
        self.assertEqual(response.status_code, 404)
        self.other_request.refresh_from_db()
        self.assertEqual(self.other_request.status, "OPEN")

    def test_invalid_status_is_rejected(self):
        response = self.client.post(
            reverse("update_maintenance_status", args=[self.request.pk]),
            {"status": "CANCELLED"},
        )
        self.assertRedirects(response, reverse("maintenance"))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "OPEN")

    def test_get_request_does_not_change_status(self):
        response = self.client.get(
            reverse("update_maintenance_status", args=[self.request.pk]),
        )
        self.assertRedirects(response, reverse("maintenance"))
        self.request.refresh_from_db()
        self.assertEqual(self.request.status, "OPEN")


class MaintenanceEvidenceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="evidence-manager", password="safe-test-password")
        self.client.force_login(self.user)
        self.property = Property.objects.create(owner=self.user, name="Evidence Plaza", address="1 Photo Lane")
        self.unit = Unit.objects.create(property=self.property, unit_number="3C", sq_ft=800)

    def make_test_image(self):
        buffer = BytesIO()
        Image.new("RGB", (8, 8), "blue").save(buffer, format="PNG")
        return SimpleUploadedFile("tap.png", buffer.getvalue(), content_type="image/png")

    def test_request_can_store_photo_and_initial_history(self):
        response = self.client.post(
            reverse("maintenance"),
            {
                "issue": "Damaged sink",
                "unit": self.unit.pk,
                "priority": "NORMAL",
                "details": "Photo attached.",
                "photo": self.make_test_image(),
            },
        )
        self.assertRedirects(response, reverse("maintenance"))
        item = MaintenanceRequest.objects.get(issue="Damaged sink")
        self.assertEqual(item.attachments.count(), 1)
        self.assertTrue(item.attachments.first().image.name.endswith(".png"))
        self.assertEqual(item.history.count(), 1)
        self.assertEqual(item.history.first().to_status, MaintenanceRequest.Status.OPEN)

    def test_oversized_photo_is_rejected(self):
        upload = SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1), content_type="image/png")
        response = self.client.post(
            reverse("maintenance"),
            {
                "issue": "Broken window",
                "unit": self.unit.pk,
                "priority": "NORMAL",
                "photo": upload,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MaintenanceRequest.objects.filter(issue="Broken window").exists())

    def test_status_change_records_history_note(self):
        item = MaintenanceRequest.objects.create(unit=self.unit, issue="Loose door handle")
        response = self.client.post(
            reverse("update_maintenance_status", args=[item.pk]),
            {"status": "IN_PROGRESS", "history_note": "Ordered replacement parts."},
        )
        self.assertRedirects(response, reverse("maintenance"))
        event = MaintenanceHistory.objects.get(request=item)
        self.assertEqual(event.from_status, MaintenanceRequest.Status.OPEN)
        self.assertEqual(event.to_status, MaintenanceRequest.Status.IN_PROGRESS)
        self.assertEqual(event.note, "Ordered replacement parts.")

    def test_history_and_attachments_are_scoped_to_owned_requests(self):
        other = get_user_model().objects.create_user(username="evidence-other")
        other_property = Property.objects.create(owner=other, name="Other Plaza", address="2 Photo Lane")
        other_unit = Unit.objects.create(property=other_property, unit_number="9A", sq_ft=600)
        item = MaintenanceRequest.objects.create(unit=other_unit, issue="Private issue")
        MaintenanceHistory.objects.create(
            request=item, changed_by=other, from_status="", to_status=MaintenanceRequest.Status.OPEN
        )
        page = self.client.get(reverse("maintenance"))
        self.assertNotContains(page, "Private issue")



class NotificationSynchronizationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="notification-owner", password="safe-test-password")
        self.client.force_login(self.user)
        self.property = Property.objects.create(owner=self.user, name="Notification Plaza", address="5 Alert Road")
        self.unit = Unit.objects.create(property=self.property, unit_number="5A", sq_ft=750)
        self.tenant = Tenant.objects.create(owner=self.user, company_name="Alert Tenant")
        self.lease = Lease.objects.create(
            unit=self.unit,
            tenant=self.tenant,
            start_date=date.today() - timedelta(days=30),
            end_date=date.today() + timedelta(days=20),
            monthly_rent=Decimal("1500.00"),
        )

    def test_mark_one_notification_read_persists_in_database(self):
        key = f"lease:{self.lease.pk}"
        response = self.client.post(reverse("mark_notification_read"), {"notification_id": key})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(NotificationReadState.objects.filter(user=self.user, notification_key=key).exists())

        payload = self.client.get(reverse("notifications")).json()
        alert = next(item for item in payload["notifications"] if item["id"] == key)
        self.assertTrue(alert["is_read"])
        self.assertEqual(payload["unread_count"], 0)

    def test_mark_all_notifications_read_persists_for_current_user_only(self):
        response = self.client.post(reverse("mark_all_notifications_read"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(NotificationReadState.objects.filter(user=self.user, notification_key=f"lease:{self.lease.pk}").exists())

        other_user = get_user_model().objects.create_user(username="notification-other")
        other_property = Property.objects.create(owner=other_user, name="Other Alert Plaza", address="9 Private Road")
        other_unit = Unit.objects.create(property=other_property, unit_number="9A", sq_ft=700)
        other_tenant = Tenant.objects.create(owner=other_user, company_name="Private Alert Tenant")
        other_lease = Lease.objects.create(
            unit=other_unit,
            tenant=other_tenant,
            start_date=date.today(),
            end_date=date.today() + timedelta(days=10),
            monthly_rent=Decimal("1000.00"),
        )
        self.assertFalse(NotificationReadState.objects.filter(user=other_user, notification_key=f"lease:{other_lease.pk}").exists())

    def test_read_endpoint_rejects_get_and_unknown_notification(self):
        get_response = self.client.get(reverse("mark_notification_read"))
        unknown_response = self.client.post(reverse("mark_notification_read"), {"notification_id": "lease:999999"})
        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(unknown_response.status_code, 404)


class UserPreferenceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="settings-owner", password="safe-test-password")
        self.client.force_login(self.user)

    def valid_settings_payload(self, **overrides):
        payload = {
            "theme": "dark",
            "currency": "PHP",
            "date_format": "DD/MM/YYYY",
            "time_format": "24h",
            "language": "en",
            "dashboard_density": "compact",
            "default_landing_page": "portfolio",
            "default_portfolio_filter": "vacant",
            "default_payment_view": "all",
            "default_lease_duration": "12",
            "default_maintenance_priority": "URGENT",
            "lease_expiry_alerts": "on",
            "overdue_rent_alerts": "on",
            "payment_received_alerts": "on",
            "maintenance_updates": "on",
            "vacancy_alerts": "on",
            "in_app_notifications": "on",
            "reminder_lease_days": "60",
            "reminder_rent_days": "7",
        }
        payload.update(overrides)
        return payload

    def test_settings_page_creates_account_defaults(self):
        response = self.client.get(reverse("settings"))
        self.assertEqual(response.status_code, 200)
        preferences = UserPreference.objects.get(user=self.user)
        self.assertEqual(preferences.theme, UserPreference.Theme.SYSTEM)
        self.assertEqual(preferences.currency, UserPreference.Currency.PHP)
        self.assertContains(response, "Appearance &amp; Regional Preferences")

    def test_preferences_are_saved_to_authenticated_account(self):
        response = self.client.post(reverse("settings"), self.valid_settings_payload())
        self.assertRedirects(response, reverse("settings"))
        preferences = UserPreference.objects.get(user=self.user)
        self.assertEqual(preferences.theme, "dark")
        self.assertEqual(preferences.currency, "PHP")
        self.assertEqual(preferences.date_format, "DD/MM/YYYY")
        self.assertEqual(preferences.default_landing_page, "portfolio")
        self.assertEqual(preferences.default_portfolio_filter, "vacant")
        self.assertEqual(preferences.reminder_lease_days, 60)
        self.assertEqual(preferences.reminder_rent_days, 7)

    def test_preferences_are_isolated_between_accounts(self):
        self.client.post(reverse("settings"), self.valid_settings_payload(theme="dark"))
        another_user = get_user_model().objects.create_user(username="other-settings-owner")
        other_preferences, _ = UserPreference.objects.get_or_create(user=another_user)
        self.assertEqual(UserPreference.objects.get(user=self.user).theme, "dark")
        self.assertEqual(other_preferences.theme, UserPreference.Theme.SYSTEM)

    def test_invalid_preference_value_does_not_overwrite_saved_settings(self):
        preferences, _ = UserPreference.objects.get_or_create(user=self.user)
        preferences.theme = UserPreference.Theme.LIGHT
        preferences.save()
        response = self.client.post(reverse("settings"), self.valid_settings_payload(theme="ultraviolet"))
        self.assertEqual(response.status_code, 200)
        preferences.refresh_from_db()
        self.assertEqual(preferences.theme, UserPreference.Theme.LIGHT)

    def test_saved_theme_preference_is_exposed_to_application_shell(self):
        preferences, _ = UserPreference.objects.get_or_create(user=self.user)
        preferences.theme = UserPreference.Theme.DARK
        preferences.save()
        response = self.client.get(reverse("settings"))
        self.assertContains(response, 'data-theme-preference="dark"')
        self.assertContains(response, 'data-theme="dark"')

    def test_disabling_in_app_notifications_hides_alerts(self):
        preferences, _ = UserPreference.objects.get_or_create(user=self.user)
        preferences.in_app_notifications = False
        preferences.save()
        response = self.client.get(reverse("notifications"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["notifications"], [])


class RoleSpecificDashboardTests(TestCase):
    def test_staff_account_receives_platform_wide_dashboard(self):
        admin = get_user_model().objects.create_user(
            username="platform-admin", password="safe-test-password", is_staff=True
        )
        prop = Property.objects.create(owner=admin, name="Admin View Plaza", address="1 Platform Road")
        unit = Unit.objects.create(property=prop, unit_number="A1", sq_ft=800)
        tenant = Tenant.objects.create(owner=admin, company_name="Platform Tenant")
        Lease.objects.create(
            unit=unit, tenant=tenant, start_date=date.today(),
            end_date=date.today() + timedelta(days=90), monthly_rent=Decimal("18000.00")
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "admin_dashboard.html")
        self.assertContains(response, "Platform overview")
        self.assertContains(response, "Admin View Plaza")
        self.assertEqual(response.context["platform_user_count"], 1)
        self.assertEqual(response.context["platform_property_count"], 1)

    def test_tenant_dashboard_shows_only_linked_tenant_summary(self):
        tenant_user = get_user_model().objects.create_user(
            username="portal-tenant", password="safe-test-password"
        )
        owner = get_user_model().objects.create_user(username="portal-owner")
        prop = Property.objects.create(owner=owner, name="Tenant Home", address="2 Rental Road")
        unit = Unit.objects.create(property=prop, unit_number="T1", sq_ft=650)
        tenant = Tenant.objects.create(owner=owner, company_name="Portal Tenant Co")
        TenantAccount.objects.create(user=tenant_user, tenant=tenant)
        lease = Lease.objects.create(
            unit=unit, tenant=tenant, start_date=date.today() - timedelta(days=20),
            end_date=date.today() + timedelta(days=100), monthly_rent=Decimal("12000.00")
        )
        Payment.objects.create(
            lease=lease, payment_date=date.today(), amount=Decimal("12000.00"),
            status=Payment.Status.PAID
        )
        Payment.objects.create(
            lease=lease, payment_date=date.today(), amount=Decimal("12000.00"),
            status=Payment.Status.OVERDUE
        )
        self.client.force_login(tenant_user)

        response = self.client.get(reverse("tenant_portal"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Outstanding rent")
        self.assertContains(response, "Total paid")
        self.assertContains(response, "Tenant Home")
        self.assertEqual(response.context["outstanding_total"], Decimal("12000.00"))
        self.assertEqual(response.context["paid_total"], Decimal("12000.00"))
        self.assertEqual(response.context["open_maintenance_count"], 0)

    def test_tenant_account_is_redirected_away_from_manager_dashboard(self):
        tenant_user = get_user_model().objects.create_user(
            username="portal-redirect", password="safe-test-password"
        )
        owner = get_user_model().objects.create_user(username="portal-redirect-owner")
        tenant = Tenant.objects.create(owner=owner, company_name="Redirect Tenant")
        TenantAccount.objects.create(user=tenant_user, tenant=tenant)
        self.client.force_login(tenant_user)

        response = self.client.get(reverse("dashboard"))

        self.assertRedirects(response, reverse("tenant_portal"))


class AdminAuditActivityTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="audit-platform-admin", email="audit-admin@example.test",
            password="safe-test-password", is_staff=True,
        )
        self.actor = get_user_model().objects.create_user(
            username="audit-manager", email="audit-manager@example.test",
            password="safe-test-password",
        )
        self.client.force_login(self.admin)

    def test_audit_tab_filters_by_user_action_and_date(self):
        matching = ActionLog.objects.create(
            user=self.actor, action_type="admin.account_activated",
            payload_snapshot={"target_username": "demo-manager"},
        )
        ActionLog.objects.create(
            user=self.admin, action_type="admin.property_suspended",
            payload_snapshot={"property_name": "Private Plaza"},
        )

        response = self.client.get(reverse("admin_console"), {
            "tab": "audit", "audit_q": "audit-manager",
            "action": "admin.account_activated",
            "date_from": matching.created_at.date().isoformat(),
            "date_to": matching.created_at.date().isoformat(),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["audit_entries"]), [matching])
        self.assertContains(response, "demo-manager")
        self.assertNotContains(response, "Private Plaza")

    def test_audit_pagination_keeps_filters_and_limits_page_size(self):
        for index in range(27):
            ActionLog.objects.create(
                user=self.actor, action_type="admin.account_activated",
                payload_snapshot={"sequence": index},
            )

        response = self.client.get(reverse("admin_console"), {
            "tab": "audit", "audit_q": "audit-manager",
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["audit_entries"]), 25)
        self.assertTrue(response.context["audit_page"].has_next())
        self.assertContains(response, "audit_q=audit-manager")


class AdminAccountManagementTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="account-console-admin", email="account-admin@example.test",
            password="safe-test-password", is_staff=True,
        )
        self.manager = get_user_model().objects.create_user(
            username="account-console-manager", email="manager-account@example.test",
            password="safe-test-password",
        )
        self.tenant_user = get_user_model().objects.create_user(
            username="account-console-tenant", email="tenant-account@example.test",
            password="safe-test-password",
        )
        tenant = Tenant.objects.create(owner=self.manager, company_name="Account Detail Tenant")
        TenantAccount.objects.create(user=self.tenant_user, tenant=tenant)
        self.client.force_login(self.admin)

    def test_account_list_filters_by_platform_role_and_status(self):
        self.manager.is_active = False
        self.manager.save(update_fields=["is_active"])
        response = self.client.get(reverse("admin_console"), {
            "tab": "accounts", "role": "manager", "status": "inactive",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item.pk for item in response.context["accounts"]], [self.manager.pk])
        self.assertContains(response, "Property Manager")
        self.assertNotContains(response, "account-console-tenant")

    def test_account_detail_is_read_only_and_shows_linked_tenant(self):
        response = self.client.get(reverse("admin_account_detail", args=[self.tenant_user.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Account Detail Tenant")
        self.assertContains(response, "Tenant")
        self.assertContains(response, "Last sign-in")
        self.assertEqual(TenantAccount.objects.filter(user=self.tenant_user).count(), 1)

    def test_non_admin_cannot_view_account_details(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("admin_account_detail", args=[self.tenant_user.pk]))
        self.assertEqual(response.status_code, 403)

    def test_account_detail_shows_actions_targeting_the_account(self):
        ActionLog.objects.create(
            user=self.admin, action_type="admin.account_activated",
            payload_snapshot={"target_user_id": self.manager.pk, "target_username": self.manager.username},
        )
        response = self.client.get(reverse("admin_account_detail", args=[self.manager.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Admin · Account Activated")
        self.assertEqual(response.context["activity_count"], 1)


class AdminPropertyOversightTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="property-oversight-admin", password="safe-test-password", is_staff=True,
        )
        self.owner = get_user_model().objects.create_user(
            username="property-oversight-owner", email="owner-property@example.test",
            password="safe-test-password",
        )
        self.manager = get_user_model().objects.create_user(
            username="property-oversight-manager", email="manager-property@example.test",
            password="safe-test-password",
        )
        self.property = Property.objects.create(
            owner=self.owner, name="Oversight Plaza", address="10 Review Avenue",
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="A-101", sq_ft=700,
        )
        self.tenant = Tenant.objects.create(owner=self.owner, company_name="Oversight Tenant Ltd")
        Lease.objects.create(
            unit=self.unit, tenant=self.tenant, start_date=date.today(),
            end_date=date.today() + timedelta(days=180), monthly_rent=Decimal("15000.00"),
        )
        from .models import PropertyMembership
        PropertyMembership.objects.create(property=self.property, user=self.manager, role="MANAGER")
        self.client.force_login(self.admin)

    def test_property_filters_by_search_status_and_owner(self):
        response = self.client.get(reverse("admin_console"), {
            "tab": "properties", "property_q": "Oversight", "property_status": "active",
            "property_owner": str(self.owner.pk),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["properties"]), [self.property])
        self.assertEqual(response.context["property_total"], 1)

    def test_property_detail_is_read_only_and_shows_related_records(self):
        response = self.client.get(reverse("admin_property_detail", args=[self.property.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Oversight Tenant Ltd")
        self.assertContains(response, "property-oversight-manager")
        self.assertEqual(response.context["property"].unit_count, 1)
        self.assertEqual(response.context["property"].tenant_count, 1)
        self.assertEqual(Lease.objects.filter(unit=self.unit).count(), 1)

    def test_non_admin_cannot_view_property_details(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("admin_property_detail", args=[self.property.pk]))
        self.assertEqual(response.status_code, 403)

    def test_property_detail_shows_suspension_metadata(self):
        from django.utils import timezone
        self.property.is_suspended = True
        self.property.suspension_reason = "Under platform review"
        self.property.suspended_at = timezone.now()
        self.property.suspended_by = self.admin
        self.property.save()
        response = self.client.get(reverse("admin_property_detail", args=[self.property.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Under platform review")
        self.assertContains(response, "property-oversight-admin")


class AdminAnnouncementManagementTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="announcement-admin", password="safe-test-password", is_staff=True,
        )
        self.client.force_login(self.admin)

    def _configuration_payload(self, **overrides):
        payload = {
            "support_email": "support@example.test",
            "default_currency": "PHP",
            "default_lease_duration": "12",
            "default_maintenance_priority": "NORMAL",
            "announcement_message": "Scheduled maintenance tonight.",
        }
        payload.update(overrides)
        return payload

    def test_admin_can_publish_announcement_and_audit_previous_and_new_values(self):
        from .models import PlatformConfiguration
        config = PlatformConfiguration.objects.create(
            announcement_enabled=False, announcement_message="Old notice",
        )
        response = self.client.post(
            reverse("admin_platform_configuration"),
            self._configuration_payload(announcement_enabled="on"),
        )
        self.assertRedirects(response, reverse("admin_console") + "?tab=configuration")
        config.refresh_from_db()
        self.assertTrue(config.announcement_enabled)
        self.assertEqual(config.announcement_message, "Scheduled maintenance tonight.")
        log = ActionLog.objects.get(action_type="admin.platform_configuration_updated")
        self.assertEqual(log.payload_snapshot["previous_announcement"]["message"], "Old notice")
        self.assertEqual(log.payload_snapshot["announcement_message"], "Scheduled maintenance tonight.")

    def test_admin_cannot_enable_an_empty_announcement(self):
        from .models import PlatformConfiguration
        config = PlatformConfiguration.objects.create(
            announcement_enabled=False, announcement_message="Existing draft",
        )
        response = self.client.post(
            reverse("admin_platform_configuration"),
            self._configuration_payload(announcement_enabled="on", announcement_message="   "),
        )
        self.assertRedirects(response, reverse("admin_console") + "?tab=configuration")
        config.refresh_from_db()
        self.assertFalse(config.announcement_enabled)
        self.assertEqual(config.announcement_message, "Existing draft")
        self.assertFalse(ActionLog.objects.filter(action_type="admin.platform_configuration_updated").exists())

    def test_admin_can_unpublish_without_deleting_saved_message(self):
        from .models import PlatformConfiguration
        config = PlatformConfiguration.objects.create(
            announcement_enabled=True, announcement_message="Keep this draft",
        )
        response = self.client.post(
            reverse("admin_platform_configuration"),
            self._configuration_payload(announcement_message="Keep this draft"),
        )
        self.assertRedirects(response, reverse("admin_console") + "?tab=configuration")
        config.refresh_from_db()
        self.assertFalse(config.announcement_enabled)
        self.assertEqual(config.announcement_message, "Keep this draft")

    def test_non_admin_cannot_update_announcement(self):
        manager = get_user_model().objects.create_user(
            username="announcement-manager", password="safe-test-password",
        )
        self.client.force_login(manager)
        response = self.client.post(
            reverse("admin_platform_configuration"),
            self._configuration_payload(announcement_enabled="on"),
        )
        self.assertEqual(response.status_code, 403)


class AdminAccountSafetyTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="account-safety-admin", password="safe-test-password", is_staff=True,
        )
        self.client.force_login(self.admin)

    def test_administrator_cannot_deactivate_own_account(self):
        response = self.client.post(
            reverse("admin_account_status", args=[self.admin.pk]),
            {"action": "deactivate"},
        )
        self.assertRedirects(response, reverse("admin_console") + "?tab=accounts")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertFalse(ActionLog.objects.filter(action_type="admin.account_deactivated").exists())

    def test_administrator_cannot_demote_own_account(self):
        response = self.client.post(
            reverse("admin_account_role", args=[self.admin.pk]),
            {"role": "manager"},
        )
        self.assertRedirects(response, reverse("admin_console") + "?tab=accounts")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_staff)
        self.assertFalse(ActionLog.objects.filter(action_type="admin.account_role_changed").exists())

    def test_inactive_administrator_cannot_open_admin_console(self):
        inactive_admin = get_user_model().objects.create_user(
            username="inactive-console-admin", password="safe-test-password",
            is_staff=True, is_active=False,
        )
        self.client.force_login(inactive_admin)
        response = self.client.get(reverse("admin_console"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

class AdminConsoleRegressionTests(TestCase):
    """Exercise consequential platform-admin actions against the isolated test DB."""

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="regression-admin", password="safe-test-password", is_staff=True,
        )
        self.second_admin = User.objects.create_user(
            username="regression-admin-two", password="safe-test-password", is_staff=True,
        )
        self.manager = User.objects.create_user(
            username="regression-manager", password="safe-test-password",
        )
        self.owner = User.objects.create_user(
            username="regression-owner", password="safe-test-password",
        )
        self.property = Property.objects.create(
            owner=self.owner, name="Regression Test Plaza", address="1 Isolated Test Road",
        )
        self.client.force_login(self.admin)

    def test_manager_can_be_deactivated_and_reactivated_with_audit_events(self):
        deactivate = self.client.post(
            reverse("admin_account_status", args=[self.manager.pk]), {"action": "deactivate"},
        )
        self.assertRedirects(deactivate, reverse("admin_console") + "?tab=accounts")
        self.manager.refresh_from_db()
        self.assertFalse(self.manager.is_active)
        self.assertTrue(ActionLog.objects.filter(
            action_type="admin.account_deactivated",
            payload_snapshot__target_user_id=self.manager.pk,
        ).exists())

        activate = self.client.post(
            reverse("admin_account_status", args=[self.manager.pk]), {"action": "activate"},
        )
        self.assertRedirects(activate, reverse("admin_console") + "?tab=accounts")
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_active)
        self.assertTrue(ActionLog.objects.filter(
            action_type="admin.account_activated",
            payload_snapshot__target_user_id=self.manager.pk,
        ).exists())

    def test_manager_role_can_be_promoted_and_demoted_with_audit(self):
        promoted = self.client.post(
            reverse("admin_account_role", args=[self.manager.pk]), {"role": "administrator"},
        )
        self.assertRedirects(promoted, reverse("admin_console") + "?tab=accounts")
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_staff)

        demoted = self.client.post(
            reverse("admin_account_role", args=[self.manager.pk]), {"role": "manager"},
        )
        self.assertRedirects(demoted, reverse("admin_console") + "?tab=accounts")
        self.manager.refresh_from_db()
        self.assertFalse(self.manager.is_staff)
        role_events = ActionLog.objects.filter(
            action_type="admin.account_role_changed",
            payload_snapshot__target_user_id=self.manager.pk,
        )
        self.assertEqual(role_events.count(), 2)

    def test_property_can_be_suspended_and_restored_with_audit(self):
        suspended = self.client.post(
            reverse("admin_property_status", args=[self.property.pk]),
            {"action": "suspend", "reason": "Regression test suspension"},
        )
        self.assertRedirects(suspended, reverse("admin_console") + "?tab=properties")
        self.property.refresh_from_db()
        self.assertTrue(self.property.is_suspended)
        self.assertEqual(self.property.suspension_reason, "Regression test suspension")
        self.assertEqual(self.property.suspended_by_id, self.admin.pk)
        self.assertTrue(ActionLog.objects.filter(
            action_type="admin.property_suspended",
            payload_snapshot__property_id=self.property.pk,
        ).exists())

        restored = self.client.post(
            reverse("admin_property_status", args=[self.property.pk]), {"action": "restore"},
        )
        self.assertRedirects(restored, reverse("admin_console") + "?tab=properties")
        self.property.refresh_from_db()
        self.assertFalse(self.property.is_suspended)
        self.assertEqual(self.property.suspension_reason, "")
        self.assertIsNone(self.property.suspended_at)
        self.assertIsNone(self.property.suspended_by_id)
        self.assertTrue(ActionLog.objects.filter(
            action_type="admin.property_restored",
            payload_snapshot__property_id=self.property.pk,
        ).exists())

    def test_property_cannot_be_suspended_without_a_reason(self):
        response = self.client.post(
            reverse("admin_property_status", args=[self.property.pk]),
            {"action": "suspend", "reason": "   "},
        )
        self.assertRedirects(response, reverse("admin_console") + "?tab=properties")
        self.property.refresh_from_db()
        self.assertFalse(self.property.is_suspended)
        self.assertFalse(ActionLog.objects.filter(
            action_type="admin.property_suspended",
            payload_snapshot__property_id=self.property.pk,
        ).exists())

    def test_non_admin_cannot_change_accounts_or_property_status(self):
        self.client.force_login(self.manager)
        account_response = self.client.post(
            reverse("admin_account_status", args=[self.owner.pk]), {"action": "deactivate"},
        )
        property_response = self.client.post(
            reverse("admin_property_status", args=[self.property.pk]),
            {"action": "suspend", "reason": "Should be denied"},
        )
        self.assertEqual(account_response.status_code, 403)
        self.assertEqual(property_response.status_code, 403)
        self.owner.refresh_from_db()
        self.property.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.assertFalse(self.property.is_suspended)



class AdminOverviewDrilldownTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="overview-drilldown-admin", password="safe-test-password", is_staff=True,
        )
        self.owner = get_user_model().objects.create_user(
            username="overview-drilldown-owner", password="safe-test-password",
        )
        self.property = Property.objects.create(
            owner=self.owner, name="Overview Test Property", address="10 Test Street",
        )
        self.tenant = Tenant.objects.create(
            owner=self.owner, company_name="Overview Test Tenant", contact_name="Test Contact",
        )
        self.unit = Unit.objects.create(
            property=self.property, unit_number="A-1", sq_ft=500,
            monthly_rent=Decimal("1200.00"),
        )
        self.lease = Lease.objects.create(
            unit=self.unit, tenant=self.tenant, start_date=date(2026, 1, 1),
            end_date=date(2027, 1, 1), monthly_rent=Decimal("1200.00"),
        )
        self.maintenance = MaintenanceRequest.objects.create(
            unit=self.unit, issue="Test maintenance request",
        )
        self.client.force_login(self.admin)

    def test_overview_metrics_link_to_their_record_sections(self):
        response = self.client.get(reverse("admin_console"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "?tab=accounts")
        self.assertContains(response, "?tab=properties")
        self.assertContains(response, "?tab=records#tenant-records")
        self.assertContains(response, "?tab=records#lease-records")
        self.assertContains(response, "?tab=records#maintenance-records")

    def test_platform_records_tab_shows_paginated_read_only_records(self):
        response = self.client.get(reverse("admin_console"), {"tab": "records"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Overview Test Tenant")
        self.assertContains(response, "Overview Test Property")
        self.assertContains(response, "Test maintenance request")
        self.assertEqual(response.context["tenant_records_total"], 1)
        self.assertEqual(response.context["lease_records_total"], 1)
        self.assertEqual(response.context["maintenance_records_total"], 1)

    def test_non_admin_cannot_open_platform_records(self):
        manager = get_user_model().objects.create_user(
            username="overview-drilldown-manager", password="safe-test-password",
        )
        self.client.force_login(manager)
        response = self.client.get(reverse("admin_console"), {"tab": "records"})
        self.assertEqual(response.status_code, 403)


class AdminAuditCsvExportTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="csv-platform-admin", email="csv-admin@example.test",
            password="safe-test-password", is_staff=True,
        )
        self.manager = get_user_model().objects.create_user(
            username="csv-audit-manager", email="csv-manager@example.test",
            password="safe-test-password",
        )
        self.client.force_login(self.admin)

    def test_export_includes_only_matching_audit_filters(self):
        matching = ActionLog.objects.create(
            user=self.manager, action_type="admin.account_activated",
            payload_snapshot={"target_username": "csv-target"},
        )
        ActionLog.objects.create(
            user=self.admin, action_type="admin.property_suspended",
            payload_snapshot={"property_name": "Unrelated Property"},
        )

        response = self.client.get(reverse("admin_audit_export"), {
            "audit_q": "csv-audit-manager",
            "action": "admin.account_activated",
            "date_from": matching.created_at.date().isoformat(),
            "date_to": matching.created_at.date().isoformat(),
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertIn("csv-audit-manager", response.content.decode("utf-8-sig"))
        self.assertIn("csv-target", response.content.decode("utf-8-sig"))
        self.assertNotIn("Unrelated Property", response.content.decode("utf-8-sig"))

    def test_export_escapes_spreadsheet_formula_values(self):
        ActionLog.objects.create(
            user=self.manager, action_type="=HYPERLINK(\"https://example.test\")",
            payload_snapshot={"note": "=1+1"},
        )
        response = self.client.get(reverse("admin_audit_export"))
        content = response.content.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", content)
        self.assertIn('""note"": ""=1+1""', content)

    def test_non_admin_cannot_export_audit_activity(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("admin_audit_export"))
        self.assertEqual(response.status_code, 403)


class AdminMembershipDirectoryTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username="membership-directory-admin", password="safe-test-password", is_staff=True,
        )
        self.owner = User.objects.create_user(
            username="membership-directory-owner", password="safe-test-password",
        )
        self.manager = User.objects.create_user(
            username="directory-manager", email="directory-manager@example.test", password="safe-test-password",
        )
        self.viewer = User.objects.create_user(
            username="directory-viewer", email="directory-viewer@example.test", password="safe-test-password",
        )
        self.property = Property.objects.create(
            owner=self.owner, name="Directory Test Residences", address="22 Directory Avenue",
        )
        PropertyMembership.objects.create(
            property=self.property, user=self.manager, role=PropertyMembership.Role.MANAGER, invited_by=self.owner,
        )
        PropertyMembership.objects.create(
            property=self.property, user=self.viewer, role=PropertyMembership.Role.VIEWER, invited_by=self.owner,
        )
        self.client.force_login(self.admin)

    def test_membership_directory_filters_by_account_property_and_role(self):
        response = self.client.get(reverse("admin_console"), {
            "tab": "roles", "membership_q": "directory-manager",
            "membership_role": PropertyMembership.Role.MANAGER,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "directory-manager")
        self.assertNotContains(response, "directory-viewer")

        by_property = self.client.get(reverse("admin_console"), {
            "tab": "roles", "membership_q": "Directory Test Residences",
        })
        self.assertContains(by_property, "directory-manager")
        self.assertContains(by_property, "directory-viewer")

    def test_membership_directory_paginates_and_retains_filters(self):
        for index in range(26):
            user = get_user_model().objects.create_user(
                username=f"directory-extra-{index:02d}", password="safe-test-password",
            )
            PropertyMembership.objects.create(
                property=self.property, user=user, role=PropertyMembership.Role.VIEWER, invited_by=self.owner,
            )
        response = self.client.get(reverse("admin_console"), {
            "tab": "roles", "membership_q": "Directory Test", "membership_page": 2,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Page 2 of 2")
        self.assertContains(response, "membership_q=Directory%20Test")

    def test_non_admin_cannot_view_membership_directory(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("admin_console"), {"tab": "roles"})
        self.assertEqual(response.status_code, 403)


class AdminConfirmationDialogTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="confirmation-dialog-admin", password="safe-test-password", is_staff=True,
        )
        self.client.force_login(self.admin)

    def test_confirmation_dialog_is_rendered_for_admin_console(self):
        response = self.client.get(reverse("admin_console"), {"tab": "accounts"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-admin-confirm-dialog')
        self.assertContains(response, 'data-admin-confirm-cancel')
        self.assertContains(response, 'data-admin-confirm-continue')
        self.assertContains(response, 'data-admin-confirm')

    def test_confirmation_initialization_handles_already_loaded_document(self):
        response = self.client.get(reverse("admin_console"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'if (document.readyState === "loading")')
        self.assertContains(response, 'initializeAdminConfirmations();')
        self.assertContains(response, 'document.addEventListener("submit"')
        self.assertContains(response, 'form.requestSubmit(submitter)')


class AdminConsolePresentationRegressionTests(TestCase):
    """Ensure every Admin Console section continues to render for administrators."""

    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="admin-presentation-check", password="safe-test-password", is_staff=True,
        )
        self.client.force_login(self.admin)

    def test_all_seven_console_sections_render_with_one_active_navigation_item(self):
        sections = (
            "overview", "accounts", "properties", "records",
            "roles", "audit", "configuration",
        )
        for section in sections:
            with self.subTest(section=section):
                response = self.client.get(reverse("admin_console"), {"tab": section})
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'class="admin-console-page"')
                self.assertContains(response, 'aria-label="Admin Console sections"')
                self.assertContains(response, f'?tab={section}')
                self.assertContains(response, 'aria-current="page"')

    def test_admin_console_keeps_mobile_navigation_and_confirmation_controls(self):
        response = self.client.get(reverse("admin_console"), {"tab": "accounts"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="admin-console-tabs"')
        self.assertContains(response, 'data-admin-confirm-dialog')
        self.assertContains(response, 'data-admin-confirm-cancel')
        self.assertContains(response, 'data-admin-confirm-continue')


class TenantMobileNavigationIconTests(TestCase):
    def test_tenant_bottom_navigation_uses_the_same_svg_icon_pattern(self):
        template = (Path(__file__).resolve().parent.parent / "templates" / "base.html").read_text()
        primary_nav = template.split('<nav class="mobile-bottom-nav"', 1)[-1]
        tenant_bottom_nav = primary_nav.split('{% else %}', 1)[0]
        self.assertEqual(tenant_bottom_nav.count("<svg"), 4)
        self.assertEqual(tenant_bottom_nav.count("</svg>"), 4)



class AdministratorAuditRemediationTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="admin-audit-remediation", password="safe-test-password", is_staff=True,
        )
        self.client.force_login(self.admin)

    def test_admin_console_configuration_and_overview_controls_render(self):
        overview = self.client.get(reverse("admin_console"), {"tab": "overview"})
        self.assertEqual(overview.status_code, 200)
        self.assertContains(overview, "Recent platform activity")
        self.assertContains(overview, "Quick actions")
        configuration = self.client.get(reverse("admin_console"), {"tab": "configuration"})
        self.assertContains(configuration, 'class="admin-config-form"')

    def test_account_role_form_hides_tenant_record_selector_for_non_tenant(self):
        get_user_model().objects.create_user(username="role-form-manager", password="safe-test-password")
        response = self.client.get(reverse("admin_console"), {"tab": "accounts"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-tenant-role-fields hidden')

    def test_admin_mobile_header_and_drawer_navigation_are_present(self):
        response = self.client.get(reverse("admin_console"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="menu-toggle"')
        self.assertContains(response, 'class="mobile-brand"')
        self.assertContains(response, 'class="nav-link active" href="/admin-console/"')
        self.assertNotContains(response, 'No properties yet')

    def test_audit_rows_use_readable_action_and_json_detail(self):
        ActionLog.objects.create(
            user=self.admin, action_type="demo.account_seeded",
            payload_snapshot={"properties": ["Cedar Grove"], "sample": True},
        )
        response = self.client.get(reverse("admin_console"), {"tab": "audit"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Demo · Account Seeded")
        self.assertContains(response, "Cedar Grove")
        self.assertNotContains(response, "{&#x27;properties&#x27;")


class PwaInstallOptionTests(TestCase):
    def test_shared_workspace_exposes_two_step_install_confirmation(self):
        template = (Path(__file__).resolve().parent.parent / "templates" / "base.html").read_text()
        self.assertIn('class="install-app-button"', template)
        self.assertIn('data-install-app-help', template)
        self.assertIn('Install StrideLease?', template)
        self.assertIn('data-install-app-confirm', template)
        self.assertIn('data-install-app-close', template)

    def test_confirmation_invokes_native_prompt_before_manual_fallback(self):
        script = (Path(__file__).resolve().parent.parent / "static" / "core" / "app.js").read_text()
        self.assertIn('beforeinstallprompt', script)
        self.assertIn('promptEvent.prompt()', script)
        self.assertIn('showManualInstallHelp()', script)
        self.assertIn('Add to Home Screen', script)
        self.assertIn('display-mode: standalone', script)
