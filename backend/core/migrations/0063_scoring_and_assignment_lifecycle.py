from django.db import migrations, models
import django.db.models.deletion
import re
from datetime import timedelta


def backfill_drawing_attempts(apps, schema_editor):
    DrawingSubmission = apps.get_model('core', 'drawingsubmission')
    GameAssignment = apps.get_model('core', 'GameAssignment')
    GroupMembership = apps.get_model('core', 'GroupMembership')
    for row in DrawingSubmission.objects.all().iterator():
        match = re.search(r'Accuracy\s+(\d+)%', row.feedback or '')
        accuracy = max(0, min(100, int(match.group(1)))) if match else 0
        legacy_xp = int(row.score or 0)
        assignment = None
        if row.game_id:
            candidates = GameAssignment.objects.filter(
                game_id=row.game_id, assigned_at__lte=row.created_at,
            ).order_by('-assigned_at', '-id')
            for candidate in candidates:
                if candidate.target_profile_id == row.profile_id:
                    assignment = candidate
                    break
                if candidate.target_group_id:
                    membership_history = GroupMembership.objects.filter(
                        group_id=candidate.target_group_id, profile_id=row.profile_id,
                    )
                    if membership_history.exists():
                        was_member = membership_history.filter(
                            models.Q(joined_at__isnull=True) | models.Q(joined_at__lte=row.created_at)
                        ).filter(
                            models.Q(left_at__isnull=True) | models.Q(left_at__gte=row.created_at)
                        ).exists()
                    else:
                        was_member = candidate.target_group.members.filter(pk=row.profile_id).exists()
                    if was_member:
                        assignment = candidate
                        break
        row.accuracy = accuracy
        row.score = accuracy
        row.xp_awarded = legacy_xp
        if assignment:
            row.assignment_id = assignment.id
        row.save(update_fields=['accuracy', 'score', 'xp_awarded', 'assignment'])


def link_reward_children(apps, schema_editor):
    RewardAssignment = apps.get_model('core', 'RewardAssignment')
    GroupMembership = apps.get_model('core', 'GroupMembership')
    for child in RewardAssignment.objects.filter(
        target_profile__isnull=False, parent_assignment__isnull=True
    ).iterator():
        # Match a group assignment created immediately before its fan-out
        # recipient rows. Use membership history at assignment time, not only
        # current membership, so removed members are still linked and revoked.
        candidates = RewardAssignment.objects.filter(
            reward_id=child.reward_id,
            target_group__isnull=False,
            assigned_by_id=child.assigned_by_id,
            assigned_at__lte=child.assigned_at,
            assigned_at__gte=child.assigned_at - timedelta(minutes=2),
        ).order_by('-assigned_at', '-id')
        parent = None
        for candidate in candidates:
            membership_history = GroupMembership.objects.filter(
                group_id=candidate.target_group_id,
                profile_id=child.target_profile_id,
            )
            if membership_history.exists():
                was_member = membership_history.filter(
                    models.Q(joined_at__isnull=True) | models.Q(joined_at__lte=child.assigned_at)
                ).filter(
                    models.Q(left_at__isnull=True) | models.Q(left_at__gte=child.assigned_at)
                ).exists()
            else:
                was_member = candidate.target_group.members.filter(pk=child.target_profile_id).exists()
            if was_member:
                parent = candidate
                break
        if parent:
            child.parent_assignment_id = parent.id
            child.save(update_fields=['parent_assignment'])


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0062_refresh_token_activity_timestamp'),
    ]

    operations = [
        migrations.AddField(
            model_name='drawingsubmission',
            name='assignment',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='drawing_submissions', to='core.gameassignment'),
        ),
        migrations.AddField(
            model_name='drawingsubmission',
            name='accuracy',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='drawingsubmission',
            name='xp_awarded',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='rewardassignment',
            name='parent_assignment',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='recipient_assignments', to='core.rewardassignment'),
        ),
        migrations.RunPython(backfill_drawing_attempts, migrations.RunPython.noop),
        migrations.RunPython(link_reward_children, migrations.RunPython.noop),
    ]
