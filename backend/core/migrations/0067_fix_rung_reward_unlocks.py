"""Repair rung reward unlocks created by the old prize-snapshot behaviour.

Rung rewards now unlock the configured catalog reward itself (a scratch card in
the young person's reward vault) instead of snapshotting one internal prize as
a pending approval. Any pending grant created by the old path is removed and a
claimable reward assignment is ensured for already-unlocked rungs.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    LevelRungUnlock = apps.get_model('core', 'LevelRungUnlock')
    LevelAwardGrant = apps.get_model('core', 'LevelAwardGrant')
    Reward = apps.get_model('core', 'Reward')
    RewardAssignment = apps.get_model('core', 'RewardAssignment')
    ScratchClaim = apps.get_model('core', 'ScratchClaim')

    unlocks = LevelRungUnlock.objects.select_related('rung', 'profile', 'group').filter(
        profile__isnull=False,
    )
    for unlock in unlocks:
        rung = unlock.rung
        if not rung.reward_id or not unlock.profile_id:
            continue
        reward = Reward.objects.filter(pk=rung.reward_id, active=True).first()
        if not reward:
            continue
        grants = LevelAwardGrant.objects.filter(
            rung_id=rung.id, profile_id=unlock.profile_id,
        )
        if grants.filter(status__in=['credited', 'approved', 'fulfilled']).exists():
            continue
        grants.filter(status='pending').delete()

        existing = list(RewardAssignment.objects.filter(
            reward_id=reward.id,
            target_profile_id=unlock.profile_id,
            active=True,
        ))
        unclaimed = None
        for assignment in existing:
            if not ScratchClaim.objects.filter(
                reward_assignment_id=assignment.id,
                profile_id=unlock.profile_id,
            ).exists():
                unclaimed = assignment
                break
        if unclaimed is not None:
            continue
        if existing:
            RewardAssignment.objects.filter(
                id__in=[assignment.id for assignment in existing],
            ).update(active=False)

        inventory = []
        source = reward.awards if isinstance(reward.awards, list) else []
        for item in source:
            if not isinstance(item, dict):
                continue
            entry = dict(item)
            try:
                quantity = max(1, int(str(item.get('quantity', 1)).strip() or '1'))
            except (TypeError, ValueError):
                quantity = 1
            remaining = entry.get('remaining')
            if remaining is None:
                remaining = quantity
            entry['quantity'] = quantity
            entry['remaining'] = remaining
            inventory.append(entry)
        assigned_by_id = rung.created_by_id or getattr(unlock.profile, 'user_id', None)
        if not assigned_by_id:
            continue
        RewardAssignment.objects.create(
            reward_id=reward.id,
            target_profile_id=unlock.profile_id,
            assigned_by_id=assigned_by_id,
            awards_remaining=inventory,
            active=True,
        )


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0066_level_rungs_and_awards'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
