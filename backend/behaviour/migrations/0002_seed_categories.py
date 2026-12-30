from django.db import migrations


SEED_CATEGORIES = [
    (1, "low_level_disruption", "Low-level disruption"),
    (1, "phone_distraction", "Phone distraction"),
    (1, "minor_behaviour", "Minor bad behaviour"),
    (2, "verbal_aggression", "Verbal aggression"),
    (2, "equipment_damage", "Minor equipment damage"),
    (2, "other_major", "Other major in-session incident"),
    (3, "vandalism", "Vandalism"),
    (3, "community_disturbance", "Community or school disturbance"),
    (3, "antisocial_offsite", "Off-site anti-social behaviour"),
    (3, "other_community", "Other community incident"),
    (4, "police_contact", "Police involvement"),
    (4, "caution", "Caution"),
    (4, "arrest", "Arrest"),
    (4, "court", "Court appearance"),
]


def seed_categories(apps, schema_editor):
    Category = apps.get_model("behaviour", "IncidentCategory")
    for level, code, label in SEED_CATEGORIES:
        Category.objects.get_or_create(
            level=level,
            code=code,
            defaults={"label": label, "active": True},
        )


def remove_categories(apps, schema_editor):
    Category = apps.get_model("behaviour", "IncidentCategory")
    for level, code, _ in SEED_CATEGORIES:
        Category.objects.filter(level=level, code=code).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("behaviour", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_categories, remove_categories),
    ]
