from django.db import migrations, models
from django.db.models import F


def backfill_activity_timestamps(apps, schema_editor):
    RefreshToken = apps.get_model('core', 'RefreshToken')
    tokens = RefreshToken.objects.using(schema_editor.connection.alias)
    tokens.filter(
        last_activity_at__isnull=True,
        last_used_at__isnull=False,
    ).update(last_activity_at=F('last_used_at'))
    tokens.filter(last_activity_at__isnull=True).update(
        last_activity_at=F('created_at'),
    )


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0061_publicpoint_email_and_assignment_awards'),
    ]

    operations = [
        migrations.AddField(
            model_name='refreshtoken',
            name='last_activity_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(backfill_activity_timestamps, migrations.RunPython.noop),
    ]
