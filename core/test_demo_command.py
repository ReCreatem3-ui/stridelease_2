from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from .models import Expense, Lease, MaintenanceRequest, Payment, Property, Tenant, Unit


class DemoAccountCommandTests(TestCase):
    def test_demo_seed_is_repeatable_and_scoped_to_demo_account(self):
        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())
        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())

        User = get_user_model()
        demo = User.objects.get(username="stridelease-demo")
        self.assertTrue(demo.check_password("test-demo-password"))
        self.assertEqual(Property.objects.filter(owner=demo).count(), 1)
        self.assertEqual(Unit.objects.filter(property__owner=demo).count(), 12)
        self.assertEqual(Tenant.objects.filter(owner=demo).count(), 11)
        self.assertEqual(Lease.objects.filter(unit__property__owner=demo).count(), 7)
        self.assertEqual(Payment.objects.filter(lease__unit__property__owner=demo).count(), 7)
        self.assertEqual(Expense.objects.filter(property__owner=demo).count(), 3)
        self.assertEqual(MaintenanceRequest.objects.filter(unit__property__owner=demo).count(), 6)

        today = timezone.localdate()
        recent_dates = set(
            Payment.objects.filter(lease__unit__property__owner=demo)
            .values_list("payment_date", flat=True)
        )
        self.assertIn(today, recent_dates)
        self.assertIn(today - timedelta(days=1), recent_dates)
        self.assertIn(today - timedelta(days=2), recent_dates)
        
        # The public login form accepts the seeded account's email and manager role.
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


        # A separate account must not inherit any of the demo portfolio.
        another_user = User.objects.create_user(username="separate-manager")
        self.assertEqual(Property.objects.filter(owner=another_user).count(), 0)
