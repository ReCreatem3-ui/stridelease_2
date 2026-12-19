import os
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import (
    ActionLog,
    Expense,
    Lease,
    MaintenanceHistory,
    MaintenanceRequest,
    Payment,
    Property,
    RenewalNotice,
    Tenant,
    Unit,
    UserPreference,
)


class Command(BaseCommand):
    help = "Create or refresh an isolated StrideLease demo account and realistic sample portfolio."

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default=os.environ.get("STRIDELEASE_DEMO_PASSWORD", ""),
            help="Password for the demo account. Prefer STRIDELEASE_DEMO_PASSWORD.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        password = options["password"]
        if not password:
            raise CommandError(
                "Set STRIDELEASE_DEMO_PASSWORD or pass --password. "
                "Do not commit a demo password to source control."
            )

        User = get_user_model()
        username = "stridelease-demo"
        email = "demo@stridelease.local"
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "email": email,
                "first_name": "Alex",
                "last_name": "Morgan",
                "is_active": True,
            },
        )
        user.email = email
        user.first_name = "Alex"
        user.last_name = "Morgan"
        user.is_active = True
        user.set_password(password)
        user.save()

        today = timezone.localdate()
        prop, _ = Property.objects.update_or_create(
            owner=user,
            name="Cedar Grove Residences",
            defaults={"address": "18 Cedar Avenue, Quezon City"},
        )
        units_data = [
            ("101", "1", 820, "OCCUPIED", "18500.00"),
            ("102", "1", 760, "OCCUPIED", "17200.00"),
            ("103", "1", 790, "OCCUPIED", "17800.00"),
            ("104", "1", 805, "VACANT", "18000.00"),
            ("201", "2", 910, "OCCUPIED", "21000.00"),
            ("202", "2", 880, "OCCUPIED", "20500.00"),
            ("203", "2", 895, "EXPIRING", "21500.00"),
            ("204", "2", 870, "OCCUPIED", "19800.00"),
            ("301", "3", 1050, "EXPIRING", "24500.00"),
            ("302", "3", 990, "OCCUPIED", "23200.00"),
            ("303", "3", 1010, "OCCUPIED", "23800.00"),
            ("304", "3", 970, "OCCUPIED", "22500.00"),
        ]
        units = {}
        for number, floor, area, status, rent in units_data:
            unit, _ = Unit.objects.update_or_create(
                property=prop,
                unit_number=number,
                defaults={
                    "floor": floor,
                    "sq_ft": area,
                    "monthly_rent": Decimal(rent),
                    "status": status,
                },
            )
            units[number] = unit

        tenants_data = [
            ("Northstar Design Studio", "Jamie Cruz", "jamie.cruz@example.test", "+63 917 555 0101"),
            ("Mira Santos", "Mira Santos", "mira.santos@example.test", "+63 917 555 0102"),
            ("Brightline Consulting", "Noah Reyes", "noah.reyes@example.test", "+63 917 555 0103"),
            ("Harbor Creative Co.", "Avery Lim", "avery.lim@example.test", "+63 917 555 0104"),
            ("Summit Analytics", "Taylor Garcia", "taylor.garcia@example.test", "+63 917 555 0105"),
            ("Willow & Co.", "Jordan Dela Cruz", "jordan.delacruz@example.test", "+63 917 555 0106"),
            ("Metroline Services", "Casey Mendoza", "casey.mendoza@example.test", "+63 917 555 0107"),
        ]
        tenants = {}
        for company, contact, tenant_email, phone in tenants_data:
            tenant, _ = Tenant.objects.update_or_create(
                owner=user,
                company_name=company,
                defaults={"contact_name": contact, "email": tenant_email, "phone": phone},
            )
            tenants[company] = tenant

        lease_specs = [
            ("101", "Northstar Design Studio", 30, 335, "18500.00", "ACTIVE"),
            ("102", "Mira Santos", 75, 440, "17200.00", "ACTIVE"),
            ("103", "Brightline Consulting", 120, 485, "17800.00", "ACTIVE"),
            ("201", "Harbor Creative Co.", 15, 350, "21000.00", "ACTIVE"),
            ("202", "Summit Analytics", 95, 270, "20500.00", "ACTIVE"),
            ("203", "Willow & Co.", 65, 15, "21500.00", "EXPIRING_SOON"),
            ("204", "Metroline Services", 45, 120, "19800.00", "ACTIVE"),
            ("301", "Northstar Design Studio", 95, 45, "24500.00", "EXPIRING_SOON"),
            ("302", "Mira Santos", 65, 300, "23200.00", "ACTIVE"),
            ("303", "Brightline Consulting", 45, 320, "23800.00", "ACTIVE"),
            ("304", "Harbor Creative Co.", 30, 95, "22500.00", "ACTIVE"),
        ]
        leases = {}
        for unit_no, tenant_name, start_ago, end_ahead, rent, status in lease_specs:
            lease, _ = Lease.objects.update_or_create(
                unit=units[unit_no],
                defaults={
                    "tenant": tenants[tenant_name],
                    "start_date": today - timedelta(days=start_ago),
                    "end_date": today + timedelta(days=end_ahead),
                    "monthly_rent": Decimal(rent),
                    "cam_share_pct": Decimal("5.00"),
                    "status": status,
                },
            )
            leases[unit_no] = lease

        stale_tenants = Tenant.objects.filter(
            owner=user,
            company_name__in=[
                "Cobalt Media",
                "Greenfield Partners",
                "Pinecrest Trading",
                "Studio Eleven",
            ],
        )
        if stale_tenants.filter(leases__isnull=False).exists():
            raise CommandError(
                "An obsolete demo tenant has linked leases; remove those links before refreshing the demo data."
            )
        stale_tenants.delete()

        # A recent sample payment for each leased unit.
        payment_specs = [
            ("101", 3, "18500.00", "PAID", "Monthly rent received · bank transfer"),
            ("102", 2, "17200.00", "PAID", "Monthly rent received · e-wallet"),
            ("103", 1, "17800.00", "PAID", "Monthly rent received · bank transfer"),
            ("201", 4, "21000.00", "PAID", "Monthly rent received · bank transfer"),
            ("202", 2, "20500.00", "PAID", "Monthly rent received · e-wallet"),
            ("203", 0, "21500.00", "PENDING", "Upcoming rent payment"),
            ("204", 5, "19800.00", "OVERDUE", "Rent payment awaiting follow-up"),
            ("301", 2, "24500.00", "PAID", "Monthly rent received · bank transfer"),
            ("302", 1, "23200.00", "PAID", "Monthly rent received · e-wallet"),
            ("303", 0, "23800.00", "PENDING", "Upcoming rent payment"),
            ("304", 3, "22500.00", "PAID", "Monthly rent received · bank transfer"),
        ]
        for unit_no, days_ago, amount, status, note in payment_specs:
            Payment.objects.update_or_create(
                lease=leases[unit_no],
                notes=note,
                defaults={
                    "payment_date": today - timedelta(days=days_ago),
                    "amount": Decimal(amount),
                    "status": status,
                },
            )

        expense_specs = [
            (3, "UTILITIES", "2450.00", "Common-area electricity"),
            (2, "CLEANING", "1800.00", "Shared-area cleaning service"),
            (1, "MAINTENANCE", "3200.00", "Water pump inspection and servicing"),
        ]
        for days_ago, category, amount, note in expense_specs:
            Expense.objects.update_or_create(
                property=prop,
                expense_date=today - timedelta(days=days_ago),
                category=category,
                notes=note,
                defaults={"unit": None, "amount": Decimal(amount)},
            )

        maintenance_specs = [
            ("201", "Air-conditioning preventive service", "NORMAL",
             "Planned maintenance visit: " + (today + timedelta(days=2)).isoformat()
             + ". Inspect filters and test cooling performance.", "OPEN"),
            ("102", "Bathroom exhaust fan replacement", "NORMAL",
             "Parts are ready. Planned maintenance visit: "
             + (today + timedelta(days=4)).isoformat() + ".", "IN_PROGRESS"),
            ("101", "Kitchen sink leak", "URGENT",
             "Tenant reported a slow leak beneath the sink. Please inspect and repair.", "OPEN"),
            ("203", "Balcony drain cleaning", "LOW",
             "Planned maintenance visit: " + (today + timedelta(days=6)).isoformat()
             + ". Clear debris and test drainage.", "OPEN"),
            ("301", "Hallway lighting inspection", "LOW",
             "Completed sample request for maintenance-history demonstration.", "DONE"),
            ("302", "Water pressure check", "NORMAL",
             "Completed sample plumbing inspection.", "DONE"),
        ]
        for unit_no, issue, priority, details, status in maintenance_specs:
            item, created_request = MaintenanceRequest.objects.update_or_create(
                unit=units[unit_no],
                issue=issue,
                defaults={"priority": priority, "details": details, "status": status},
            )
            if not item.history.exists():
                MaintenanceHistory.objects.create(
                    request=item,
                    changed_by=user,
                    from_status="",
                    to_status=MaintenanceRequest.Status.OPEN,
                    note="Demo request created.",
                )
            if status != MaintenanceRequest.Status.OPEN and not item.history.filter(to_status=status).exists():
                MaintenanceHistory.objects.create(
                    request=item,
                    changed_by=user,
                    from_status=MaintenanceRequest.Status.OPEN,
                    to_status=status,
                    note="Sample progress update for demonstration.",
                )

        # Ensure a single visible renewal reminder for the lease nearing expiry.
        RenewalNotice.objects.get_or_create(
            lease=leases["203"],
            sent_at__isnull=True,
            defaults={
                "action_type": "renewal_reminder",
                "payload_snapshot": {"demo": True, "note": "Sample upcoming renewal reminder."},
            },
        )

        UserPreference.objects.update_or_create(
            user=user,
            defaults={
                "theme": UserPreference.Theme.SYSTEM,
                "currency": UserPreference.Currency.PHP,
                "in_app_notifications": True,
                "lease_expiry_alerts": True,
                "overdue_rent_alerts": True,
                "maintenance_updates": True,
            },
        )
        ActionLog.objects.get_or_create(
            user=user,
            action_type="demo.account_seeded",
            payload_snapshot={"property": prop.name, "sample": True},
        )

        self.stdout.write(self.style.SUCCESS(
            ("Created" if created else "Refreshed")
            + " StrideLease demo account and sample portfolio."
        ))
        self.stdout.write("Username: stridelease-demo")
        self.stdout.write("Email: demo@stridelease.local")
        self.stdout.write("Password: the value supplied through STRIDELEASE_DEMO_PASSWORD / --password")
        self.stdout.write("Sample property: Cedar Grove Residences (12 units, 7 tenants, 11 leases)")
        self.stdout.write("Activity: rent payments and expenses across the last 3 days; maintenance requests and history.")
