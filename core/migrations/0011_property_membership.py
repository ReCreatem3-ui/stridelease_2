from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0010_document"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PropertyMembership",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("role", models.CharField(choices=[("ADMIN", "Admin"), ("MANAGER", "Manager"), ("VIEWER", "Viewer")], default="VIEWER", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("invited_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="sent_property_invitations", to=settings.AUTH_USER_MODEL)),
                ("property", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="memberships", to="core.property")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="property_memberships", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["property__name", "user__username"]},
        ),
        migrations.AddConstraint(
            model_name="propertymembership",
            constraint=models.UniqueConstraint(fields=("property", "user"), name="unique_property_member"),
        ),
    ]
