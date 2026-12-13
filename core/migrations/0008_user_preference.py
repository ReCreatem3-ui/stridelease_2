from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0007_notification_read_state"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UserPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("theme", models.CharField(choices=[("system", "System default"), ("light", "Light"), ("dark", "Dark")], default="system", max_length=10)),
                ("currency", models.CharField(choices=[("PHP", "Philippine Peso (₱)"), ("USD", "US Dollar ($)"), ("EUR", "Euro (€)")], default="PHP", max_length=3)),
                ("date_format", models.CharField(choices=[("MM/DD/YYYY", "MM/DD/YYYY"), ("DD/MM/YYYY", "DD/MM/YYYY"), ("YYYY-MM-DD", "YYYY-MM-DD")], default="MM/DD/YYYY", max_length=10)),
                ("time_format", models.CharField(choices=[("12h", "12-hour"), ("24h", "24-hour")], default="12h", max_length=3)),
                ("language", models.CharField(choices=[("en", "English"), ("fil", "Filipino")], default="en", max_length=3)),
                ("dashboard_density", models.CharField(choices=[("comfortable", "Comfortable"), ("compact", "Compact")], default="comfortable", max_length=12)),
                ("default_landing_page", models.CharField(choices=[("dashboard", "Dashboard"), ("portfolio", "Portfolio"), ("cash_flow", "Cash Flow"), ("maintenance", "Maintenance")], default="dashboard", max_length=12)),
                ("default_portfolio_filter", models.CharField(choices=[("all", "All units"), ("active", "Occupied"), ("vacant", "Vacant"), ("expiring", "Expiring")], default="all", max_length=10)),
                ("default_payment_view", models.CharField(choices=[("current_month", "Current month"), ("previous_month", "Previous month"), ("all", "All records")], default="current_month", max_length=16)),
                ("default_lease_duration", models.CharField(choices=[("6", "6 months"), ("12", "12 months"), ("24", "24 months")], default="12", max_length=2)),
                ("default_maintenance_priority", models.CharField(choices=[("LOW", "Low"), ("NORMAL", "Normal"), ("URGENT", "Urgent")], default="NORMAL", max_length=10)),
                ("lease_expiry_alerts", models.BooleanField(default=True)),
                ("overdue_rent_alerts", models.BooleanField(default=True)),
                ("payment_received_alerts", models.BooleanField(default=False)),
                ("maintenance_updates", models.BooleanField(default=True)),
                ("vacancy_alerts", models.BooleanField(default=False)),
                ("in_app_notifications", models.BooleanField(default=True)),
                ("reminder_lease_days", models.PositiveSmallIntegerField(default=30)),
                ("reminder_rent_days", models.PositiveSmallIntegerField(default=3)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="preferences", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
