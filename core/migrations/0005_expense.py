from django.db import migrations, models
import django.db.models.deletion
import django.core.validators
from decimal import Decimal


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_merge_portfolio_branches"),
    ]

    operations = [
        migrations.CreateModel(
            name="Expense",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("category", models.CharField(choices=[("MAINTENANCE", "Maintenance"), ("UTILITIES", "Utilities"), ("TAXES", "Taxes"), ("INSURANCE", "Insurance"), ("CLEANING", "Cleaning"), ("OTHER", "Other")], default="OTHER", max_length=16)),
                ("expense_date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=12, validators=[django.core.validators.MinValueValidator(Decimal("0.01"))])),
                ("notes", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="expenses", to="core.property")),
                ("unit", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="expenses", to="core.unit")),
            ],
            options={"ordering": ["-expense_date", "-created_at"]},
        ),
    ]
