import calendar
import os
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import (
    ActionLog, Expense, Lease, MaintenanceHistory, MaintenanceRequest,
    Payment, Property, RenewalNotice, Tenant, TenantAccount, Unit, UserPreference,
)


TENANTS = [
    ("Northstar Design Studio", "Jamie Cruz"),
    ("Mira Santos", "Mira Santos"),
    ("Brightline Consulting", "Noah Reyes"),
    ("Harbor Creative Co.", "Avery Lim"),
    ("Summit Analytics", "Taylor Garcia"),
    ("Willow & Co.", "Jordan Dela Cruz"),
    ("Metroline Services", "Casey Mendoza"),
    ("Juniper Architecture", "Riley Navarro"),
    ("Copperline Logistics", "Morgan Flores"),
    ("Blue Oak Learning Center", "Drew Villanueva"),
    ("Solstice Wellness", "Cameron Bautista"),
    ("Evergreen Legal Group", "Quinn Ramos"),
    ("Paper Plane Media", "Skyler Castillo"),
    ("CivicWorks Foundation", "Reese Aquino"),
    ("Lighthouse Dental Studio", "Parker Dominguez"),
    ("Daybreak Foods", "Emerson Santiago"),
    ("Atlas Creative Lab", "Rowan Mercado"),
    ("Silver Fern Trading", "Finley Torres"),
    ("Kindred Accounting", "Hayden Garcia"),
    ("Westbridge Review Center", "Dakota Lim"),
    ("Mosaic Home Concepts", "Alexis Rivera"),
    ("Redwood Digital", "Kendall Reyes"),
]


