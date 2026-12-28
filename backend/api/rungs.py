"""Shared rung configuration, award approval and youth redemption APIs."""
from django.db import IntegrityError, transaction
from django.views.decorators.http import require_http_methods

from .common import *
from core.progression import (
    MAX_RUNGS_PER_TRACK, approve_level_award, backfill_rung, evaluate_group_rungs,
    fulfill_level_award, redeem_level_award as redeem_level_award_service, reject_level_award, rung_payload,
    staff_grant_payload, validate_rung_fields, youth_grant_payload,
)


def _rung_programme(request, actor, source):
    """Resolve the scoped programme for a rung/award request."""
    raw = source.get('programmeId') if hasattr(source, 'get') else None
    if raw not in (None, ''):
        try:
            requested = Programme.objects.get(pk=int(raw), active=True)
        except (TypeError, ValueError, Programme.DoesNotExist):
            return None, 'Programme not found'
        if actor.role == 'admin':
            if not user_can_access_programme(request.user, requested):
                return None, 'Programme access denied'
        else:
            active = active_programme_for(actor)
            if not active or requested.id != active.id:
                return None, 'Programme access denied'
        return requested, None
    programme = active_programme_for(actor)
    if not programme:
        return None, 'No active programme'
    return programme, None


def _group_from_body(programme, body):
    raw = body.get('groupId')
    if raw in (None, '', 'individual', 'none', 'null'):
        return None, None
    try:
        group_id = safe_int(raw, minimum=1)
    except ValueError:
        return None, 'Invalid group'
    group = Group.objects.filter(pk=group_id, programme=programme).first()
    if not group:
        return None, 'Group not found in this programme'
    return group, None


def _rung_access_error(actor, rung):
    if rung.group_id is None and actor.role != 'admin':
        return 'Only administrators can configure individual rungs'
    if actor.role == 'worker':
        programme = active_programme_for(actor)
        if not programme or rung.programme_id != programme.id or rung.group_id is None:
            return 'Group rung is outside your active programme'
    elif actor.role == 'admin' and not user_can_access_programme(actor.user, rung.programme):
        return 'Programme access denied'
    return None


@require_http_methods(['GET', 'POST'])
def level_rungs(request):
    actor = require_role(request, ['worker', 'admin'])
    if not actor:
        return ok({'detail': 'Forbidden'}, 403)
    body = parse_json(request) if request.method == 'POST' else None
    if request.method == 'POST' and body is None:
        return ok({'detail': 'Invalid JSON'}, 400)
    programme, error = _rung_programme(request, actor, body if body is not None else request.GET)
    if error:
        return ok({'detail': error}, 403 if 'access' in error.lower() else 400)
    if request.method == 'GET':
        qs = LevelRung.objects.filter(programme=programme).select_related('reward', 'group')
        if actor.role == 'worker':
            qs = qs.filter(group__isnull=False)
        raw_group = request.GET.get('groupId')
        if raw_group in ('individual', 'none', 'null'):
            if actor.role != 'admin':
                return ok({'detail': 'Only administrators can view individual rungs'}, 403)
            qs = qs.filter(group__isnull=True)
        elif raw_group not in (None, ''):
            try:
                group_id = safe_int(raw_group, minimum=1)
            except ValueError:
                return ok({'detail': 'Invalid group'}, 400)
            group = Group.objects.filter(pk=group_id, programme=programme).first()
            if not group:
                return ok({'detail': 'Group not found in this programme'}, 404)
            qs = qs.filter(group=group)
        items = [rung_payload(rung) for rung in qs.order_by('group_id', 'xp', 'id')[:200]]
        return ok({'items': items, 'maxActive': MAX_RUNGS_PER_TRACK, 'programmeId': programme.id})

    group, error = _group_from_body(programme, body)
    if error:
        return ok({'detail': error}, 400 if 'Invalid' in error else 404)
    if group is None and actor.role != 'admin':
        return ok({'detail': 'Only administrators can configure individual rungs'}, 403)
    cleaned, error = validate_rung_fields(programme, group, body)
    if error:
        return ok({'detail': error}, 400)
    try:
        with transaction.atomic():
            rung = LevelRung.objects.create(
                programme=programme, group=group, created_by=request.user,
                updated_by=request.user, **cleaned,
            )
    except IntegrityError:
        return ok({'detail': 'A rung already exists at this XP threshold on this track'}, 409)
    unlocked_count = backfill_rung(rung, actor=request.user, notify=True)
    AuditLog.objects.create(
        actor=request.user, programme=programme, action='level_rung_created',
        target=str(rung.id), detail={'track': 'group' if group else 'individual',
                                     'groupId': group.id if group else None,
                                     'xp': rung.xp, 'bonusXp': rung.bonus_xp,
                                     'rewardId': rung.reward_id},
    )
    payload = rung_payload(rung)
    payload['unlockedCount'] = unlocked_count
    return ok(payload, 201)


