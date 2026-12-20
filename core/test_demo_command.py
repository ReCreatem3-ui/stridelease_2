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
        self.assertEqual(
            Payment.objects.filter(
                lease__unit__property__owner=demo,
                status=Payment.Status.PAID,
            ).count() > 0,
            True,
        )
        self.assertTrue(Payment.objects.filter(
            lease__unit__property__owner=demo,
            status=Payment.Status.PENDING,
        ).exists())
        self.assertTrue(Payment.objects.filter(
            lease__unit__property__owner=demo,
            status=Payment.Status.OVERDUE,
        ).exists())

        another_user = User.objects.create_user(username="separate-manager")
        self.assertEqual(Property.objects.filter(owner=another_user).count(), 0)

    def test_refresh_replaces_demo_ledger_without_duplicates(self):
        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())
        demo = get_user_model().objects.get(username="stridelease-demo")
        Tenant.objects.create(owner=demo, company_name="Temporary Demo Tenant")

        call_command("seed_demo_account", password="test-demo-password", stdout=StringIO())

        self.assertFalse(Tenant.objects.filter(owner=demo, company_name="Temporary Demo Tenant").exists())
        self.assertEqual(Tenant.objects.filter(owner=demo).count(), 22)
        self.assertEqual(Payment.objects.filter(lease__unit__property__owner=demo).count(), 264)
        self.assertEqual(Expense.objects.filter(property__owner=demo).count(), 72)