def month_start(today, months_ago):
    index = today.year * 12 + today.month - 1 - months_ago
    return today.replace(year=index // 12, month=index % 12 + 1, day=1)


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
        user, created = User.objects.get_or_create(
            username="stridelease-demo",
            defaults={
                "email": "demo@stridelease.local",
                "first_name": "Alex",
                "last_name": "Morgan",
                "is_active": True,
            },
        )
        user.email = "demo@stridelease.local"
        user.first_name = "Alex"
        user.last_name = "Morgan"
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False
        user.set_password(password)
        user.save()

        # Dedicated platform administrator for demos; never grant superuser access.
        admin_user, _ = User.objects.get_or_create(
            username="stridelease-demo-admin",
            defaults={
                "email": "admin.demo@stridelease.local",
                "first_name": "StrideLease",
                "last_name": "Administrator",
                "is_active": True,
            },
        )
        admin_user.email = "admin.demo@stridelease.local"
        admin_user.first_name = "StrideLease"
        admin_user.last_name = "Administrator"
        admin_user.is_active = True
        admin_user.is_staff = True
        admin_user.is_superuser = False
        admin_user.set_password(password)
        admin_user.save()

        # A separate tenant login is linked to the seeded Northstar lease below.
        tenant_user, _ = User.objects.get_or_create(
            username="stridelease-demo-tenant",
            defaults={
                "email": "tenant.demo@stridelease.local",
                "first_name": "Jamie",
                "last_name": "Cruz",
                "is_active": True,
            },
        )
        tenant_user.email = "tenant.demo@stridelease.local"
        tenant_user.first_name = "Jamie"
        tenant_user.last_name = "Cruz"
        tenant_user.is_active = True
        tenant_user.is_staff = False
        tenant_user.is_superuser = False
        tenant_user.set_password(password)
        tenant_user.save()

        today = timezone.localdate()
        property_specs = [
            ("Cedar Grove Residences", "18 Cedar Avenue, Quezon City"),
            ("Maple Heights Apartments", "42 Maple Street, Quezon City"),
        ]
        properties = {}
        for name, address in property_specs:
            prop, _ = Property.objects.update_or_create(
                owner=user, name=name, defaults={"address": address}
            )
            properties[name] = prop

        units = {}
        leases = []
        tenants = {}
        for index, (company, contact) in enumerate(TENANTS):
            tenant_email = f"tenant{index + 1:02d}@example.test"
            tenant, _ = Tenant.objects.update_or_create(
                owner=user,
                company_name=company,
                defaults={
                    "contact_name": contact,
                    "email": tenant_email,
                    "phone": f"+63 917 555 {index + 101:04d}",
                },
            )
            tenants[company] = tenant

        demo_tenant = tenants["Northstar Design Studio"]
        existing_tenant_link = TenantAccount.objects.filter(tenant=demo_tenant).first()
        existing_user_link = TenantAccount.objects.filter(user=tenant_user).first()
        if existing_tenant_link and existing_tenant_link.user_id != tenant_user.pk:
            raise CommandError(
                "Northstar Design Studio is already linked to another portal account; "
                "refusing to replace that account."
            )
        if existing_user_link and existing_user_link.tenant_id != demo_tenant.pk:
            raise CommandError(
                "The demo tenant login is already linked to a different tenant; "
                "refusing to change that association."
            )
        TenantAccount.objects.get_or_create(
            user=tenant_user,
            defaults={"tenant": demo_tenant},
        )

        UserPreference.objects.get_or_create(user=admin_user)
        UserPreference.objects.get_or_create(user=tenant_user)

        for property_index, (property_name, prop) in enumerate(properties.items()):
            for local_index in range(12):
                number = f"{(property_index + 1) * 100 + local_index + 1}"
                rent = Decimal(17500 + (property_index * 12 + local_index) * 450)
                vacant = local_index == 11
                expiring = local_index == 5
                unit, _ = Unit.objects.update_or_create(
                    property=prop,
                    unit_number=number,
                    defaults={
                        "floor": str(local_index // 4 + 1),
                        "sq_ft": 650 + local_index * 28 + property_index * 35,
                        "monthly_rent": rent,
                        "status": (
                            Unit.Status.VACANT if vacant else
                            Unit.Status.EXPIRING if expiring else
                            Unit.Status.OCCUPIED
                        ),
                    },
                )
                units[number] = unit

                if vacant:
                    continue

                tenant_index = property_index * 11 + local_index
                company, _contact = TENANTS[tenant_index]
                start_ago = 420 + tenant_index * 7
                end_ahead = 25 + (tenant_index * 31) % 520
                status = (
                    Lease.Status.EXPIRING_SOON
                    if end_ahead <= 90 else Lease.Status.ACTIVE
                )
                lease, _ = Lease.objects.update_or_create(
                    unit=unit,
                    defaults={
                        "tenant": tenants[company],
                        "start_date": today - timedelta(days=start_ago),
                        "end_date": today + timedelta(days=end_ahead),
                        "monthly_rent": rent,
                        "cam_share_pct": Decimal("5.00"),
                        "status": status,
                    },
                )
                leases.append((lease, tenant_index))

        # Remove obsolete demo tenants only when no lease still references them.
        # This keeps refreshes tidy without deleting tenants tied to legacy records.
        Tenant.objects.filter(
            owner=user,
            leases__isnull=True,
        ).exclude(
            company_name__in=[company for company, _contact in TENANTS],
        ).delete()

        # Replace only demo-owned ledger rows so repeated runs stay deterministic.
        Payment.objects.filter(lease__unit__property__owner=user).delete()
        Expense.objects.filter(property__owner=user).delete()

        payment_count = 0
        for lease, tenant_index in leases:
            for months_ago in range(11, -1, -1):
                first = month_start(today, months_ago)
                last_day = calendar.monthrange(first.year, first.month)[1]
                is_current = months_ago == 0

                if is_current:
                    cycle = tenant_index % 6
                    status = (
                        Payment.Status.PENDING if cycle == 3 else
                        Payment.Status.OVERDUE if cycle == 4 else
                        Payment.Status.PAID
                    )
                    amount = lease.monthly_rent
                    if cycle == 5:
                        amount = (lease.monthly_rent / Decimal("2")).quantize(Decimal("0.01"))
                    day = min(26 if status == Payment.Status.PENDING else 10, last_day)
                    if status == Payment.Status.PAID:
                        day = min(today.day, day)
                else:
                    # A few late historical receipts make the ledger less uniform.
                    status = (
                        Payment.Status.OVERDUE
                        if (tenant_index + months_ago) % 17 == 0
                        else Payment.Status.PAID
                    )
                    amount = lease.monthly_rent
                    day = min(8 + tenant_index % 12, last_day)

                payment_date = first + timedelta(days=day - 1)
                note = f"Demo rent {first:%Y-%m} · {lease.unit.property.name}"
                Payment.objects.create(
                    lease=lease,
                    payment_date=payment_date,
                    amount=amount,
                    status=status,
                    notes=note,
                )
                payment_count += 1

        expense_categories = [
            Expense.Category.UTILITIES,
            Expense.Category.CLEANING,
            Expense.Category.MAINTENANCE,
            Expense.Category.INSURANCE,
        ]
        for property_index, prop in enumerate(properties.values()):
            for months_ago in range(11, -1, -1):
                first = month_start(today, months_ago)
                for category_index, category in enumerate(expense_categories[:3]):
                    amount = Decimal(1600 + property_index * 550 + months_ago * 35 + category_index * 420)
                    Expense.objects.create(
                        property=prop,
                        unit=None,
                        category=category,
                        expense_date=first + timedelta(days=min(4 + category_index * 7, 26)),
                        amount=amount,
                        notes=f"Demo {category.lower()} expense · {first:%b %Y}",
                    )

        MaintenanceRequest.objects.filter(unit__property__owner=user).delete()
        RenewalNotice.objects.filter(lease__unit__property__owner=user).delete()

        maintenance_specs = [
            ("101", "Kitchen sink leak", "URGENT", "Tenant reported a slow leak beneath the sink. Plumber scheduled for inspection.", "OPEN"),
            ("102", "Bathroom exhaust fan replacement", "NORMAL", "Replacement part received; technician visit confirmed.", "IN_PROGRESS"),
            ("103", "Air-conditioning preventive service", "NORMAL", "Quarterly filter cleaning and cooling performance check.", "DONE"),
            ("104", "Window latch adjustment", "LOW", "Adjusted latch and verified secure closing.", "DONE"),
            ("105", "Water heater inspection", "NORMAL", "Intermittent hot-water issue reported by tenant.", "OPEN"),
            ("106", "Balcony drain cleaning", "LOW", "Routine drain clearing before the rainy season.", "IN_PROGRESS"),
            ("201", "Hallway lighting repair", "NORMAL", "Replaced two corridor fixtures and tested the circuit.", "DONE"),
            ("202", "Water pressure check", "NORMAL", "Checked riser pressure and cleaned faucet aerators.", "DONE"),
            ("203", "Ceiling paint touch-up", "LOW", "Touch-up requested after a minor plumbing repair.", "OPEN"),
            ("204", "Smoke detector battery", "URGENT", "Low-battery alert; replacement and test required.", "IN_PROGRESS"),
            ("205", "Door closer adjustment", "LOW", "Adjusted common-area door closer.", "DONE"),
            ("206", "Air-conditioning noise", "NORMAL", "Technician to inspect indoor unit vibration.", "OPEN"),
        ]
        for unit_no, issue, priority, details, status in maintenance_specs:
            item, _ = MaintenanceRequest.objects.update_or_create(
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

        for lease, _tenant_index in leases:
            if lease.status == Lease.Status.EXPIRING_SOON:
                RenewalNotice.objects.get_or_create(
                    lease=lease,
                    sent_at__isnull=True,
                    defaults={
                        "action_type": "renewal_reminder",
                        "payload_snapshot": {
                            "demo": True,
                            "note": "Sample upcoming renewal reminder.",
                        },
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
                "payment_received_alerts": True,
                "maintenance_updates": True,
                "vacancy_alerts": True,
                "onboarding_completed": True,
            },
        )
        ActionLog.objects.get_or_create(
            user=user,
            action_type="demo.account_seeded",
            payload_snapshot={"properties": list(properties), "sample": True},
        )

        self.stdout.write(self.style.SUCCESS(
            ("Created" if created else "Refreshed")
            + " StrideLease demo account and sample portfolio."
        ))
        self.stdout.write("Property Manager: stridelease-demo (demo@stridelease.local)")
        self.stdout.write("Administrator: stridelease-demo-admin (admin.demo@stridelease.local)")
        self.stdout.write("Tenant: stridelease-demo-tenant (tenant.demo@stridelease.local)")
        self.stdout.write("Password: the value supplied through STRIDELEASE_DEMO_PASSWORD / --password")
        self.stdout.write("Sample portfolio: 2 properties, 24 units, 22 tenants, 22 active leases.")
        self.stdout.write(f"Activity: {payment_count} monthly rent records across 12 months, plus 72 expenses and 12 maintenance requests.")
