from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="MaintenanceRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("issue", models.CharField(max_length=160)),
                ("priority", models.CharField(choices=[("URGENT", "Urgent"), ("NORMAL", "Normal"), ("LOW", "Low")], default="NORMAL", max_length=10)),
                ("details", models.TextField(blank=True)),
                ("status", models.CharField(choices=[("OPEN", "Open"), ("IN_PROGRESS", "In Progress"), ("DONE", "Done")], default="OPEN", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("unit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="maintenance_requests", to="core.unit")),
            ],
            options={"ordering": ["-created_at"]},
        ),
    ]
