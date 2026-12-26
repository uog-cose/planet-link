from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0064_scrub_reviewed_public_point_emails"),
    ]

    operations = [
        migrations.AddField(
            model_name="gameassignment",
            name="completed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
