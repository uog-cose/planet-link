from django.db import migrations
import re


EMAIL_IN_PARENS = re.compile(r"\s*\([^()\s@]+@[^()\s@]+\.[^()\s@]+\)")
EMAIL_TOKEN = re.compile(r"\s*<?[^\s()<>@]+@[^\s()<>@]+\.[^\s()<>@]+>?")


def scrub_reviewed_public_point_emails(apps, schema_editor):
    PublicPointRequest = apps.get_model("core", "PublicPointRequest")
    Notification = apps.get_model("core", "Notification")
    PublicPointRequest.objects.exclude(status="pending").exclude(email="").update(email="")
    for note in Notification.objects.filter(title="New public points feedback").iterator():
        cleaned = EMAIL_IN_PARENS.sub("", note.body or "")
        cleaned = EMAIL_TOKEN.sub("", cleaned)
        cleaned = " ".join(cleaned.split())[:300]
        if cleaned != note.body:
            note.body = cleaned
            note.save(update_fields=["body"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0063_scoring_and_assignment_lifecycle"),
    ]

    operations = [
        migrations.RunPython(scrub_reviewed_public_point_emails, migrations.RunPython.noop),
    ]
