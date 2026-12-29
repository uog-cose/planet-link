"""Configured progression rungs, reward unlocks and award approval helpers.

A rung is a checkpoint between milestones on either the programme's individual
track (``group`` is null) or one group's collective track. Unlocks are
permanent/idempotent records. A rung's optional catalog reward is assigned to
the young person's reward vault to scratch, matching milestone reward unlocks;
legacy level-award grants retain their approval helpers below.
"""
import secrets

from django.db import models, transaction
from django.utils import timezone

from .models import (
    AuditLog, Group, LevelAwardGrant, LevelRung, LevelRungUnlock,
    ProgrammeMemberProgress, ProgrammeMembership, Reward, RewardAssignment,
    ScratchClaim,
)

AWARD_TYPES = {'xp', 'physical', 'voucher', 'qr', 'text', 'other'}
NON_XP_TYPES = AWARD_TYPES - {'xp'}
MAX_RUNGS_PER_TRACK = 50
MAX_RUNG_BONUS_XP = 100000
MAX_RUNG_XP = 100000000
VISIBLE_GRANT_STATUSES = {'approved', 'fulfilled'}


def _int(value, default=None):
    if value in (None, ''):
        return default
    if isinstance(value, bool):
        raise ValueError('boolean is not an integer')
    return int(value)


def _active_group_members(group, programme):
    """The active youth members a group rung unlocks for, at this moment."""
    legacy_memberships = ProgrammeMembership.objects.filter(user_id=models.OuterRef('user_id'))
    return group.members.filter(role='youth', user__is_active=True).filter(
        models.Q(
            user__programme_memberships__programme=programme,
            user__programme_memberships__status='active',
        ) |
        (models.Q(programme=programme) & ~models.Exists(legacy_memberships))
    ).distinct().order_by('id')


def _normalise_award(item):
    if not isinstance(item, dict) or not item.get('available', True):
        return None
    raw_type = str(item.get('type') or '').strip().lower()
    if not raw_type:
        raw_type = 'xp' if item.get('xp') not in (None, '') else 'other'
    award_type = raw_type
    if award_type not in AWARD_TYPES:
        award_type = 'other'
    name = str(item.get('name') or '').strip()[:120]
    if award_type == 'xp':
        try:
            amount = int(str(item.get('xp', item.get('value', 0)) or '0').strip() or '0')
        except (TypeError, ValueError):
            return None
        if amount <= 0:
            return None
        name = name or 'XP points'
        value = ''
        try:
            quantity = max(1, int(str(item.get('quantity', 1)).strip() or '1'))
        except (TypeError, ValueError):
            quantity = 1
        return {
            'name': name, 'type': award_type, 'value': value,
            'amount': amount, 'quantity': quantity,
            'weight': _award_weight(item),
        }
    if not name:
        return None
    value = str(item.get('value', '')).strip()[:500]
    try:
        quantity = max(1, int(str(item.get('quantity', 1)).strip() or '1'))
    except (TypeError, ValueError):
        quantity = 1
    return {
        'name': name, 'type': award_type, 'value': value,
        'amount': 0, 'quantity': quantity,
        'weight': _award_weight(item),
    }


def _award_weight(item):
    try:
        return max(1, int(str(item.get('weightage', item.get('weight', 1))).strip() or '1'))
    except (TypeError, ValueError):
        return 1


def select_rung_award(reward):
    """Snapshot one catalog award for a rung recipient.

    A rung references a reward from the programme's reward catalog. If the
    catalog item offers multiple weighted prizes (like a scratch card), one is
    selected for each recipient; a single-prize card is deterministic. Rewards
    with no usable prizes fall back to ``fallback_xp`` when configured.
    """
    if not reward:
        return None
    candidates = [award for award in (
        _normalise_award(item)
        for item in (reward.awards if isinstance(reward.awards, list) else [])
    ) if award]
    if candidates:
        total = sum(candidate['weight'] for candidate in candidates)
        pick = secrets.randbelow(max(1, total)) + 1
        running = 0
        for candidate in candidates:
            running += candidate['weight']
            if pick <= running:
                return candidate
        return candidates[-1]
    try:
        fallback = max(0, int(reward.fallback_xp or 0))
    except (TypeError, ValueError):
        fallback = 0
    if fallback > 0:
        return {
            'name': 'XP points', 'type': 'xp', 'value': '',
            'amount': fallback, 'quantity': 1, 'weight': 1,
        }
    return None


