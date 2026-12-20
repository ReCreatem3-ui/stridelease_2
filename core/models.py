from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Property(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="properties",
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=255)
    is_suspended = models.BooleanField(default=False)
    suspension_reason = models.CharField(max_length=240, blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="suspended_properties",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "properties"

    def __str__(self):
        return self.name


class Unit(models.Model):
    class Status(models.TextChoices):
        VACANT = "VACANT", "Vacant"
        OCCUPIED = "OCCUPIED", "Occupied"
        EXPIRING = "EXPIRING", "Expiring"
        OVERDUE = "OVERDUE", "Overdue"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="units")
    unit_number = models.CharField(max_length=32)
    floor = models.CharField(max_length=32, blank=True)
    sq_ft = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    base_tax_rate = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.VACANT)

    class Meta:
        ordering = ["property__name", "unit_number"]
        constraints = [
            models.UniqueConstraint(fields=["property", "unit_number"], name="unique_property_unit")
        ]

    def __str__(self):
        return f"{self.property.name} · {self.unit_number}"


class Tenant(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tenants",
        null=True,
        blank=True,
    )
    company_name = models.CharField(max_length=160)
    contact_name = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["company_name"]

    def __str__(self):
        return self.company_name


class Lease(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        EXPIRING_SOON = "EXPIRING_SOON", "Expiring soon"
        EXPIRED = "EXPIRED", "Expired"
        RENEWED = "RENEWED", "Renewed"

    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="leases")
    tenant = models.ForeignKey(Tenant, on_delete=models.PROTECT, related_name="leases")
    start_date = models.DateField()
    end_date = models.DateField()
    monthly_rent = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    cam_share_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["end_date"]

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "The lease end date must be on or after its start date."})

    def __str__(self):
        return f"{self.tenant.company_name} · {self.unit}"


class Payment(models.Model):
    class Status(models.TextChoices):
        PAID = "PAID", "Paid"
        PENDING = "PENDING", "Pending"
        OVERDUE = "OVERDUE", "Overdue"

    lease = models.ForeignKey(Lease, on_delete=models.CASCADE, related_name="payments")
    payment_date = models.DateField()
    amount = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PAID)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-payment_date", "-created_at"]


class RenewalNotice(models.Model):
    lease = models.ForeignKey(Lease, on_delete=models.CASCADE, related_name="notices")
    queued_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    action_type = models.CharField(max_length=40, default="renewal_reminder")
    payload_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["queued_at"]


class ActionLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    action_type = models.CharField(max_length=80)
    payload_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Document(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="documents")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to="private_documents/%Y/%m/")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.title


class MaintenanceRequest(models.Model):
    class Priority(models.TextChoices):
        URGENT = "URGENT", "Urgent"
        NORMAL = "NORMAL", "Normal"
        LOW = "LOW", "Low"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        DONE = "DONE", "Done"

    unit = models.ForeignKey(Unit, on_delete=models.CASCADE, related_name="maintenance_requests")
    issue = models.CharField(max_length=160)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    details = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.issue} · {self.unit}"



class MaintenanceHistory(models.Model):
    request = models.ForeignKey(MaintenanceRequest, on_delete=models.CASCADE, related_name="history")
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    from_status = models.CharField(max_length=12, choices=MaintenanceRequest.Status.choices, blank=True)
    to_status = models.CharField(max_length=12, choices=MaintenanceRequest.Status.choices)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.request.issue}: {self.from_status} → {self.to_status}"


class MaintenanceAttachment(models.Model):
    request = models.ForeignKey(MaintenanceRequest, on_delete=models.CASCADE, related_name="attachments")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    image = models.ImageField(upload_to="maintenance/%Y/%m/")
    caption = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Photo for {self.request.issue}"


class Expense(models.Model):
    class Category(models.TextChoices):
        MAINTENANCE = "MAINTENANCE", "Maintenance"
        UTILITIES = "UTILITIES", "Utilities"
        TAXES = "TAXES", "Taxes"
        INSURANCE = "INSURANCE", "Insurance"
        CLEANING = "CLEANING", "Cleaning"
        OTHER = "OTHER", "Other"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="expenses")
    unit = models.ForeignKey(Unit, on_delete=models.SET_NULL, null=True, blank=True, related_name="expenses")
    category = models.CharField(max_length=16, choices=Category.choices, default=Category.OTHER)
    expense_date = models.DateField()
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-expense_date", "-created_at"]

    def clean(self):
        super().clean()
        if self.unit_id and self.property_id and self.unit.property_id != self.property_id:
            raise ValidationError({"unit": "Select a unit that belongs to this property."})

    def __str__(self):
        return f"{self.get_category_display()} · {self.property.name}"


class NotificationReadState(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_read_states")
    notification_key = models.CharField(max_length=80)
    read_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "notification_key"], name="unique_user_notification_read")]
        ordering = ["-read_at"]

    def __str__(self):
        return f"{self.user_id}: {self.notification_key}"


