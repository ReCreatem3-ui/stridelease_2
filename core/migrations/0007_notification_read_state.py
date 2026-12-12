from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0006_maintenance_history_attachments"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="NotificationReadState",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("notification_key", models.CharField(max_length=80)),
                ("read_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="notification_read_states", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-read_at"]},
        ),
        migrations.AddConstraint(
            model_name="notificationreadstate",
            constraint=models.UniqueConstraint(fields=("user", "notification_key"), name="unique_user_notification_read"),
        ),
    ]