def rung_payload(rung, unlock=None):
    reward = rung.reward if rung.reward_id else None
    data = {
        'id': rung.id,
        'name': rung.name,
        'xp': int(rung.xp or 0),
        'bonusXp': int(rung.bonus_xp or 0),
        'rewardId': rung.reward_id,
        'rewardName': reward.name if reward else '',
        'active': bool(rung.active),
        'groupId': rung.group_id,
        'unlocked': unlock is not None,
        'unlockedAt': unlock.unlocked_at.isoformat() if unlock and unlock.unlocked_at else None,
    }
    if rung.created_at:
        data['createdAt'] = rung.created_at.isoformat()
    if rung.updated_at:
        data['updatedAt'] = rung.updated_at.isoformat()
    return data


def _grant_base_payload(grant):
    return {
        'id': grant.id,
        'rungId': grant.rung_id,
        'rungName': grant.rung.name if grant.rung_id else '',
        'rewardId': grant.reward_id,
        'rewardName': grant.reward_name,
        'awardName': grant.award_name,
        'awardType': grant.award_type,
        'amount': int(grant.amount or 0),
        'quantity': int(grant.quantity or 1),
        'status': grant.status,
        'rejectionReason': grant.rejection_reason or '',
        'createdAt': grant.created_at.isoformat() if grant.created_at else None,
        'reviewedAt': grant.reviewed_at.isoformat() if grant.reviewed_at else None,
        'fulfilledAt': grant.fulfilled_at.isoformat() if grant.fulfilled_at else None,
    }


def youth_grant_payload(grant):
    """Serialise a grant without ever exposing an unapproved secret value."""
    data = _grant_base_payload(grant)
    reveal_prize = (
        grant.status in VISIBLE_GRANT_STATUSES
        or (grant.award_type == 'xp' and grant.status == 'credited')
    )
    if not reveal_prize:
        data['awardName'] = (
            'Pending prize' if grant.status == 'pending' else 'Prize unavailable'
        )
        data.pop('awardType', None)
        data.pop('amount', None)
        data.pop('quantity', None)
        data.pop('awardValue', None)
        data['hidden'] = True
        return data
    if grant.award_type in NON_XP_TYPES and grant.award_value:
        data['awardValue'] = grant.award_value
    return data


def staff_grant_payload(grant):
    """Reviewer payload; includes the stored value so staff can approve it."""
    data = _grant_base_payload(grant)
    data.update({
        'profileId': grant.profile_id,
        'gamertag': grant.profile.gamertag if grant.profile_id else '',
        'programmeId': grant.programme_id,
        'awardValue': grant.award_value or '',
        'reviewedBy': grant.reviewed_by.username if grant.reviewed_by_id else None,
        'fulfilledBy': grant.fulfilled_by.username if grant.fulfilled_by_id else None,
    })
    return data


def _notify_rung_unlock(profile, rung, reward=None, *, group=None, notify=True):
    if not notify:
        return
    from .services import create_notification
    title = f'{rung.name} unlocked!'
    parts = []
    if rung.bonus_xp:
        parts.append(f'Bonus +{int(rung.bonus_xp):,} XP')
    if reward is not None:
        parts.append(f'{reward.name} is now available in Rewards')
    if not parts:
        parts.append(f'You reached {int(rung.xp or 0):,} XP')
    body = '. '.join(parts) + '.'
    if group is not None:
        body = f'{group.name}: {body}'
    create_notification(
        profile=profile, title=title[:120], body=body[:300],
        kind='achievement', url='/rewards' if reward is not None else '/',
    )


