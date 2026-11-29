from django.db import migrations, models
import django.db.models.deletion


def backfill_badge_programmes(apps, schema_editor):
    Badge = apps.get_model('core', 'Badge')
    db = schema_editor.connection.alias
    for badge in Badge.objects.using(db).filter(programme_id__isnull=True).iterator():
        # Milestone badges have historically used "<programme id>:<tier>" names.
        prefix, separator, _tier = str(badge.name or '').partition(':')
        if separator and prefix.isdigit():
            Badge.objects.using(db).filter(pk=badge.pk).update(programme_id=int(prefix))


class Migration(migrations.Migration):
    dependencies = [('core', '0057_programme_scoped_point_requests')]

    operations = [
        migrations.AddField(
            model_name='badge',
            name='programme',
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                related_name='badges', to='core.programme',
            ),
        ),
        migrations.RunPython(backfill_badge_programmes, migrations.RunPython.noop),
    ]