@require_http_methods(['GET', 'PATCH', 'PUT', 'DELETE'])
def level_rung_detail(request, rung_id):
    actor = require_role(request, ['worker', 'admin'])
    if not actor:
        return ok({'detail': 'Forbidden'}, 403)
    rung = LevelRung.objects.select_related('reward', 'group', 'programme').filter(pk=rung_id).first()
    if not rung:
        return ok({'detail': 'Level rung not found'}, 404)
    access_error = _rung_access_error(actor, rung)
    if access_error:
        return ok({'detail': access_error}, 403)
    if request.method == 'GET':
        payload = rung_payload(rung)
        payload['unlockedCount'] = rung.unlocks.count()
        return ok(payload)
    if request.method == 'DELETE':
        with transaction.atomic():
            # Clean up associated grants first (PROTECT FK), then unlocks (CASCADE), then the rung.
            LevelAwardGrant.objects.filter(rung=rung).delete()
            LevelRungUnlock.objects.filter(rung=rung).delete()
            rung_id = rung.id
            rung.delete()
            AuditLog.objects.create(
                actor=request.user, programme=rung.programme, action='level_rung_deleted',
                target=str(rung_id), detail={'xp': rung.xp, 'groupId': rung.group_id},
            )
        return ok({'ok': True, 'id': rung_id, 'active': False})
    body = parse_json(request)
    if body is None:
        return ok({'detail': 'Invalid JSON'}, 400)
    if 'groupId' in body:
        requested_group, group_error = _group_from_body(rung.programme, body)
        if group_error:
            return ok({'detail': group_error}, 400 if 'Invalid' in group_error else 404)
        if (requested_group.id if requested_group else None) != rung.group_id:
            return ok({'detail': 'Rung track cannot be changed; deactivate it and create a new rung'}, 400)
        if rung.group_id is None and actor.role != 'admin':
            return ok({'detail': 'Only administrators can configure individual rungs'}, 403)
    cleaned, error = validate_rung_fields(rung.programme, rung.group, body, instance=rung)
    if error:
        return ok({'detail': error}, 400)
    try:
        with transaction.atomic():
            for field, value in cleaned.items():
                setattr(rung, field, value)
            rung.updated_by = request.user
            rung.save()
    except IntegrityError:
        return ok({'detail': 'A rung already exists at this XP threshold on this track'}, 409)
    unlocked_count = backfill_rung(rung, actor=request.user, notify=True) if rung.active else 0
    AuditLog.objects.create(
        actor=request.user, programme=rung.programme, action='level_rung_updated',
        target=str(rung.id), detail={'xp': rung.xp, 'bonusXp': rung.bonus_xp,
                                     'rewardId': rung.reward_id, 'active': rung.active},
    )
    payload = rung_payload(rung)
    payload['unlockedCount'] = unlocked_count
    return ok(payload)


@require_http_methods(['GET', 'POST'])
def level_awards(request):
    actor = require_role(request, ['worker', 'admin'])
    if not actor:
        return ok({'detail': 'Forbidden'}, 403)
    body = parse_json(request) if request.method == 'POST' else None
    if request.method == 'POST' and body is None:
        return ok({'detail': 'Invalid JSON'}, 400)
    programme, error = _rung_programme(request, actor, body if body is not None else request.GET)
    if error:
        return ok({'detail': error}, 403 if 'access' in error.lower() else 400)
    if request.method == 'GET':
        status_filter = str(request.GET.get('status') or 'pending').strip().lower()
        qs = LevelAwardGrant.objects.filter(programme=programme).select_related(
            'rung', 'profile', 'reviewed_by', 'fulfilled_by',
        )
        if status_filter != 'all':
            if status_filter not in {'credited', 'pending', 'approved', 'rejected', 'fulfilled'}:
                return ok({'detail': 'Invalid award status filter'}, 400)
            qs = qs.filter(status=status_filter)
        if status_filter == 'pending':
            qs = qs.order_by('created_at', 'id')
        else:
            qs = qs.order_by('-created_at', '-id')
        items = [staff_grant_payload(grant) for grant in qs[:200]]
        return ok({
            'items': items,
            'pendingCount': LevelAwardGrant.objects.filter(programme=programme, status='pending').count(),
        })

    decision = str(body.get('decision') or body.get('action') or '').strip().lower()
    if decision in {'approve', 'approved'}:
        decision = 'approve'
    elif decision in {'reject', 'rejected'}:
        decision = 'reject'
    elif decision in {'fulfill', 'fulfilled'}:
        decision = 'fulfill'
    else:
        return ok({'detail': 'Decision must be approve, reject or fulfill'}, 400)
    try:
        grant_id = safe_int(body.get('grantId', body.get('id')), minimum=1)
    except ValueError:
        return ok({'detail': 'Invalid award grant'}, 400)
    reason = str(body.get('reason', '')).strip()[:500]
    if decision == 'reject' and not reason:
        return ok({'detail': 'Add a reason when rejecting an award'}, 400)
    with transaction.atomic():
        grant = LevelAwardGrant.objects.select_for_update(nowait=True).select_related(
            'rung', 'profile', 'reviewed_by', 'fulfilled_by',
        ).filter(pk=grant_id, programme=programme).first()
        if not grant:
            return ok({'detail': 'Level rung award not found'}, 404)
        try:
            if decision == 'approve':
                grant = approve_level_award(grant, request.user)
            elif decision == 'reject':
                grant = reject_level_award(grant, request.user, reason)
            else:
                grant = fulfill_level_award(grant, request.user)
        except ValueError as exc:
            return ok({'detail': str(exc)}, 409)
    return ok({'ok': True, 'item': staff_grant_payload(grant)})


@require_http_methods(['POST'])
def redeem_level_award(request, grant_id):
    actor = require_role(request, ['youth'])
    if not actor:
        return ok({'detail': 'Forbidden'}, 403)
    with transaction.atomic():
        grant = LevelAwardGrant.objects.select_for_update(nowait=True).select_related(
            'rung', 'profile', 'reviewed_by', 'fulfilled_by',
        ).filter(pk=grant_id, profile=actor).first()
        if not grant:
            return ok({'detail': 'Level rung award not found'}, 404)
        try:
            grant = redeem_level_award_service(grant, actor)
        except PermissionError:
            return ok({'detail': 'This award belongs to another young person'}, 403)
        except ValueError as exc:
            return ok({'detail': str(exc)}, 409)
    return ok({'ok': True, 'item': youth_grant_payload(grant)})