def _unlock_rung_reward(rung, profile, *, actor=None):
    """Assign the rung's scratch-card reward to one young person.

    Rung rewards unlock the configured catalog reward itself (like milestone
    rewards) so the scratch card appears in the reward vault. The card's
    internal prize inventory is never snapshotted or exposed at unlock time:
    the prize is only selected when the young person scratches the card, and
    non-XP prizes then enter the existing pending fulfilment/approval flow.
    """
    reward = rung.reward if rung.reward_id else None
    if reward is None or not reward.active:
        return None
    from .services import fresh_reward_inventory
    with transaction.atomic():
        existing = list(
            RewardAssignment.objects.select_for_update()
            .filter(reward=reward, target_profile=profile, active=True)
            .order_by('-assigned_at', '-pk')
        )
        for assignment in existing:
            if not ScratchClaim.objects.filter(
                reward_assignment=assignment, profile=profile,
            ).exists():
                return reward
        if existing:
            RewardAssignment.objects.filter(
                pk__in=[assignment.pk for assignment in existing],
            ).update(active=False)
        RewardAssignment.objects.create(
            reward=reward,
            target_profile=profile,
            assigned_by=actor or profile.user,
            awards_remaining=fresh_reward_inventory(reward),
            active=True,
        )
    return reward


def evaluate_individual_rungs(profile, programme, *, actor=None, notify=True, progress=None):
    """Unlock every eligible individual rung and cascade any bonus XP."""
    for _ in range(MAX_RUNGS_PER_TRACK + 10):
        if progress is not None:
            current = ProgrammeMemberProgress.objects.select_for_update(nowait=True).filter(
                pk=progress.pk,
            ).values('lifetime_xp').first()
            xp = int(current['lifetime_xp']) if current else 0
        else:
            current = ProgrammeMemberProgress.objects.select_for_update(nowait=True).filter(
                profile=profile, programme=programme,
            ).values('lifetime_xp').first()
            xp = int(current['lifetime_xp']) if current else 0
        eligible = list(
            LevelRung.objects.select_related('reward').filter(
                programme=programme, group__isnull=True, active=True, xp__lte=xp,
            ).exclude(unlocks__profile=profile).order_by('xp', 'id')
        )
        if not eligible:
            break
        made_progress = False
        for rung in eligible:
            unlock, created = LevelRungUnlock.objects.get_or_create(
                rung=rung, profile=profile,
            )
            if not created:
                continue
            made_progress = True
            if rung.bonus_xp:
                from .services import award_xp
                award_xp(
                    target=profile, actor=actor or profile.user,
                    amount=int(rung.bonus_xp), source='level-rung-bonus',
                    reason=f'Rung bonus: {rung.name}', notify=notify,
                    programme=programme, evaluate_rungs=False,
                )
            reward = _unlock_rung_reward(rung, profile, actor=actor)
            _notify_rung_unlock(profile, rung, reward, notify=notify)
        if not made_progress:
            break
    return profile


def evaluate_group_rungs(group, programme=None, *, actor=None, notify=True):
    """Unlock eligible group rungs and grant each current active member."""
    programme = programme or group.programme
    for _ in range(MAX_RUNGS_PER_TRACK + 10):
        locked = Group.objects.select_for_update(nowait=True).select_related('programme').filter(pk=group.pk).first()
        if not locked:
            break
        group_xp = int(locked.xp or 0)
        eligible = list(
            LevelRung.objects.select_related('reward').filter(
                programme=programme, group=locked, active=True, xp__lte=group_xp,
            ).exclude(unlocks__group=locked).order_by('xp', 'id')
        )
        if not eligible:
            break
        made_progress = False
        for rung in eligible:
            unlock, created = LevelRungUnlock.objects.get_or_create(
                rung=rung, group=locked,
            )
            if not created:
                continue
            made_progress = True
            # Snapshot active members at the moment of unlock. Joining later
            # never backfills an already unlocked group rung.
            recipients = list(_active_group_members(locked, programme))
            if rung.bonus_xp:
                locked.xp = max(0, int(locked.xp or 0) + int(rung.bonus_xp))
                locked.historical_xp = int(locked.historical_xp or 0) + int(rung.bonus_xp)
                locked.save(update_fields=['xp', 'historical_xp'])
            for member in recipients:
                reward = _unlock_rung_reward(rung, member, actor=actor)
                _notify_rung_unlock(
                    member, rung, reward, group=locked, notify=notify,
                )
        if not made_progress:
            break
    return group


