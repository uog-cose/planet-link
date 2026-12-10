from django.db import migrations, models


def link_legacy_scratch_claims(apps, schema_editor):
    ScratchClaim = apps.get_model('core', 'ScratchClaim')
    RewardAssignment = apps.get_model('core', 'RewardAssignment')
    for claim in ScratchClaim.objects.filter(
        reward_assignment__isnull=True
    ).order_by('id').iterator():
        assignment = RewardAssignment.objects.filter(
            reward_id=claim.reward_id,
            target_profile_id=claim.profile_id,
            assigned_at__lte=claim.claimed_at,
        ).order_by('-assigned_at', '-id').first()

        if assignment is None:
            assignment = RewardAssignment.objects.filter(
                reward_id=claim.reward_id,
                target_group__members__id=claim.profile_id,
                assigned_at__lte=claim.claimed_at,
            ).order_by('-assigned_at', '-id').first()

        if assignment is not None:
            # Preserve an existing claim for this assignment/profile.
            # The unique constraint allows only one linked claim.
            already_claimed = ScratchClaim.objects.filter(
                reward_assignment_id=assignment.id,
                profile_id=claim.profile_id,
            ).exclude(pk=claim.pk).exists()

            if not already_claimed:
                claim.reward_assignment_id = assignment.id
                claim.save(update_fields=['reward_assignment'])

    # Before recipient-level inventory existed, one member's scratch could
    # reduce Reward.awards.remaining for every member of the same group. Give
    # each still-active assignment its own configured quantity during upgrade.
    for assignment in RewardAssignment.objects.filter(active=True).select_related('reward').iterator():
        source_awards = assignment.reward.awards if isinstance(assignment.reward.awards, list) else []
        inventory = []
        for source in source_awards:
            if not isinstance(source, dict):
                continue
            award = dict(source)
            try:
                quantity = max(0, int(award.get('quantity', 1) or 0))
            except (TypeError, ValueError):
                quantity = 1
            award['remaining'] = quantity
            inventory.append(award)
        assignment.awards_remaining = inventory
        assignment.save(update_fields=['awards_remaining'])


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0060_scratchclaim_reward_assignment_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='publicpointrequest',
            name='email',
            field=models.EmailField(default='', max_length=254),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='rewardassignment',
            name='awards_remaining',
            field=models.JSONField(blank=True, null=True, default=None),
        ),
        migrations.RunPython(link_legacy_scratch_claims, migrations.RunPython.noop),
    ]
