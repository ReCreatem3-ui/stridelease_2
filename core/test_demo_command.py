from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from .models import Expense, Lease, MaintenanceRequest, Payment, Property, Tenant, TenantAccount, Unit


class DemoAccountCommandTests(TestCase):
    def test_demo_seed_is_repeatable_scoped_and_login_compatible(self):
        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())
        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())

        User = get_user_model()
        demo = User.objects.get(username="stridelease-demo")
        admin = User.objects.get(username="stridelease-demo-admin")
        tenant_user = User.objects.get(username="stridelease-demo-tenant")
        self.assertTrue(demo.check_password("test-demo-password"))
        self.assertFalse(demo.is_staff)
        self.assertFalse(demo.is_superuser)
        self.assertTrue(admin.check_password("test-demo-password"))
        self.assertTrue(admin.is_staff)
        self.assertFalse(admin.is_superuser)
        self.assertTrue(tenant_user.check_password("test-demo-password"))
        self.assertFalse(tenant_user.is_staff)
        self.assertFalse(tenant_user.is_superuser)
        tenant_record = Tenant.objects.get(owner=demo, company_name="Northstar Design Studio")
        self.assertEqual(
            TenantAccount.objects.get(user=tenant_user).tenant_id,
            tenant_record.pk,
        )
        self.assertEqual(
            TenantAccount.objects.filter(tenant=tenant_record).count(),
            1,
        )
        self.assertEqual(Property.objects.filter(owner=demo).count(), 2)
        self.assertEqual(Unit.objects.filter(property__owner=demo).count(), 24)
        self.assertEqual(Tenant.objects.filter(owner=demo).count(), 22)
        self.assertEqual(Lease.objects.filter(unit__property__owner=demo).count(), 22)
        self.assertEqual(Payment.objects.filter(lease__unit__property__owner=demo).count(), 264)
        self.assertEqual(Expense.objects.filter(property__owner=demo).count(), 72)
        self.assertEqual(MaintenanceRequest.objects.filter(unit__property__owner=demo).count(), 12)

        today = timezone.localdate()
        payment_dates = list(
            Payment.objects.filter(lease__unit__property__owner=demo)
            .values_list("payment_date", flat=True)
        )
        self.assertTrue(any(value.year == today.year and value.month == today.month for value in payment_dates))
        self.assertTrue(any(value < today - timedelta(days=180) for value in payment_dates))
        for status in (Payment.Status.PAID, Payment.Status.PENDING, Payment.Status.OVERDUE):
            self.assertTrue(
                Payment.objects.filter(
                    lease__unit__property__owner=demo,
                    status=status,
                ).exists()
            )

        # Preserve the mobile branch's email + manager-role login behavior.
        response = self.client.post(
            "/accounts/login/",
            {
                "username": "demo@stridelease.local",
                "password": "test-demo-password",
                "role": "manager",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), demo.pk)

        another_user = User.objects.create_user(username="separate-manager")
        self.assertEqual(Property.objects.filter(owner=another_user).count(), 0)

    def test_refresh_removes_obsolete_tenants_without_duplicate_ledger_rows(self):
        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())
        demo = get_user_model().objects.get(username="stridelease-demo")
        Tenant.objects.create(owner=demo, company_name="Temporary Demo Tenant")

        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())

        self.assertFalse(
            Tenant.objects.filter(owner=demo, company_name="Temporary Demo Tenant").exists()
        )
        self.assertEqual(Tenant.objects.filter(owner=demo).count(), 22)
        self.assertEqual(Payment.objects.filter(lease__unit__property__owner=demo).count(), 264)
        self.assertEqual(Expense.objects.filter(property__owner=demo).count(), 72)