def evaluate_level_rungs(profile, programme, *, actor=None, notify=True):
    """Evaluate individual and all group tracks for one profile's programme."""
    with transaction.atomic():
        # Serialize with award_xp/reassignment. The profile row is already
        # locked when called from award_xp; re-locking it in the same
        # transaction is safe and also protects direct/reconcile calls.
        from .models import Profile
        profile = Profile.objects.select_for_update(of=('self',), nowait=True).select_related('programme', 'user').get(pk=profile.pk)
        progress = ProgrammeMemberProgress.objects.select_for_update(nowait=True).filter(
            profile=profile, programme=programme,
        ).first()
        if progress is not None:
            evaluate_individual_rungs(
                profile, programme, actor=actor, notify=notify, progress=progress,
            )
        group_ids = list(
            profile.groups.filter(programme=programme).order_by('id').values_list('id', flat=True)
        )
        for group_id in group_ids:
            group = Group.objects.filter(pk=group_id).first()
            if group is not None:
                evaluate_group_rungs(group, programme, actor=actor, notify=notify)
    return profile


def backfill_rung(rung, *, actor=None, notify=True):
    """Evaluate a newly activated/updated rung against current ledgers."""
    if not rung or not rung.active:
        return 0
    count = 0
    if rung.group_id:
        group = Group.objects.select_related('programme').filter(pk=rung.group_id).first()
        if group:
            before = LevelRungUnlock.objects.filter(rung=rung, group=group).exists()
            evaluate_group_rungs(group, rung.programme, actor=actor, notify=notify)
            if not before and LevelRungUnlock.objects.filter(rung=rung, group=group).exists():
                count += 1
        return count
    candidate_ids = ProgrammeMemberProgress.objects.filter(
        programme=rung.programme, lifetime_xp__gte=rung.xp,
    ).values_list('profile_id', flat=True)
    from .models import Profile
    profiles = Profile.objects.filter(
        id__in=candidate_ids, role='youth', user__is_active=True,
    ).select_related('user', 'programme')
    for profile in profiles:
        existed = LevelRungUnlock.objects.filter(rung=rung, profile=profile).exists()
        evaluate_level_rungs(profile, rung.programme, actor=actor, notify=notify)
        if not existed and LevelRungUnlock.objects.filter(rung=rung, profile=profile).exists():
            count += 1
    return count


def validate_rung_fields(programme, group, data, *, instance=None):
    """Return (cleaned, error) for create/update payloads."""
    name = str(data.get('name', instance.name if instance else '')).strip()
    if not name:
        return None, 'Rung name is required'
    if len(name) > 120:
        return None, 'Rung name must be 120 characters or fewer'
    try:
        xp = _int(data.get('xp', instance.xp if instance else None))
    except (TypeError, ValueError):
        return None, 'Rung XP must be a whole number'
    if xp is None or xp < 1 or xp > MAX_RUNG_XP:
        return None, f'Rung XP must be between 1 and {MAX_RUNG_XP:,}'
    raw_bonus = data.get('bonusXp', data.get('bonus_xp', instance.bonus_xp if instance else 0))
    try:
        bonus_xp = _int(raw_bonus, 0)
    except (TypeError, ValueError):
        return None, 'Rung bonus XP must be a whole number'
    if bonus_xp < 0 or bonus_xp > MAX_RUNG_BONUS_XP:
        return None, f'Rung bonus XP must be between 0 and {MAX_RUNG_BONUS_XP:,}'
    reward_id = data.get('rewardId', data.get('reward_id', instance.reward_id if instance else None))
    if reward_id in (None, ''):
        reward_id = None
    else:
        try:
            reward_id = _int(reward_id)
        except (TypeError, ValueError):
            return None, 'Choose a valid reward'
        if not Reward.objects.filter(
            pk=reward_id, programme=programme, active=True,
        ).exists():
            return None, 'Reward must be an active reward in this programme'
    active = data.get('active', instance.active if instance else True)
    if not isinstance(active, bool):
        return None, 'Active must be true or false'

    # Thresholds may never coincide with a milestone on the same track.
    if group is None:
        milestones = programme.milestones if isinstance(programme.milestones, list) else []
        milestone_xps = set()
        for milestone in milestones:
            if isinstance(milestone, dict):
                try:
                    value = _int(milestone.get('xp', 0), 0)
                except (TypeError, ValueError):
                    value = 0
                if value > 0:
                    milestone_xps.add(value)
    else:
        tiers = group.tier_targets if isinstance(group.tier_targets, list) else []
        milestone_xps = set()
        for tier in tiers:
            if isinstance(tier, dict):
                try:
                    value = _int(tier.get('xp', 0), 0)
                except (TypeError, ValueError):
                    value = 0
                if value > 0:
                    milestone_xps.add(value)
    duplicate_qs = LevelRung.objects.filter(programme=programme, group=group, xp=xp)
    if instance is not None:
        duplicate_qs = duplicate_qs.exclude(pk=instance.pk)
    if duplicate_qs.exists():
        return None, 'A rung already exists at this XP threshold on this track'

    active_qs = LevelRung.objects.filter(programme=programme, group=group, active=True)
    if instance is not None:
        active_qs = active_qs.exclude(pk=instance.pk)
    if active and active_qs.count() >= MAX_RUNGS_PER_TRACK:
        return None, f'A track can have at most {MAX_RUNGS_PER_TRACK} active rungs'
    return {
        'name': name, 'xp': xp, 'bonus_xp': bonus_xp,
        'reward_id': reward_id, 'active': active,
    }, None


