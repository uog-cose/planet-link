from django.db import migrations, models
import django.db.models.deletion


def backfill_request_programmes(apps, schema_editor):
    db = schema_editor.connection.alias
    for model_name in ('PointAwardRequest', 'PublicPointRequest'):
        Model = apps.get_model('core', model_name)
        for row in Model.objects.using(db).filter(programme_id__isnull=True).select_related('target').iterator():
            programme_id = row.target.programme_id
            if programme_id:
                Model.objects.using(db).filter(pk=row.pk).update(programme_id=programme_id)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [('core', '0056_programme_scoped_member_progress')]

    operations = [
        migrations.AddField(
            model_name='pointawardrequest', name='programme',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='point_award_requests', to='core.programme'),
        ),
        migrations.AddField(
            model_name='publicpointrequest', name='programme',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='public_point_requests', to='core.programme'),
        ),
        migrations.RunPython(backfill_request_programmes, noop_reverse),
    ]
