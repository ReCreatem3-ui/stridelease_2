from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0008_user_preference"),
    ]

    operations = [
        migrations.AddField(
            model_name="userpreference",
            name="onboarding_completed",
            field=models.BooleanField(default=False),
        ),
    ]
