from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0012_tenant_account"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="property",
            name="is_suspended",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="property",
            name="suspension_reason",
            field=models.CharField(blank=True, max_length=240),
        ),
        migrations.AddField(
            model_name="property",
            name="suspended_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="property",
            name="suspended_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="suspended_properties",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.CreateModel(
            name="PlatformConfiguration",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("support_email", models.EmailField(blank=True, max_length=254)),
                ("default_currency", models.CharField(choices=[("PHP", "Philippine Peso"), ("USD", "US Dollar"), ("EUR", "Euro")], default="PHP", max_length=3)),
                ("default_lease_duration", models.CharField(choices=[("6", "6 months"), ("12", "12 months"), ("24", "24 months")], default="12", max_length=2)),
                ("default_maintenance_priority", models.CharField(choices=[("LOW", "Low"), ("NORMAL", "Normal"), ("URGENT", "Urgent")], default="NORMAL", max_length=10)),
                ("announcement_enabled", models.BooleanField(default=False)),
                ("announcement_message", models.CharField(blank=True, max_length=240)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="platform_configuration_updates", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
