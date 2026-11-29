from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def backfill_programme_scoped_data(apps, schema_editor):
    db = schema_editor.connection.alias
    Profile = apps.get_model('core', 'Profile')
    ProgrammeMembership = apps.get_model('core', 'ProgrammeMembership')
    ProgrammeMemberProgress = apps.get_model('core', 'ProgrammeMemberProgress')
    Attendance = apps.get_model('core', 'Attendance')

    # Ensure legacy single-programme assignments are represented as memberships.
    for profile in Profile.objects.using(db).exclude(programme_id__isnull=True).iterator():
        ProgrammeMembership.objects.using(db).get_or_create(
            user_id=profile.user_id,
            programme_id=profile.programme_id,
            defaults={'status': 'active'},
        )
        if profile.role == 'youth':
            ProgrammeMemberProgress.objects.using(db).get_or_create(
                profile_id=profile.pk,
                programme_id=profile.programme_id,
                defaults={
                    'current_xp': profile.current_xp,
                    'lifetime_xp': profile.lifetime_xp,
                    'group_xp': profile.group_xp,
                    'level': profile.level,
                    'streak': profile.streak,
                    'attendance_days': profile.attendance_days,
                },
            )

    # Attendance records inherit their programme from the QR session.
    for attendance in Attendance.objects.using(db).select_related('session').filter(programme_id__isnull=True).iterator():
        Attendance.objects.using(db).filter(pk=attendance.pk).update(
            programme_id=attendance.session.programme_id,
        )


def noop_reverse(apps, schema_editor):
    # This migration adds a more precise representation; reversing the schema
    # must not attempt to merge programme-specific progress into Profile.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0055_attendance_schedule_history'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='programmemembership', name='status',
            field=models.CharField(choices=[('active', 'Active'), ('archived', 'Archived')], default='active', max_length=12),
        ),
        migrations.AddField(
            model_name='programmemembership', name='archived_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='programmemembership', name='assigned_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='programme_memberships_assigned', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='programmemembership', name='changed_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='programme_memberships_changed', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='programmemembership', name='reason',
            field=models.CharField(blank=True, max_length=240),
        ),
        migrations.AddField(
            model_name='programmemembership', name='updated_at',
            field=models.DateTimeField(auto_now=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AddIndex(
            model_name='programmemembership',
            index=models.Index(fields=['programme', 'status'], name='core_pm_prog_status_idx'),
        ),
        migrations.CreateModel(
            name='ProgrammeMemberProgress',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('current_xp', models.IntegerField(default=0)),
                ('lifetime_xp', models.IntegerField(default=0)),
                ('group_xp', models.IntegerField(default=0)),
                ('level', models.PositiveIntegerField(default=1)),
                ('streak', models.PositiveIntegerField(default=0)),
                ('attendance_days', models.JSONField(blank=True, default=None, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='programme_progress', to='core.profile')),
                ('programme', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='member_progress', to='core.programme')),
            ],
        ),
        migrations.AddConstraint(
            model_name='programmememberprogress',
            constraint=models.UniqueConstraint(fields=('profile', 'programme'), name='unique_profile_programme_progress'),
        ),
        migrations.AddIndex(
            model_name='programmememberprogress',
            index=models.Index(fields=['programme', 'current_xp'], name='core_pmp_prog_xp_idx'),
        ),
        migrations.AddIndex(
            model_name='programmememberprogress',
            index=models.Index(fields=['profile', 'programme'], name='core_pmp_profile_prog_idx'),
        ),
        migrations.AddField(
            model_name='attendance', name='programme',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='attendance_records', to='core.programme'),
        ),
        migrations.RunPython(backfill_programme_scoped_data, noop_reverse),
        migrations.RemoveConstraint(
            model_name='attendance', name='unique_daily_attendance',
        ),
        migrations.AlterField(
            model_name='attendance', name='programme',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='attendance_records', to='core.programme'),
        ),
        migrations.AddConstraint(
            model_name='attendance',
            constraint=models.UniqueConstraint(fields=('participant', 'programme', 'attendance_date'), name='unique_daily_attendance_per_programme'),
        ),
        migrations.RemoveConstraint(
            model_name='dailylogin', name='unique_profile_daily_login',
        ),
        migrations.AddConstraint(
            model_name='dailylogin',
            constraint=models.UniqueConstraint(fields=('profile', 'programme', 'local_date'), name='unique_profile_programme_daily_login'),
        ),
    ]
