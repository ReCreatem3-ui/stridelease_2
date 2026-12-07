from decimal import Decimal
from django.db import migrations, models
from django.core.validators import MinValueValidator


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_maintenancerequest"),
    ]

    operations = [
        migrations.AddField(
            model_name="unit",
            name="monthly_rent",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0"),
                max_digits=12,
                validators=[MinValueValidator(Decimal("0"))],
            ),
        ),
    ]