def approve_level_award(grant, actor):
    """Approve a pending grant. No secret value enters the notification."""
    if grant.status != 'pending':
        raise ValueError('Only pending awards can be approved')
    grant.status = 'approved'
    grant.reviewed_by = actor
    grant.reviewed_at = timezone.now()
    grant.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'updated_at'])
    from .services import create_notification
    create_notification(
        profile=grant.profile, title='Level rung award approved',
        body=f'{grant.award_name} is ready to view in Rewards.',
        kind='reward', url='/rewards',
    )
    AuditLog.objects.create(
        actor=actor, action='level_award_approved', target=str(grant.id),
        detail={'grantId': grant.id, 'profileId': grant.profile_id,
                'rungId': grant.rung_id, 'awardType': grant.award_type},
    )
    return grant


def reject_level_award(grant, actor, reason):
    if grant.status != 'pending':
        raise ValueError('Only pending awards can be rejected')
    reason = str(reason or '').strip()[:500]
    if not reason:
        raise ValueError('Add a reason when rejecting an award')
    grant.status = 'rejected'
    grant.reviewed_by = actor
    grant.reviewed_at = timezone.now()
    grant.rejection_reason = reason
    grant.save(update_fields=[
        'status', 'reviewed_by', 'reviewed_at', 'rejection_reason', 'updated_at',
    ])
    from .services import create_notification
    create_notification(
        profile=grant.profile, title='Level rung award declined',
        body=f'{grant.award_name} was declined. Reason: {reason}',
        kind='reward', url='/rewards',
    )
    AuditLog.objects.create(
        actor=actor, action='level_award_rejected', target=str(grant.id),
        detail={'grantId': grant.id, 'profileId': grant.profile_id,
                'rungId': grant.rung_id, 'reason': reason},
    )
    return grant


def fulfill_level_award(grant, actor):
    if grant.status != 'approved':
        raise ValueError('Only approved awards can be marked fulfilled')
    grant.status = 'fulfilled'
    grant.fulfilled_by = actor
    grant.fulfilled_at = timezone.now()
    grant.save(update_fields=['status', 'fulfilled_by', 'fulfilled_at', 'updated_at'])
    AuditLog.objects.create(
        actor=actor, action='level_award_fulfilled', target=str(grant.id),
        detail={'grantId': grant.id, 'profileId': grant.profile_id,
                'rungId': grant.rung_id, 'awardType': grant.award_type},
    )
    return grant


def redeem_level_award(grant, actor):
    """Owner redemption for an approved QR/text award."""
    if grant.profile_id != actor.id:
        raise PermissionError('This award belongs to another young person')
    if grant.status != 'approved':
        raise ValueError('Only approved awards can be redeemed')
    if grant.award_type not in {'qr', 'text'}:
        raise ValueError('Only QR-code and text awards can be redeemed here')
    grant.status = 'fulfilled'
    grant.fulfilled_by = actor.user
    grant.fulfilled_at = timezone.now()
    grant.save(update_fields=['status', 'fulfilled_by', 'fulfilled_at', 'updated_at'])
    AuditLog.objects.create(
        actor=actor.user, action='level_award_redeemed', target=str(grant.id),
        detail={'grantId': grant.id, 'profileId': grant.profile_id,
                'rungId': grant.rung_id, 'awardType': grant.award_type},
    )
    return grant