class UserPreference(models.Model):
    class Theme(models.TextChoices):
        SYSTEM = "system", "System default"
        LIGHT = "light", "Light"
        DARK = "dark", "Dark"

    class Currency(models.TextChoices):
        PHP = "PHP", "Philippine Peso (₱)"
        USD = "USD", "US Dollar ($)"
        EUR = "EUR", "Euro (€)"

    class DateFormat(models.TextChoices):
        MDY = "MM/DD/YYYY", "MM/DD/YYYY"
        DMY = "DD/MM/YYYY", "DD/MM/YYYY"
        ISO = "YYYY-MM-DD", "YYYY-MM-DD"

    class TimeFormat(models.TextChoices):
        H12 = "12h", "12-hour"
        H24 = "24h", "24-hour"

    class Density(models.TextChoices):
        COMFORTABLE = "comfortable", "Comfortable"
        COMPACT = "compact", "Compact"

    class LandingPage(models.TextChoices):
        DASHBOARD = "dashboard", "Dashboard"
        PORTFOLIO = "portfolio", "Portfolio"
        CASH_FLOW = "cash_flow", "Cash Flow"
        MAINTENANCE = "maintenance", "Maintenance"

    class PortfolioFilter(models.TextChoices):
        ALL = "all", "All units"
        ACTIVE = "active", "Occupied"
        VACANT = "vacant", "Vacant"
        EXPIRING = "expiring", "Expiring"

    class PaymentView(models.TextChoices):
        CURRENT = "current_month", "Current month"
        PREVIOUS = "previous_month", "Previous month"
        ALL = "all", "All records"

    class LeaseDuration(models.TextChoices):
        SIX = "6", "6 months"
        TWELVE = "12", "12 months"
        TWENTY_FOUR = "24", "24 months"

    class MaintenancePriority(models.TextChoices):
        LOW = "LOW", "Low"
        NORMAL = "NORMAL", "Normal"
        URGENT = "URGENT", "Urgent"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="preferences")
    theme = models.CharField(max_length=10, choices=Theme.choices, default=Theme.SYSTEM)
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.PHP)
    date_format = models.CharField(max_length=10, choices=DateFormat.choices, default=DateFormat.MDY)
    time_format = models.CharField(max_length=3, choices=TimeFormat.choices, default=TimeFormat.H12)
    language = models.CharField(max_length=3, choices=[("en", "English"), ("fil", "Filipino")], default="en")
    dashboard_density = models.CharField(max_length=12, choices=Density.choices, default=Density.COMFORTABLE)
    default_landing_page = models.CharField(max_length=12, choices=LandingPage.choices, default=LandingPage.DASHBOARD)
    default_portfolio_filter = models.CharField(max_length=10, choices=PortfolioFilter.choices, default=PortfolioFilter.ALL)
    default_payment_view = models.CharField(max_length=16, choices=PaymentView.choices, default=PaymentView.CURRENT)
    default_lease_duration = models.CharField(max_length=2, choices=LeaseDuration.choices, default=LeaseDuration.TWELVE)
    default_maintenance_priority = models.CharField(max_length=10, choices=MaintenancePriority.choices, default=MaintenancePriority.NORMAL)
    lease_expiry_alerts = models.BooleanField(default=True)
    overdue_rent_alerts = models.BooleanField(default=True)
    payment_received_alerts = models.BooleanField(default=False)
    maintenance_updates = models.BooleanField(default=True)
    vacancy_alerts = models.BooleanField(default=False)
    in_app_notifications = models.BooleanField(default=True)
    reminder_lease_days = models.PositiveSmallIntegerField(default=30)
    reminder_rent_days = models.PositiveSmallIntegerField(default=3)
    onboarding_completed = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Preferences for {self.user}"


class PropertyMembership(models.Model):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        MANAGER = "MANAGER", "Manager"
        VIEWER = "VIEWER", "Viewer"

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="property_memberships")
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.VIEWER)
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="sent_property_invitations")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["property", "user"], name="unique_property_member")]
        ordering = ["property__name", "user__username"]

    def __str__(self):
        return f"{self.user} · {self.property} ({self.role})"


class TenantAccount(models.Model):
    """Links one authenticated user to one tenant record."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tenant_account")
    tenant = models.OneToOneField(Tenant, on_delete=models.CASCADE, related_name="portal_account")
    linked_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} · {self.tenant}"


class PlatformConfiguration(models.Model):
    class Currency(models.TextChoices):
        PHP = "PHP", "Philippine Peso"
        USD = "USD", "US Dollar"
        EUR = "EUR", "Euro"

    class LeaseDuration(models.TextChoices):
        SIX = "6", "6 months"
        TWELVE = "12", "12 months"
        TWENTY_FOUR = "24", "24 months"

    class MaintenancePriority(models.TextChoices):
        LOW = "LOW", "Low"
        NORMAL = "NORMAL", "Normal"
        URGENT = "URGENT", "Urgent"

    support_email = models.EmailField(blank=True)
    default_currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.PHP)
    default_lease_duration = models.CharField(max_length=2, choices=LeaseDuration.choices, default=LeaseDuration.TWELVE)
    default_maintenance_priority = models.CharField(
        max_length=10, choices=MaintenancePriority.choices, default=MaintenancePriority.NORMAL
    )
    announcement_enabled = models.BooleanField(default=False)
    announcement_message = models.CharField(max_length=240, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="platform_configuration_updates",
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "StrideLease platform configuration"
