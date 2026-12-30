from .common import *
from .common import milestone_number
from core.models import GroupTierUnlock
from core.game_engine import GAME_TYPES, make_challenge, score_attempt, xp_for_performance, game_specific_xp, attempt_selection_metric
from core.services import programme_local_date, attendance_streak_multiplier, scheduled_attendance_streak, effective_attendance_days, programme_progress_for, fresh_reward_inventory
from core.progression import rung_payload, youth_grant_payload
from behaviour.selectors import player_dashboard_behaviour
from django.http import FileResponse


def _xp_awarded_assignment_ids(profile):
    """Assignments from an earlier scoring lifecycle that already paid XP.

    These legacy rows must not stay visible to the player with rounds still
    remaining; staff must reassign the game to create a fresh lifecycle.
    """
    ids = set(GameAttempt.objects.filter(profile=profile, xp_awarded__gt=0).values_list('assignment_id', flat=True))
    ids.update(DrawingSubmission.objects.filter(profile=profile, xp_awarded__gt=0).values_list('assignment_id', flat=True))
    ids.discard(None)
    return ids


def _game_has_ended(game, assignment=None, now=None):
    """Return True once the game or assignment deadline has passed."""
    now = now or timezone.now()
    deadlines = [game.end_at, game.due_at]
    if assignment is not None:
        deadlines.append(assignment.due_at)
    return any(deadline and deadline < now for deadline in deadlines)


def _benchmark_attempt_xp(game, attempt):
    return game_specific_xp(
        game.kind, float(attempt.raw_score or 0), game.game_config,
        game.score_ranges, game.xp_reward,
    )


def _benchmark_progress(game, attempts, selected_attempt=None):
    """Return per-attempt scores and the current best attempt for display."""
    attempts = list(attempts)
    best_attempt = max(
        attempts,
        key=lambda item: (
            attempt_selection_metric(game.kind, float(item.raw_score or 0), float(item.performance or 0)),
            item.completed_at or item.started_at,
            str(item.id),
        ),
    ) if attempts else None
    best_id = str(best_attempt.id) if best_attempt else None
    selected_id = str(selected_attempt.id) if selected_attempt else None
    rows = []
    for item in attempts:
        rows.append({
            'attemptId': str(item.id),
            'score': round(float(item.raw_score or 0), 2),
            'scoreUnit': item.score_unit,
            'performance': round(float(item.performance or 0), 2),
            'attemptXp': _benchmark_attempt_xp(game, item),
            'awardedXp': int(item.xp_awarded or 0),
            'completedAt': item.completed_at.isoformat() if item.completed_at else None,
            'isBest': str(item.id) == best_id,
            'isSelected': str(item.id) == selected_id,
        })
    best_xp = _benchmark_attempt_xp(game, best_attempt) if best_attempt else 0
    return {
        'attempts': rows,
        'bestAttemptId': best_id,
        'bestScore': round(float(best_attempt.raw_score or 0), 2) if best_attempt else None,
        'bestScoreUnit': best_attempt.score_unit if best_attempt else None,
        'bestPerformance': round(float(best_attempt.performance or 0), 2) if best_attempt else None,
        'bestXp': best_xp,
    }


def _selected_benchmark_attempt(game, attempts):
    completed = list(attempts)
    if not completed:
        return None
    if game.scoring_policy == 'last':
        return completed[-1]
    return max(
        completed,
        key=lambda item: (
            attempt_selection_metric(game.kind, float(item.raw_score or 0), float(item.performance or 0)),
            item.completed_at or item.started_at,
            str(item.id),
        ),
    )


def _selected_drawing_submission(game, submissions):
    completed = list(submissions)
    if not completed:
        return None
    if game.scoring_policy == 'last':
        return completed[-1]
    return max(completed, key=lambda item: (int(item.accuracy or 0), item.created_at, str(item.id)))


def _assignment_is_completed(assignment, attempts):
    return assignment.completed_at is not None or attempts >= int(assignment.game.retries_per_player or 1)


def _drawing_progress(game, submissions, selected_submission=None):
    submissions = list(submissions)
    best_submission = max(
        submissions,
        key=lambda item: (int(item.accuracy or 0), item.created_at, str(item.id)),
    ) if submissions else None
    best_id = str(best_submission.id) if best_submission else None
    selected_id = str(selected_submission.id) if selected_submission else None
    rows = []
    for item in submissions:
        rows.append({
            'attemptId': str(item.id),
            'score': int(item.accuracy or 0),
            'performance': int(item.accuracy or 0),
            'attemptXp': drawing_xp_for_accuracy(game, item.accuracy),
            'awardedXp': int(item.xp_awarded or 0),
            'completedAt': item.created_at.isoformat() if item.created_at else None,
            'isBest': str(item.id) == best_id,
            'isSelected': str(item.id) == selected_id,
        })
    return {
        'attempts': rows,
        'bestAttemptId': best_id,
        'bestScore': int(best_submission.accuracy or 0) if best_submission else None,
        'bestPerformance': int(best_submission.accuracy or 0) if best_submission else None,
        'bestXp': drawing_xp_for_accuracy(game, best_submission.accuracy) if best_submission else 0,
    }


@require_http_methods(["GET"])
@auth_required
def game_leaderboard(request, game_id):
    """Top 10 players for one game by their best valid result."""
    viewer = require_role(request, ['youth'])
    if not viewer:
        return ok({'detail': 'Forbidden'}, 403)
    programme = active_programme_for(viewer)
    if not programme:
        return ok({'detail': 'No active programme'}, 400)
    game = Challenge.objects.filter(id=game_id, programme=programme).first()
    if not game:
        return ok({'detail': 'Game not found'}, 404)
    profile_map = {
        p.id: p for p in profiles_in_programme(programme).only(
            'id', 'gamertag', 'avatar', 'avatar_image'
        )
    }
    profile_ids = list(profile_map.keys())
    if not profile_ids:
        return ok({'items': []})
    best_by_profile = {}

    def consider(profile, *, metric, score, unit, completed_at, row_id):
        key = (round(float(metric or 0), 2), completed_at, str(row_id))
        current = best_by_profile.get(profile.id)
        if current is not None and key <= current['key']:
            return
        best_by_profile[profile.id] = {
            'key': key,
            'profile': profile,
            'metric': round(float(metric or 0), 2),
            'score': score,
            'scoreUnit': unit,
            'completed_at': completed_at,
        }

    if game.kind in GAME_TYPES:
        attempts = GameAttempt.objects.filter(
            game=game,
            profile_id__in=profile_ids,
            status='completed',
        ).values(
            'id', 'profile_id', 'raw_score', 'score_unit',
            'performance', 'completed_at', 'started_at',
        )
        for row in attempts:
            profile = profile_map.get(row['profile_id'])
            if not profile:
                continue
            raw_score = round(float(row['raw_score'] or 0), 2)
            performance = float(row['performance'] or 0)
            consider(
                profile,
                metric=attempt_selection_metric(game.kind, raw_score, performance),
                score=raw_score,
                unit=row['score_unit'] or GAME_TYPES[game.kind].get('unit', ''),
                completed_at=row['completed_at'] or row['started_at'],
                row_id=row['id'],
            )
    elif game.kind == 'drawing':
        submissions = DrawingSubmission.objects.filter(
            game=game,
            profile_id__in=profile_ids,
        ).exclude(status='rejected').values(
            'id', 'profile_id', 'accuracy', 'score', 'created_at',
        )
        for row in submissions:
            profile = profile_map.get(row['profile_id'])
            if not profile:
                continue
            accuracy = int(row['accuracy'] or row['score'] or 0)
            consider(
                profile,
                metric=accuracy,
                score=accuracy,
                unit='%',
                completed_at=row['created_at'],
                row_id=row['id'],
            )

    ranked = sorted(
        best_by_profile.values(),
        key=lambda row: (
            -row['metric'],
            row['completed_at'],
            str(row['key'][2]),
            str(row['profile'].gamertag or '').lower(),
            row['profile'].id,
        ),
    )[:10]
    items = []
    for index, row in enumerate(ranked, 1):
        profile = row['profile']
        items.append({
            'rank': index,
            'profileId': profile.id,
            'gamertag': profile.gamertag,
            'avatar': profile.avatar,
            'avatarImageUrl': (
                request.build_absolute_uri(
                    f'/api/profile/avatar-image/{profile.id}/'
                ) if profile.avatar_image else None
            ),
            'score': row['score'],
            'scoreUnit': row['scoreUnit'],
            'isCurrent': profile.id == viewer.id,
        })
    return ok({'items': items})


@auth_required
def dashboard(request):
    p = require_role(request, ['youth'])
    if not p:
        return ok({'detail': 'Forbidden'}, 403)
    programme = active_programme_for(p)
    if not programme:
        return ok({'detail': 'No active programme'}, 400)
    progress = programme_progress_for(p, programme)
    scoring_config = programme.group_scoring_config if isinstance(programme.group_scoring_config, dict) else {}
    minimum_group_size = max(1, int(scoring_config.get('minimum_group_size', 2) or 2))
    group_rows = []
    for group in Group.objects.filter(programme=programme).prefetch_related('members', 'tier_unlocks'):
        eligible = group.members.filter(id__in=profiles_in_programme(programme,include_inactive=True).values('id'))
        if not group.include_inactive_members:
            eligible = eligible.filter(user__is_active=True)
        eligible_people = list(eligible.only('id', 'current_xp', 'programme_id', 'gamertag', 'avatar', 'avatar_image'))
        eligible_count = len(eligible_people)
        # The live average is based on each eligible member's current programme
        # XP. The collective ledger remains separate so departed members' earned
        # group contributions are preserved for group milestone history.
        progress_by_profile = dict(ProgrammeMemberProgress.objects.filter(
            programme=programme, profile_id__in=[person.id for person in eligible_people]
        ).values_list('profile_id', 'current_xp'))
        scoring_xp = max(0, sum(
            int(progress_by_profile.get(person.id, person.current_xp if person.programme_id == programme.id else 0) or 0)
            for person in eligible_people
        ))
        collective_xp = int(group.xp or 0)
        average_xp = round(scoring_xp / eligible_count, 2) if eligible_count else 0

        # Group milestones use collective group XP, not average XP per member.
        configured_tiers = group.tier_targets if isinstance(group.tier_targets, list) else []
        unlocks_by_threshold = {
            int(unlock.threshold): unlock
            for unlock in group.tier_unlocks.all()
        }
        group_milestones = []
        valid_tiers = [
            tier for tier in configured_tiers
            if isinstance(tier, dict)
            and str(tier.get('name', '')).strip()
            and str(tier.get('xp', '')).isdigit()
            and int(tier.get('xp', 0)) > 0
        ]
        for tier in sorted(valid_tiers, key=lambda item: int(item['xp'])):
            threshold = int(tier['xp'])
            unlock = unlocks_by_threshold.get(threshold)
            group_milestones.append({
                'name': str(tier.get('name', '')).strip(),
                'xp': threshold,
                'prize': str(tier.get('prize') or (unlock.prize if unlock else '')).strip(),
                'unlocked': collective_xp >= threshold,
                'unlockedAt': unlock.unlocked_at.isoformat() if unlock and collective_xp >= threshold else None,
            })

        group_rung_unlocks = {
            unlock.rung_id: unlock
            for unlock in LevelRungUnlock.objects.filter(
                group=group, rung__programme=programme, rung__active=True,
            ).select_related('rung')
        }
        group_rungs = [
            rung_payload(rung, group_rung_unlocks.get(rung.id))
            for rung in LevelRung.objects.filter(
                programme=programme, group=group, active=True,
            ).select_related('reward').order_by('xp', 'id')
        ]
        group_rows.append({
            'id': group.id, 'name': group.name, 'xp': collective_xp,
            'eligibleMembers': eligible_count, 'scoringXp': scoring_xp, 'averageXpPerMember': average_xp,
            'ranked': eligible_count >= minimum_group_size,
            'includeInactiveMembers': group.include_inactive_members,
            'targetXp': programme.target_xp,
            'progress': round(min(100, max(0, average_xp / max(1, programme.target_xp) * 100)), 1),
            'milestones': group_milestones,
            'rungs': group_rungs,
            'members': [
                {
                    'id': person.id,
                    'gamertag': person.gamertag,
                    'avatar': person.avatar,
                    'avatarImageUrl': (
                        request.build_absolute_uri(f'/api/profile/avatar-image/{person.id}/')
                        if person.avatar_image else None
                    ),
                }
                for person in sorted(
                    eligible_people,
                    key=lambda person: (str(person.gamertag or '').lower(), person.id),
                )
            ],
        })
    ranked_groups = sorted([g for g in group_rows if g['ranked']], key=lambda g: (-g['averageXpPerMember'], g['name'].lower(), g['id']))
    group_ranks = {g['id']: index for index, g in enumerate(ranked_groups, 1)}
    groups = [{**g, 'rank': group_ranks.get(g['id'])} for g in group_rows if p.groups.filter(pk=g['id']).exists()]
    assigned_skill_ids = SkillAssignment.objects.filter(active=True).filter(
        models.Q(target_profile=p) | models.Q(target_group__members=p, target_group__programme=programme)
    ).values_list('skill_id', flat=True)
    assigned_skills = Skill.objects.filter(
        id__in=assigned_skill_ids, active=True,
    ).filter(models.Q(programme=programme) | models.Q(programme__isnull=True)).order_by('id')
    progress_by_skill = {
        row.skill_id: row
        for row in ProfileSkill.objects.filter(profile=p, skill__in=assigned_skills)
    }
    skills = []
    for skill in assigned_skills:
        ps = progress_by_skill.get(skill.id)
        skill_progress = max(0, min(100, int(ps.progress or 0))) if ps else 0
        skill_milestones = list(skill.milestone_records.select_related('reward').order_by('order', 'id'))
        completed_indexes = set(ps.completed_milestones if ps and isinstance(ps.completed_milestones, list) else [])
        completed_milestones = [m for m in skill_milestones if skill_progress >= int(m.progress or 0) or m.id in completed_indexes]
        current_level = min(len(skill_milestones) + 1, 1 + len(completed_milestones))
        skills.append({
            "id": skill.id, "name": skill.name, "description": skill.description,
            "activityUrl": skill.activity_url, "progress": skill_progress,
            "completed": bool(ps.completed) if ps else False, "reward": skill.xp_reward,
            "currentLevel": current_level, "totalLevels": len(skill_milestones) + 1,
            "completedMilestones": list(completed_indexes),
            "milestones": [{
                "id": m.id, "name": m.name, "progress": m.progress, "xp": m.xp,
                "rewardId": m.reward_id, "reward": m.reward.name if m.reward_id else "",
                "unlocked": skill_progress >= int(m.progress or 0) or m.id in completed_indexes,
                "mysteryBox": bool(m.reward_id and m.reward and 'mystery' in m.reward.name.lower()),
            } for m in skill_milestones],
        })
    badges = [{"name": b.badge.name, "description": b.badge.description, "icon": b.badge.icon} for b in p.profilebadge_set.select_related("badge").filter(models.Q(badge__programme=programme) | models.Q(badge__programme__isnull=True))]
    milestone_defs=[m for m in (programme.milestones if isinstance(programme.milestones,list) else []) if isinstance(m,dict) and str(m.get('tier','')).strip()]
    achievement_total=len(milestone_defs)
    achievement_unlocked=sum(1 for m in milestone_defs if progress.lifetime_xp >= int(m.get('xp',0) or 0))
    milestone_reward_ids={int(m.get('rewardId')) for m in milestone_defs if str(m.get('rewardId','')).isdigit()}
    milestone_reward_names={r.id:r.name for r in Reward.objects.filter(id__in=milestone_reward_ids,programme=programme)}
    awards=[{'tier':str(m.get('tier','Milestone')),'xp':int(m.get('xp',0) or 0),'color':str(m.get('color','#9d8cff')),'rewardId':m.get('rewardId'),'rewardName':milestone_reward_names.get(int(m.get('rewardId'))) if str(m.get('rewardId','')).isdigit() else '', 'mysteryBox':bool(str(milestone_reward_names.get(int(m.get('rewardId'))) if str(m.get('rewardId','')).isdigit() else '').lower().find('mystery')>=0)} for m in sorted(milestone_defs,key=lambda x:int(x.get('xp',0) or 0))]
    notes = list(p.notifications.order_by("-created_at")[:8].values("id", "title", "body", "kind", "url", "read", "created_at")) if p.notifications_opt_in else []
    now=timezone.now()
    reward_qs=Reward.objects.filter(programme=programme,active=True).filter(models.Q(start_at__isnull=True)|models.Q(start_at__lte=now)).filter(models.Q(end_at__isnull=True)|models.Q(end_at__gte=now))
    reward_cards=[]
    pending_rewards_count=0
    for r in reward_qs.order_by('end_at','id'):
        assigned=RewardAssignment.objects.filter(reward=r,active=True).filter(
            models.Q(target_profile=p) | models.Q(target_group__members=p, target_group__programme=programme)
        ).exists()
        awards_data=fresh_reward_inventory(r)
        available=sum(max(0,int(a.get('remaining',a.get('quantity',1)) or 0)) for a in awards_data if isinstance(a,dict) and a.get('available',True) and str(a.get('name','')).strip())
        direct_assignment = RewardAssignment.objects.filter(
            reward=r, active=True, target_profile=p,
        ).order_by('-assigned_at', '-pk').first()
        eligible_assignment = direct_assignment or RewardAssignment.objects.filter(
            reward=r, active=True, target_group__members=p, target_group__programme=programme,
        ).order_by('-assigned_at', '-pk').first()
        if eligible_assignment and ScratchClaim.objects.filter(reward_assignment=eligible_assignment, profile=p).exists():
            eligible_assignment = None
        if eligible_assignment:
            inventory = eligible_assignment.awards_remaining if isinstance(eligible_assignment.awards_remaining, list) else awards_data
            available = sum(max(0, int(a.get('remaining', a.get('quantity', 1)) or 0)) for a in inventory if isinstance(a, dict) and a.get('available', True) and str(a.get('name', '')).strip())
        has_claim = not eligible_assignment
        if assigned and (available or int(r.fallback_xp or 0)>0) and not has_claim:
            pending_rewards_count += 1
            if len(reward_cards)<3:
                reward_cards.append({'id':r.id,'name':r.name,'endAt':r.end_at})
    reward_available=bool(reward_cards)
    assignments=GameAssignment.objects.filter(game__programme=programme,game__active=True,active=True).filter(
        models.Q(target_profile=p) | models.Q(target_group__members=p, target_group__programme=programme)
    ).filter(models.Q(game__end_at__isnull=True)|models.Q(game__end_at__gte=now)).select_related("game").order_by("game__start_at","game__due_at", "-target_profile_id", "-assigned_at")
    challenges=[]
    pending_games_count=0
    xp_awarded_assignment_ids=_xp_awarded_assignment_ids(p)
    for a in assignments:
        attempts=DrawingSubmission.objects.filter(profile=p,game=a.game,assignment=a).count() if a.game.kind=='drawing' else (GameAttempt.objects.filter(profile=p,game=a.game,assignment=a,started_at__gte=a.assigned_at).count() if a.game.kind in GAME_TYPES else 0)
        if a.id in xp_awarded_assignment_ids and a.game.kind in {'drawing',*GAME_TYPES.keys()} and a.completed_at is None and attempts < int(a.game.retries_per_player or 1):
            continue
        status='live' if not a.game.start_at or a.game.start_at<=now else 'upcoming'
        if _game_has_ended(a.game, a, now): status='expired'
        elif (a.completed_at is not None or attempts>=a.game.retries_per_player) and a.game.kind in {'drawing',*GAME_TYPES.keys()}: status='completed'
        if status in {'live','upcoming'}:
            pending_games_count += 1
        if len(challenges)<8:
            challenges.append({"id":a.game.id,"title":a.game.title,"description":a.game.description,"xp_reward":a.game.xp_reward,"due_at":a.due_at or a.game.due_at,"assignmentId":a.id,"kind":a.game.kind,"shape":a.game.shape,"scoreRanges":a.game.score_ranges,"gameConfig":a.game.game_config,"startAt":a.game.start_at,"endAt":a.game.end_at,"status":status,"attemptsUsed":attempts,"attemptsRemaining":0 if a.completed_at is not None else max(0,a.game.retries_per_player-attempts),"retries":a.game.retries_per_player})
    drawings = list(p.drawing_submissions.filter(game__programme=programme).order_by("-created_at")[:5].values("id", "title", "score", "status", "feedback", "created_at", "game_id"))
    recent_xp=list(p.xp_transactions.filter(programme=programme).order_by('-created_at')[:8].values('amount','source','reason','created_at'))
    game_rows=list(p.game_attempts.filter(game__programme=programme,status='completed').select_related('game','assignment').order_by('-completed_at')[:20])
    game_activity=[]
    for attempt in game_rows:
        game=attempt.game
        game_activity.append({
            'attemptId':str(attempt.id),
            'assignment_id':attempt.assignment_id,
            'game__title':game.title,
            'raw_score':float(attempt.raw_score or 0),
            'score_unit':attempt.score_unit,
            'performance':attempt.performance,
            'xp_awarded':attempt.xp_awarded,
            'attempt_xp':_benchmark_attempt_xp(game, attempt),
            'completed_at':attempt.completed_at,
        })
    personal_bests=[]
    for kind, label, unit, better in [('reaction','Reaction','ms','lower'),('sequence','Sequence Memory','level','higher'),('number_memory','Number Memory','digits','higher'),('visual_memory','Visual Memory','squares','higher'),('typing','Typing','WPM','higher')]:
        qs=p.game_attempts.filter(game__programme=programme,game__kind=kind,status='completed',score_unit=unit)
        if qs.exists():
            row=qs.order_by('raw_score').first() if better=='lower' else qs.order_by('-raw_score').first()
            personal_bests.append({'kind':kind,'label':label,'score':float(row.raw_score or 0),'unit':unit,'gameTitle':row.game.title})
    points_assigned=list(p.xp_transactions.filter(programme=programme,source__in=['staff','staff-award','staff-award-approved','qr-approved','point-award','qr-points']).order_by('-created_at')[:10].values('amount','reason','created_at','source'))
    attendance_dates=list(p.attendances.filter(programme=programme).order_by('-attendance_date').values_list('attendance_date',flat=True))
    attendance_history=[{'attendance_date': day} for day in attendance_dates[:370]]
    today=programme_local_date(programme, now)
    attendance_date_set = set(attendance_dates)
    week_start = today - timedelta(days=today.weekday())
    attendance_last7=[1 if (week_start+timedelta(days=i)) in attendance_date_set else 0 for i in range(7)]
    attendance_last28=[1 if (today-timedelta(days=i)) in attendance_date_set else 0 for i in range(28)]
    attendance_trend=[]
    for week_index in range(11,-1,-1):
        week_end=today-timedelta(days=week_index*7)
        week_start=week_end-timedelta(days=6)
        attended=sum(1 for d in attendance_dates if week_start <= d <= week_end)
        attendance_trend.append({'label':week_end.strftime('%d %b'),'attended':attended})
    events=event_summary(programme)
    login_config = programme.login_reward_config if isinstance(programme.login_reward_config, dict) else {}
    login_today = programme_local_date(programme, now)
    login_dates = set(p.daily_logins.filter(programme=programme, local_date__lte=login_today).values_list('local_date', flat=True))
    last_login = max(login_dates) if login_dates else None
    login_streak = 0
    if last_login and last_login >= login_today - timedelta(days=1):
        cursor = last_login
        while cursor in login_dates:
            login_streak += 1
            cursor -= timedelta(days=1)
    logged_in_today = login_today in login_dates
    next_login_streak = login_streak + 1
    login_milestones = login_config.get('milestones', []) if isinstance(login_config.get('milestones', []), list) else []
    valid_login_rules = sorted([x for x in login_milestones if isinstance(x, dict)], key=lambda x: int(x.get('days', 0) or 0))
    next_login_rule = next((r for r in valid_login_rules if int(r.get('days', 0) or 0) > login_streak), None)
    next_login_bonus = int(next_login_rule.get('bonus_xp', 0) or 0) if next_login_rule and int(next_login_rule.get('days', 0) or 0) == next_login_streak else 0
    login_rewards_enabled = bool(login_config.get('enabled', True))
    daily_login_xp = max(0, int(login_config.get('daily_xp', 10) or 0)) if login_rewards_enabled else 0
    login_streak_payload = {
        'current': login_streak, 'enabled': login_rewards_enabled, 'dailyXp': daily_login_xp,
        'loggedInToday': logged_in_today, 'nextMilestone': next_login_rule if login_rewards_enabled else None,
        'milestoneWithinDays': max(0, int(next_login_rule.get('days', 0) or 0) - login_streak) if next_login_rule else None,
        'nextRewardXp': daily_login_xp + next_login_bonus if login_rewards_enabled else 0,
    }

    attendance_streak = scheduled_attendance_streak(p, programme, now)
    today_attendance = Attendance.objects.filter(participant=p, programme=programme, attendance_date=programme_local_date(programme, now)).exists()
    next_attendance_streak = attendance_streak + 1
    attendance_rules = programme.streak_rules if isinstance(programme.streak_rules, list) else []
    valid_attendance_rules = sorted(
        [x for x in attendance_rules if isinstance(x, dict)],
        key=lambda x: int(x.get('events', x.get('days', 0)) or 0),
    )
    current_attendance_multiplier = attendance_streak_multiplier(programme, attendance_streak)
    next_attendance_multiplier = attendance_streak_multiplier(programme, next_attendance_streak)
    next_attendance_rule = next((r for r in valid_attendance_rules if int(r.get('events', r.get('days', 0)) or 0) > attendance_streak), None)
    attendance_base_xp = max(0, int(programme.attendance_points or 0))
    attendance_rules_payload = []
    for rule in valid_attendance_rules:
        try:
            threshold = int(rule.get('events', rule.get('days', 0)) or 0)
            multiplier = float(rule.get('multiplier', 1) or 1)
        except (TypeError, ValueError):
            continue
        if threshold > 0 and multiplier >= 1:
            attendance_rules_payload.append({'events': threshold, 'multiplier': multiplier})
    attendance_streak_payload = {
        'current': attendance_streak, 'hasAttendedCurrentEvent': today_attendance, 'hasAttendedToday': today_attendance, 'assignedDays': effective_attendance_days(p, programme),
        'baseXp': attendance_base_xp, 'currentMultiplier': current_attendance_multiplier,
        'nextMultiplier': next_attendance_multiplier, 'nextMilestone': next_attendance_rule,
        'rules': attendance_rules_payload,
        'milestoneWithinDays': max(0, int(next_attendance_rule.get('events', next_attendance_rule.get('days', 0)) or 0) - attendance_streak) if next_attendance_rule else None,
        'nextRewardXp': int(round(attendance_base_xp * next_attendance_multiplier)),
    }
    individual_rung_unlocks = {
        unlock.rung_id: unlock
        for unlock in LevelRungUnlock.objects.filter(
            profile=p, rung__programme=programme, rung__active=True,
        ).select_related('rung')
    }
    level_rungs = [
        rung_payload(rung, individual_rung_unlocks.get(rung.id))
        for rung in LevelRung.objects.filter(
            programme=programme, group__isnull=True, active=True,
        ).select_related('reward').order_by('xp', 'id')
    ]
    rung_grants = list(
        LevelAwardGrant.objects.filter(profile=p, programme=programme)
        .select_related('rung', 'reward', 'profile', 'reviewed_by', 'fulfilled_by')
        .order_by('-created_at', '-id')[:100]
    )
    rung_award_payloads = [youth_grant_payload(grant) for grant in rung_grants]
    return ok({"loginStreak": login_streak_payload, "onsiteAttendanceStreak": attendance_streak_payload, "profile": {"gamertag": p.gamertag, "avatar": p.avatar, "avatarImageUrl": (request.build_absolute_uri(f'/api/profile/avatar-image/{p.id}/') if p.avatar_image else None), "milestoneTier": milestone_tier(p, programme), "milestoneColor": milestone_color(p, programme), "milestoneNumber": milestone_number(p, programme), "currentXp": progress.current_xp, "lifetimeXp": progress.lifetime_xp, "level": progress.level, "streak": current_attendance_streak(p, programme), "groupXp": sum(int(g.get('xp',0) or 0) for g in groups)}, "groups": groups, "skills": skills, "badges": badges, "personalBests": personal_bests, "achievementStats": {"unlocked": achievement_unlocked, "total": achievement_total}, "awards": awards, "levelRungs": level_rungs, "rungAwards": rung_award_payloads, "rungAwardsPendingCount": sum(1 for grant in rung_grants if grant.status == 'pending'), "notifications": notes, "challenges": challenges, "drawings": drawings, "recentXp": recent_xp, "attendanceStats":{"last7":attendance_last7,"last28":attendance_last28,"daysLast7":sum(attendance_last7),"daysLast28":sum(attendance_last28),"trend":attendance_trend}, "attendanceHistory": attendance_history, "behaviour": player_dashboard_behaviour(p, programme, now), "rewardCards": reward_cards, "rewardAvailable": reward_available, "pendingGamesCount": pending_games_count, "pendingRewardsCount": pending_rewards_count, "activityTabs":{"attendance":list(p.attendances.filter(programme=programme).order_by("-attended_at")[:10].values("attended_at","attendance_date")),"scratch":list(p.scratch_claims.filter(reward__programme=programme).order_by("-claimed_at")[:10].values("award_name","amount","claimed_at")),"games":game_activity,"pointsAssigned":points_assigned,"publicPoints":list(p.xp_transactions.filter(programme=programme,source__in=["public","public-points"]).order_by("-created_at")[:10].values("amount","reason","created_at"))}, "programme": programme and {"name":programme.name,"location":programme.location,"theme":programme.theme,"target_xp":programme.target_xp,"theme_config":programme.theme_config,"milestones":programme.milestones,"dashboardConfig":((programme.public_config or {}).get("youthDashboard", {}) if isinstance(programme.public_config,dict) else {})}, **events})

@require_http_methods(["POST"])
def xp(request):
    p = require_role(request, ["worker", "admin"])
    if not p:
        return ok({"detail": "Forbidden"}, 403)
    body = parse_json(request)
    if body is None:
        return ok({"detail": "Invalid JSON"}, 400)
    try:
        target = Profile.objects.get(id=int(body["targetId"]), role='youth')
        amount = int(body["amount"])
    except (KeyError, ValueError, TypeError, Profile.DoesNotExist):
        return ok({"detail": "Invalid target or amount"}, 400)
    programme=active_programme_for(p)
    if not programme:
        return ok({'detail':'No active programme'},403)
    if not profile_has_active_membership(target, programme):
        return ok({'detail':'Young person is outside your active programme'},403)
    if amount <= 0 or amount > 5000:
        return ok({"detail": "XP awards must be between 1 and 5000. Use the penalty endpoint for deductions."}, 400)
    reason = str(body.get("reason", "Staff award"))[:240]
    programme=active_programme_for(p)
    if p.role=="worker" and amount>int(programme.max_worker_points if programme else 100):
        req=PointAwardRequest.objects.create(target=target,programme=programme,requested_by=request.user,amount=amount,reason=reason)
        AuditLog.objects.create(actor=request.user,action="point_award_requested",target=str(target.id),detail={"requestId":str(req.id),"amount":amount,"reason":reason,"source":"legacy-xp"})
        return ok({"status":"pending","requestId":req.id},202)
    tx, target = award_xp(target=target, actor=request.user, amount=amount, source='staff', reason=reason, programme=programme)
    AuditLog.objects.create(actor=request.user, action="xp_change", target=str(target.id), detail={"amount": amount, "reason": reason})
    return ok({"ok": True, "newXp": programme_progress_for(target, programme).current_xp})

@require_http_methods(["GET"])
@auth_required
def challenges(request):
    p=require_role(request,['youth'])
    if not p:return ok({'detail':'Forbidden'},403)
    now=timezone.now(); programme=active_programme_for(p)
    qs=GameAssignment.objects.filter(game__programme=programme,active=True).filter(
        models.Q(target_profile=p) | models.Q(target_group__members=p, target_group__programme=programme)
    ).select_related('game').order_by('game__id', '-target_profile_id', '-assigned_at', '-id')
    seen=set(); items=[]
    xp_awarded_assignment_ids=_xp_awarded_assignment_ids(p)
    for a in qs:
        g=a.game
        if g.id in seen or not g.active: continue
        if g.kind=='drawing':
            attempts=DrawingSubmission.objects.filter(profile=p,game=g,assignment=a).count()
        elif g.kind in GAME_TYPES:
            attempts=GameAttempt.objects.filter(profile=p,game=g,assignment=a,started_at__gte=a.assigned_at).count()
        else:
            attempts=0
        if a.id in xp_awarded_assignment_ids and g.kind in {'drawing',*GAME_TYPES.keys()} and a.completed_at is None and attempts < int(g.retries_per_player or 1):
            continue
        seen.add(g.id)
        start=g.start_at
        status='live'
        if start and start>now: status='upcoming'
        elif _game_has_ended(g, a, now): status='expired'
        elif a.completed_at is not None or attempts>=g.retries_per_player: status='completed'
        items.append({'id':g.id,'title':g.title,'description':g.description,'xp_reward':g.xp_reward,'due_at':a.due_at or g.due_at,'assignmentId':a.id,'kind':g.kind,'shape':g.shape,'scoreRanges':g.score_ranges,'gameConfig':g.game_config,'startAt':g.start_at,'endAt':g.end_at,'status':status,'attemptsUsed':attempts,'attemptsRemaining':(0 if a.completed_at is not None else max(0,g.retries_per_player-attempts)) if g.kind in {'drawing',*GAME_TYPES.keys()} else None,'retries':g.retries_per_player,'gameType':g.kind if g.kind in GAME_TYPES else None,'scoreUnit':GAME_TYPES.get(g.kind,{}).get('unit')})
    return ok({'items':items})

@require_http_methods(["POST"])
@auth_required
def game_start(request):
    p=require_role(request,['youth'])
    if not p:return ok({'detail':'Forbidden'},403)
    body=parse_json(request) or {}
    try: game_id=int(body.get('gameId')); assignment_id=int(body.get('assignmentId'))
    except (TypeError,ValueError): return ok({'detail':'Invalid game assignment'},400)
    programme=active_programme_for(p); now=timezone.now()
    assignment=GameAssignment.objects.filter(id=assignment_id,game_id=game_id,active=True,game__programme=programme).filter(
        models.Q(target_profile=p) | models.Q(target_group__members=p, target_group__programme=programme)
    ).select_related('game').first()
    if not assignment:return ok({'detail':'This game is not assigned to you.'},403)
    game=assignment.game
    if game.kind not in GAME_TYPES:return ok({'detail':'This game type is not playable.'},400)
    if game.start_at and game.start_at>now:return ok({'detail':'This game has not started yet.'},400)
    if _game_has_ended(game, assignment, now):return ok({'detail':'This game has ended.'},400)
    if not rate_limit(f'game-start:{p.id}',30,3600):return ok({'detail':'Too many game starts. Please try again later.'},429)
    # Enforce the configured retry limit on the server, under a row lock. The client
    # may show a remaining-round counter, but the database is the source of truth.
    with transaction.atomic():
        assignment=GameAssignment.objects.select_for_update().select_related('game').get(pk=assignment.pk)
        active_attempt=GameAttempt.objects.filter(profile=p,game=game,assignment=assignment,status='started').order_by('-started_at').first()
        attempts_used=GameAttempt.objects.filter(profile=p,game=game,assignment=assignment,started_at__gte=assignment.assigned_at).count()
        if assignment.completed_at is not None:
            return ok({'detail':'This game is already finished.','attemptsUsed':attempts_used,'attemptsRemaining':0,'finalAttempt':True},400)
        if GameAttempt.objects.filter(
            profile=p,game=game,assignment=assignment,xp_awarded__gt=0,
        ).exists():
            return ok({'detail':'This game assignment has earlier XP awards. Ask staff to reassign it before playing more rounds.'},409)
        if active_attempt:
            challenge=dict(active_attempt.challenge_data or {})
            remaining=max(0,int(game.retries_per_player or 1)-attempts_used)
            return ok({'attemptId':str(active_attempt.id),'gameId':game.id,'gameType':game.kind,'challenge':challenge,'attemptsUsed':attempts_used,'attemptsRemaining':remaining,'resumed':True},200)
        if attempts_used >= int(game.retries_per_player or 1):
            return ok({'detail':f'No rounds remaining. You used {attempts_used} of {game.retries_per_player} rounds.','attemptsUsed':attempts_used,'attemptsRemaining':0},400)
        challenge=make_challenge(game.kind,game.game_config)
        attempt=GameAttempt.objects.create(assignment=assignment,profile=p,game=game,challenge_data=challenge)
        attempts_used += 1
    public=dict(challenge)
    # The server validates the answer against challenge_data. Never trust client-supplied XP.
    remaining=max(0,int(game.retries_per_player or 1)-attempts_used)
    return ok({'attemptId':str(attempt.id),'gameId':game.id,'gameType':game.kind,'challenge':public,'attemptsUsed':attempts_used,'attemptsRemaining':remaining},201)

@require_http_methods(["POST"])
@auth_required
def game_submit(request):
    p=require_role(request,['youth'])
    if not p:return ok({'detail':'Forbidden'},403)
    body=parse_json(request) or {}; attempt_id=body.get('attemptId')
    try: attempt=GameAttempt.objects.select_related('game','assignment').get(id=attempt_id,profile=p)
    except (TypeError,ValueError,GameAttempt.DoesNotExist): return ok({'detail':'Game attempt not found'},404)
    if attempt.status!='started':
        # Submissions are idempotent by attempt ID. If the server committed the
        # result but the response was lost, the client can safely retry the same
        # attempt and receive the original result instead of creating another XP award.
        if attempt.status=='completed':
            attempts_qs=GameAttempt.objects.filter(profile=p,game=attempt.game,assignment=attempt.assignment,started_at__gte=attempt.assignment.assigned_at)
            consumed=attempts_qs.count()
            completed=list(attempts_qs.filter(status='completed').order_by('started_at','id'))
            finalized=attempt.assignment.completed_at is not None or consumed>=int(attempt.game.retries_per_player or 1)
            remaining=0 if finalized else max(0,int(attempt.game.retries_per_player or 1)-consumed)
            awarded=int(attempts_qs.aggregate(total=models.Sum('xp_awarded'))['total'] or 0)
            selected=_selected_benchmark_attempt(attempt.game, completed) if finalized else None
            attempt_xp=game_specific_xp(attempt.game.kind,float(attempt.raw_score or 0),attempt.game.game_config,attempt.game.score_ranges,attempt.game.xp_reward)
            progress=_benchmark_progress(attempt.game, completed, selected)
            return ok({'attemptId':str(attempt.id),'score':round(float(attempt.raw_score or 0),2),'scoreUnit':attempt.score_unit,'performance':round(float(attempt.performance or 0),2),'xp':awarded,'attemptXp':attempt_xp,'attemptsRemaining':remaining,'finalAttempt':finalized,'earlyCompleted':attempt.assignment.completed_at is not None and consumed<int(attempt.game.retries_per_player or 1),'scoringPolicy':attempt.game.scoring_policy,'selectedPerformance':round(float(selected.performance or 0),2) if selected else None,'selectedScore':round(float(selected.raw_score or 0),2) if selected else None,'selectedScoreUnit':selected.score_unit if selected else None,'message':f'{awarded} XP awarded.' if awarded else ('Game finished. No XP awarded.' if finalized else 'No XP awarded yet.'),'alreadyCompleted':True,**progress})
        return ok({'detail':'This attempt is no longer available.'},409)
    now=timezone.now(); game=attempt.game
    assignment=attempt.assignment
    if not assignment.active or not game.active or not (assignment.target_profile_id==p.id or assignment.target_group_id in set(p.groups.filter(programme=game.programme_id).values_list('id',flat=True))):
        return ok({'detail':'This game assignment is no longer active for you.'},403)
    if _game_has_ended(game, assignment, now):
        attempt.status='rejected'; attempt.save(update_fields=['status']); return ok({'detail':'This game has ended.'},400)
    result=body.get('result') if isinstance(body.get('result'),dict) else {}
    try:
        raw_score, unit, performance=score_attempt(game.kind,attempt.challenge_data,result)
    except (TypeError,ValueError) as exc:
        return ok({'detail':str(exc)},400)
    duration=body.get('durationMs')
    try: duration_int=max(0,min(300000,int(duration))) if duration is not None else None
    except (TypeError,ValueError): duration_int=None
    # For timed games, reject impossible wall-clock claims. Typing also has a bounded duration in the engine.
    elapsed=max(0,int((now-attempt.started_at).total_seconds()*1000))
    if game.kind=='reaction':
        if elapsed < 50:return ok({'detail':'Reaction attempt was completed too quickly to be valid.'},400)
        if duration_int is not None and duration_int > elapsed + 100:return ok({'detail':'Reaction timing is inconsistent with the attempt window.'},400)
    if game.kind=='typing' and duration_int is not None and duration_int > elapsed + 5000:return ok({'detail':'Typing duration does not match the attempt window.'},400)
    if not rate_limit(f'game-submit:{p.id}',30,3600):return ok({'detail':'Too many game submissions. Please try again later.'},429)
    finish_requested=bool(body.get('finish'))
    with transaction.atomic():
        assignment=GameAssignment.objects.select_for_update().select_related('game').get(pk=assignment.pk)
        attempt=GameAttempt.objects.select_for_update().get(pk=attempt.pk)
        if attempt.status!='started':return ok({'detail':'This attempt has already been completed.'},409)
        if assignment.completed_at is not None:
            attempt.status='rejected'; attempt.save(update_fields=['status'])
            return ok({'detail':'This game is already finished.','attemptsRemaining':0,'finalAttempt':True},409)
        if GameAttempt.objects.filter(
            profile=p,game=game,assignment=assignment,xp_awarded__gt=0,
        ).exclude(pk=attempt.pk).exists():
            return ok({'detail':'This game assignment already contains XP awards from an earlier scoring version. Ask staff to reassign it before submitting another round.'},409)
        # Count completed rounds before committing this attempt. The assignment lock
        # prevents two concurrent submissions from both consuming the last round.
        consumed_attempts=GameAttempt.objects.filter(profile=p,game=game,assignment=assignment,started_at__gte=assignment.assigned_at).count()
        if consumed_attempts > int(game.retries_per_player or 1):
            attempt.status='rejected'
            attempt.save(update_fields=['status'])
            return ok({'detail':f'No rounds remaining. You used {consumed_attempts} of {game.retries_per_player} rounds.','attemptsUsed':consumed_attempts,'attemptsRemaining':0},400)
        attempts_remaining=max(0,int(game.retries_per_player or 1)-consumed_attempts)
        final_attempt=attempts_remaining==0 or finish_requested
        early_completed=final_attempt and attempts_remaining>0
        attempt.status='completed'; attempt.raw_score=float(raw_score); attempt.score_unit=unit; attempt.performance=round(float(performance),2); attempt.xp_awarded=0; attempt.completed_at=now; attempt.client_duration_ms=duration_int
        attempt.save(update_fields=['status','raw_score','score_unit','performance','xp_awarded','completed_at','client_duration_ms'])
        attempt_xp=game_specific_xp(game.kind,float(raw_score),game.game_config,game.score_ranges,game.xp_reward)
        awarded_xp=0
        selected_attempt=None
        selected_performance=None
        completed_attempts=list(GameAttempt.objects.select_for_update().filter(
            profile=p,game=game,assignment=assignment,started_at__gte=assignment.assigned_at,status='completed'
        ).order_by('started_at','id'))
        if final_attempt and completed_attempts:
            selected_attempt=_selected_benchmark_attempt(game, completed_attempts)
            awarded_xp=game_specific_xp(
                game.kind,float(selected_attempt.raw_score or 0),game.game_config,game.score_ranges,game.xp_reward
            )
            selected_attempt.xp_awarded=awarded_xp
            selected_attempt.save(update_fields=['xp_awarded'])
            if awarded_xp>0:
                award_xp(target=p,actor=request.user,amount=awarded_xp,source='benchmark-game',reason=f'Game: {game.title}',notify=False,programme=game.programme)
            selected_performance=float(selected_attempt.performance or 0)
        if final_attempt:
            assignment.completed_at=now
            assignment.save(update_fields=['completed_at'])
            attempts_remaining=0
        progress=_benchmark_progress(game, completed_attempts, selected_attempt)
        AuditLog.objects.create(actor=request.user,action='benchmark_game_completed',target=str(p.id),detail={
            'attemptId':str(attempt.id),'gameId':game.id,'rawScore':float(raw_score),'unit':unit,
            'performance':round(float(performance),2),'xp':awarded_xp,'attemptXp':attempt_xp,
            'finalAttempt':final_attempt,'earlyCompleted':early_completed,'scoringPolicy':game.scoring_policy,
            'selectedAttemptId':str(selected_attempt.id) if selected_attempt else None,
            'selectedPerformance':selected_performance,
        })
    message=(f'{awarded_xp} XP awarded.' if awarded_xp else ('No XP awarded.' if final_attempt else f'Attempt recorded: {attempt_xp} XP scored this attempt. Final XP is awarded after your final attempt.'))
    return ok({'attemptId':str(attempt.id),'score':round(float(raw_score),2),'scoreUnit':unit,'performance':round(float(performance),2),'xp':awarded_xp,'attemptXp':attempt_xp,'attemptsRemaining':attempts_remaining,'finalAttempt':final_attempt,'earlyCompleted':early_completed,'scoringPolicy':game.scoring_policy,'selectedPerformance':round(selected_performance,2) if selected_performance is not None else None,'selectedScore':round(float(selected_attempt.raw_score or 0),2) if selected_attempt else None,'selectedScoreUnit':selected_attempt.score_unit if selected_attempt else None,'message':message,**progress},201)

@require_http_methods(["POST"])
@auth_required
def game_finish(request):
    """End a game early and award XP for the best completed attempt so far."""
    p=require_role(request,['youth'])
    if not p:return ok({'detail':'Forbidden'},403)
    body=parse_json(request) or {}
    try: assignment_id=int(body.get('assignmentId'))
    except (TypeError,ValueError): return ok({'detail':'Invalid game assignment'},400)
    game_id=body.get('gameId'); programme=active_programme_for(p); now=timezone.now()
    qs=GameAssignment.objects.filter(id=assignment_id,active=True,game__programme=programme).filter(
        models.Q(target_profile=p)|models.Q(target_group__members=p,target_group__programme=programme)
    ).select_related('game')
    if game_id not in (None,''):
        try: qs=qs.filter(game_id=int(game_id))
        except (TypeError,ValueError): return ok({'detail':'Invalid game assignment'},400)
    assignment=qs.first()
    if not assignment:return ok({'detail':'This game is not assigned to you.'},403)
    game=assignment.game
    if game.kind not in GAME_TYPES:return ok({'detail':'This game type is not playable.'},400)
    if _game_has_ended(game, assignment, now):return ok({'detail':'This game has ended.'},400)
    if not rate_limit(f'game-finish:{p.id}',30,3600):return ok({'detail':'Too many game submissions. Please try again later.'},429)
    with transaction.atomic():
        assignment=GameAssignment.objects.select_for_update().select_related('game').get(pk=assignment.pk)
        attempts_qs=GameAttempt.objects.filter(profile=p,game=game,assignment=assignment,started_at__gte=assignment.assigned_at)
        completed=list(attempts_qs.filter(status='completed').order_by('started_at','id'))
        already_finalized=assignment.completed_at is not None
        if not already_finalized and attempts_qs.filter(xp_awarded__gt=0).exists():
            return ok({'detail':'This game assignment already contains XP awards from an earlier scoring version. Ask staff to reassign it before finishing.'},409)
        selected=_selected_benchmark_attempt(game, completed) if completed else None
        if already_finalized:
            awarded=int(attempts_qs.aggregate(total=models.Sum('xp_awarded'))['total'] or 0)
        else:
            GameAttempt.objects.filter(
                profile=p,game=game,assignment=assignment,status='started'
            ).update(status='rejected')
            awarded=0
            if selected:
                awarded=game_specific_xp(game.kind,float(selected.raw_score or 0),game.game_config,game.score_ranges,game.xp_reward)
                selected.xp_awarded=awarded
                selected.save(update_fields=['xp_awarded'])
                if awarded>0:
                    award_xp(target=p,actor=request.user,amount=awarded,source='benchmark-game',reason=f'Game: {game.title}',notify=False,programme=game.programme)
            assignment.completed_at=now
            assignment.save(update_fields=['completed_at'])
            AuditLog.objects.create(actor=request.user,action='benchmark_game_finished',target=str(p.id),detail={
                'gameId':game.id,'assignmentId':assignment.id,'returnedXp':awarded,
                'selectedAttemptId':str(selected.id) if selected else None,
                'completedAttempts':len(completed),'earlyCompleted':True,
                'scoringPolicy':game.scoring_policy,
            })
        progress=_benchmark_progress(game, completed, selected)
        score=round(float(selected.raw_score or 0),2) if selected else 0
        performance=round(float(selected.performance or 0),2) if selected else 0
        return ok({
            'attemptId':str(selected.id) if selected else None,
            'score':score,'scoreUnit':(selected.score_unit if selected and selected.score_unit else GAME_TYPES[game.kind].get('unit','')),
            'performance':performance,'xp':awarded,'attemptXp':0,
            'attemptsRemaining':0,'finalAttempt':True,'earlyCompleted':True,
            'scoringPolicy':game.scoring_policy,'alreadyCompleted':already_finalized,
            'selectedPerformance':performance if selected else None,
            'selectedScore':round(float(selected.raw_score or 0),2) if selected else None,
            'selectedScoreUnit':selected.score_unit if selected else None,
            'message':f'{awarded} XP awarded.' if awarded else 'Game finished. No XP awarded.',
            **progress,
        })

@require_http_methods(["GET","POST","PATCH","DELETE"])
@auth_required
def skills(request):
    actor=profile_for(request); programme=active_programme_for(actor)
    if not programme:return ok({"detail":"No active programme"},400)
    if request.method=="GET":
        qs=Skill.objects.filter(active=True).filter(models.Q(programme=programme)|models.Q(programme__isnull=True)).order_by('id')
        if actor.role in {'worker','admin'}:
            qs=Skill.objects.filter(active=True,programme=programme).order_by('id')
        def serialize(skill, target=None):
            ps=ProfileSkill.objects.filter(profile=target,skill=skill).first() if target else None
            milestones=list(skill.milestone_records.order_by('order','id'))
            return {'id':skill.id,'name':skill.name,'description':skill.description,'activity_url':skill.activity_url,'xp_reward':skill.xp_reward,'progress':max(0,min(100,int(ps.progress))) if ps else 0,'completed':bool(ps.completed) if ps else False,'completedMilestones':(ps.completed_milestones if ps and isinstance(ps.completed_milestones,list) else []),'milestones':[{'id':m.id,'name':m.name,'progress':m.progress,'xp':m.xp,'rewardId':m.reward_id,'reward':m.reward.name if m.reward_id else ''} for m in milestones]}
        if actor.role=='youth':
            assigned_ids=set(SkillAssignment.objects.filter(active=True).filter(models.Q(target_profile=actor)|models.Q(target_group__members=actor,target_group__programme=programme)).values_list('skill_id',flat=True))
            return ok({'items':[serialize(x,actor) for x in qs if x.id in assigned_ids]})

        progress_target = None
        requested_profile_id = request.GET.get('profileId')
        if requested_profile_id:
            try:
                progress_target = profiles_in_programme(programme).get(
                    id=int(requested_profile_id)
                )
            except (TypeError, ValueError, Profile.DoesNotExist):
                return ok({'detail': 'Young person not found'}, 404)

        rewards = list(
            Reward.objects.filter(programme=programme, active=True)
            .order_by('name')
            .values('id', 'name')
        )
        youth_profiles = profiles_in_programme(programme).order_by('gamertag')
        assigned_skill_rows = (
            SkillAssignment.objects.filter(active=True, skill__in=qs)
            .filter(
                models.Q(target_profile__in=youth_profiles)
                | models.Q(
                    target_group__members__in=youth_profiles,
                    target_group__programme=programme,
                )
            )
            .values_list(
                'target_profile_id',
                'target_group__members__id',
                'skill_id',
            )
            .distinct()
        )
        assigned_by_profile = {}
        for direct_profile_id, group_member_id, skill_id in assigned_skill_rows:
            for profile_id in (direct_profile_id, group_member_id):
                if profile_id is not None:
                    assigned_by_profile.setdefault(profile_id, set()).add(skill_id)

        return ok({
            'items': [serialize(x, progress_target) for x in qs],
            'youth': [
                {
                    'id': p.id,
                    'name': p.gamertag,
                    'skillIds': sorted(assigned_by_profile.get(p.id, set())),
                }
                for p in youth_profiles
            ],
            'groups': [
                {'id': g.id, 'name': g.name}
                for g in Group.objects.filter(programme=programme).order_by('name')
            ],
            'rewards': rewards,
        })
    if actor.role not in {'worker','admin'}: return ok({'detail':'Forbidden'},403)
    body=parse_json(request) or {}; sid=body.get('id')
    if request.method=='DELETE':
        try: skill=Skill.objects.get(id=int(sid),programme=programme,active=True)
        except (TypeError,ValueError,Skill.DoesNotExist): return ok({'detail':'Skill not found'},404)
        skill.active=False; skill.save(update_fields=['active']); SkillAssignment.objects.filter(skill=skill,active=True).update(active=False)
        AuditLog.objects.create(actor=request.user,action='skill_deleted',target=str(skill.id),detail={})
        programme.save(update_fields=['updated_at'])
        return ok({'ok':True})
    try: skill=Skill.objects.get(id=int(sid),programme=programme) if sid is not None else None
    except (TypeError,ValueError,Skill.DoesNotExist): return ok({'detail':'Skill not found'},404)
    name=str(body.get('name','')).strip()[:100]; description=str(body.get('description','')).strip()[:240]
    activity_url=str(body.get('activity_url','')).strip()[:500]
    if activity_url and not activity_url.startswith(('https://','http://')): return ok({'detail':'Activity URL must start with http:// or https://'},400)
    if not name:return ok({'detail':'Skill name is required'},400)
    try: xp_reward=max(0,min(5000,int(body.get('xp_reward',50))))
    except (TypeError,ValueError):return ok({'detail':'Invalid XP reward'},400)
    raw=body.get('milestones',[])
    if not isinstance(raw,list):return ok({'detail':'Milestones must be a list'},400)
    clean=[]; seen_progress=set(); last=-1
    for item in raw:
        if not isinstance(item,dict):return ok({'detail':'Each milestone must be an object'},400)
        mname=str(item.get('name','')).strip()[:100]
        try: progress=int(item.get('progress',item.get('percent',0))); mxp=int(item.get('xp',0))
        except (TypeError,ValueError):return ok({'detail':'Invalid milestone values'},400)
        if not mname or progress<1 or progress>100 or progress<=last or progress in seen_progress or mxp<0 or mxp>5000:return ok({'detail':'Milestones must have unique ascending progress values from 1 to 100 and XP from 0 to 5000'},400)
        reward_id=item.get('rewardId'); reward=None
        if reward_id not in (None,''):
            try: reward=Reward.objects.get(id=int(reward_id),programme=programme,active=True)
            except (TypeError,ValueError,Reward.DoesNotExist): return ok({'detail':'Milestone reward not found'},400)
        clean.append({'name':mname,'progress':progress,'xp':mxp,'reward':reward}); seen_progress.add(progress); last=progress
    if skill is None: skill=Skill.objects.create(programme=programme,name=name,description=description,xp_reward=xp_reward,active=True,activity_url=activity_url)
    else: skill.name=name; skill.description=description; skill.activity_url=activity_url; skill.xp_reward=xp_reward; skill.active=True; skill.save(update_fields=['name','description','activity_url','xp_reward','active'])
    skill.milestone_records.all().delete()
    for i,m in enumerate(clean): SkillMilestone.objects.create(skill=skill,name=m['name'],progress=m['progress'],xp=m['xp'],reward=m['reward'],order=i)
    AuditLog.objects.create(actor=request.user,action='skill_configured',target=str(skill.id),detail={'name':skill.name,'milestones':len(clean)})
    programme.save(update_fields=['updated_at'])
    return ok({'skill':{'id':skill.id,'name':skill.name,'description':skill.description,'activity_url':skill.activity_url,'xp_reward':skill.xp_reward,'milestones':[{'id':m.id,'name':m.name,'progress':m.progress,'xp':m.xp,'rewardId':m.reward_id,'reward':m.reward.name if m.reward_id else ''} for m in skill.milestone_records.all()]}},201 if sid is None else 200)

@require_http_methods(["POST","DELETE"])
@auth_required
def skill_assign(request):
    actor=require_role(request,['worker','admin'])
    if not actor:return ok({'detail':'Forbidden'},403)
    programme=active_programme_for(actor); body=parse_json(request) or {}
    if request.method=='DELETE':
        try: assignment=SkillAssignment.objects.get(id=int(body.get('id')),skill__programme=programme)
        except (TypeError,ValueError,SkillAssignment.DoesNotExist):return ok({'detail':'Skill assignment not found'},404)
        assignment.active=False; assignment.save(update_fields=['active'])
        programme.save(update_fields=['updated_at'])
        return ok({'ok':True})
    try: skill=Skill.objects.get(id=int(body.get('skillId')),programme=programme,active=True)
    except (TypeError,ValueError,Skill.DoesNotExist):return ok({'detail':'Skill not found'},404)
    profile_id=body.get('profileId'); group_id=body.get('groupId')
    if bool(profile_id)==bool(group_id):return ok({'detail':'Choose exactly one young person or group'},400)
    if profile_id:
        try: target=profiles_in_programme(programme).get(id=int(profile_id))
        except (TypeError,ValueError,Profile.DoesNotExist):return ok({'detail':'Young person not found'},404)
        a,_=SkillAssignment.objects.update_or_create(skill=skill,target_profile=target,defaults={'target_group':None,'assigned_by':request.user,'active':True})
        create_notification(profile=target,title='New skill assigned',body=f'{skill.name} has been added to your Skills.',kind='skill',url='/skills')
    else:
        try: target=Group.objects.get(id=int(group_id),programme=programme)
        except (TypeError,ValueError,Group.DoesNotExist):return ok({'detail':'Group not found'},404)
        a,_=SkillAssignment.objects.update_or_create(skill=skill,target_group=target,defaults={'target_profile':None,'assigned_by':request.user,'active':True})
        for member in target.members.filter(id__in=profiles_in_programme(programme).filter(user__is_active=True).values('id')):
            ProfileSkill.objects.get_or_create(profile=member,skill=skill)
            create_notification(profile=member,title='New skill assigned',body=f'{skill.name} has been added to your Skills.',kind='skill',url='/skills')
    programme.save(update_fields=['updated_at'])
    return ok({'ok':True,'assignmentId':a.id})

@require_http_methods(["POST"])
@auth_required
def skill_progress(request):
    actor=profile_for(request)
    if not actor or actor.role not in {'youth','worker','admin'}:return ok({'detail':'Forbidden'},403)
    body=parse_json(request) or {}
    try: skill=Skill.objects.get(id=int(body.get('skillId')),active=True)
    except (TypeError,ValueError,Skill.DoesNotExist):return ok({'detail':'Skill not found'},404)
    programme=active_programme_for(actor)
    if not programme:return ok({'detail':'No active programme'},400)
    if skill.programme_id not in (None,programme.id):return ok({'detail':'Skill is outside your programme'},403)
    if actor.role=='youth':
        target=actor
        assigned=SkillAssignment.objects.filter(skill=skill,active=True).filter(models.Q(target_profile=target)|models.Q(target_group__members=target,target_group__programme=programme)).exists()
    else:
        try: target=profiles_in_programme(programme).get(id=int(body.get('profileId')))
        except (TypeError,ValueError,Profile.DoesNotExist):return ok({'detail':'Young person not found'},404)
        assigned=SkillAssignment.objects.filter(skill=skill,active=True).filter(models.Q(target_profile=target)|models.Q(target_group__members=target,target_group__programme=programme)).exists()
    if not assigned:return ok({'detail':'This skill has not been assigned to this young person or their group'},403)
    try: progress=max(0,min(100,int(body.get('progress',0))))
    except (TypeError,ValueError):return ok({'detail':'Invalid progress'},400)
    ps,_=ProfileSkill.objects.get_or_create(profile=target,skill=skill)
    completed=set(int(x) for x in (ps.completed_milestones or []) if str(x).isdigit()); newly=[]
    for milestone in skill.milestone_records.order_by('order','id'):
        if progress>=milestone.progress and milestone.id not in completed: completed.add(milestone.id); newly.append(milestone)
    was_completed=bool(ps.completed)
    ps.progress=progress; ps.completed=progress>=100; ps.completed_milestones=sorted(completed); ps.save()
    target.save(update_fields=['updated_at'])
    if ps.completed and not was_completed:
        create_notification(profile=target,title='Skill completed!',body=f'{skill.name} is complete. Great work!',kind='achievement',url='/activity')
    awarded=[]
    for m in newly:
        if m.xp: award_xp(target=target,actor=request.user,amount=m.xp,source='skill-milestone',reason=f'Skill: {skill.name} — {m.name}',programme=programme)
        if m.reward_id:
            RewardAssignment.objects.update_or_create(
                reward=m.reward, target_profile=target,
                defaults={'assigned_by':request.user, 'active':True, 'awards_remaining':m.reward.awards},
            )
            create_notification(profile=target,title='Milestone reward unlocked',body=f'{m.reward.name} is now available.',kind='reward',url='/rewards')
        awarded.append({'id':m.id,'name':m.name,'xp':m.xp,'rewardId':m.reward_id,'reward':m.reward.name if m.reward_id else ''})
    return ok({'progress':ps.progress,'completed':ps.completed,'completedMilestones':sorted(completed),'awarded':awarded})

@require_http_methods(["GET"])
@auth_required
def profile_avatar_image(request, profile_id):
    actor=profile_for(request)
    try: target=Profile.objects.get(id=int(profile_id),role='youth') if actor.role in {'worker','admin'} else Profile.objects.get(id=int(profile_id),role='youth',user__is_active=True)
    except (TypeError,ValueError,Profile.DoesNotExist): return ok({'detail':'Avatar not found'},404)
    if actor.role=='youth' and actor.id!=target.id:
        shares_group=Group.objects.filter(members=actor).filter(members=target).exists()
        if not shares_group:return ok({'detail':'Forbidden'},403)
    if not target.avatar_image or not target.avatar_image.storage.exists(target.avatar_image.name):return ok({'detail':'Avatar not found'},404)
    return FileResponse(target.avatar_image.open('rb'),content_type='image/jpeg' if target.avatar_image.name.lower().endswith(('.jpg','.jpeg')) else 'image/png')

@require_http_methods(["GET"])
def rewards(request):
    p = require_role(request, ['youth'])
    if not p:
        return ok({'detail': 'Forbidden'}, 403)
    programme=active_programme_for(p)
    if not programme:
        return ok({'detail':'No active programme'},400)
    now=timezone.now()
    qs=Reward.objects.filter(programme=programme,active=True).filter(models.Q(start_at__isnull=True)|models.Q(start_at__lte=now)).filter(models.Q(end_at__isnull=True)|models.Q(end_at__gte=now))
    items=[]
    for r in qs:
        awards=fresh_reward_inventory(r)
        available=sum(max(0,int(a.get('remaining',a.get('quantity',1)) or 0)) for a in awards if isinstance(a,dict) and a.get('available',True) and str(a.get('name','')).strip())
        # Prefer the direct assignment created for this player. Group
        # assignments remain supported as a fallback.
        assignment=RewardAssignment.objects.filter(
            reward=r,active=True,target_profile=p
        ).order_by('-assigned_at','-pk').first()
        if not assignment:
            assignment=RewardAssignment.objects.filter(
                reward=r,active=True,target_group__members=p,target_group__programme=programme
            ).order_by('-assigned_at','-pk').first()
        if assignment and assignment.parent_assignment_id:
            parent_is_valid = RewardAssignment.objects.filter(
                pk=assignment.parent_assignment_id, active=True,
                target_group__members=p, target_group__programme=programme,
            ).exists()
            if not parent_is_valid:
                assignment = None

        # A previous claim consumes only its own assignment, not future
        # assignments of the same reward. Each assignment owns its own stock.
        if assignment and not ScratchClaim.objects.filter(reward_assignment=assignment, profile=p).exists():
            inventory = assignment.awards_remaining if isinstance(assignment.awards_remaining, list) else awards
            available = sum(
                max(0, int(a.get('remaining', a.get('quantity', 1)) or 0))
                for a in inventory
                if isinstance(a, dict) and a.get('available', True) and str(a.get('name', '')).strip()
            )
            if available or int(r.fallback_xp or 0) > 0:
                # The prize description, internal inventory and award count stay
                # hidden until the young person scratches the card.
                items.append({'id':r.id,'name':r.name,'fallbackXp':r.fallback_xp,'end_at':r.end_at})
    rung_grants = list(
        LevelAwardGrant.objects.filter(profile=p, programme=programme)
        .select_related('rung', 'reward', 'profile', 'reviewed_by', 'fulfilled_by')
        .order_by('-created_at', '-id')[:100]
    )
    scratch_awards = []
    for claim in ScratchClaim.objects.filter(
        profile=p, reward__programme=programme,
    ).select_related('reward', 'fulfillment').order_by('-claimed_at', '-id')[:100]:
        fulfillment = getattr(claim, 'fulfillment', None) if claim.award_type != 'xp' else None
        status = 'credited' if claim.award_type == 'xp' else (
            fulfillment.status if fulfillment else 'pending'
        )
        row = {
            'id': claim.id,
            'rewardId': claim.reward_id,
            'rewardName': claim.reward.name if claim.reward_id else '',
            'awardName': claim.award_name,
            'awardType': claim.award_type,
            'amount': int(claim.amount or 0),
            'status': status,
            'claimedAt': claim.claimed_at.isoformat() if claim.claimed_at else None,
        }
        # A QR/text prize stays secret until staff have approved/completed the
        # fulfilment. Its raw value is never returned while pending.
        if (
            claim.award_type in {'qr', 'text'}
            and status == 'fulfilled' and claim.award_value
        ):
            row['awardValue'] = claim.award_value
        scratch_awards.append(row)
    return ok({
        'items': items,
        'rungAwards': [youth_grant_payload(grant) for grant in rung_grants],
        'rungAwardsPendingCount': sum(1 for grant in rung_grants if grant.status == 'pending'),
        'scratchAwards': scratch_awards,
    })

@require_http_methods(["POST"])
@auth_required
def scratch_claim(request):
    p=require_role(request,['youth'])
    if not p:return ok({'detail':'Forbidden'},403)
    body=parse_json(request) or {}
    try: rid=int(body.get('rewardId'))
    except (TypeError,ValueError): return ok({'detail':'Invalid scratch card'},400)
    now=timezone.now()
    programme=active_programme_for(p)
    if not programme:
        return ok({'detail':'No active programme'},400)
    with transaction.atomic():
        reward=(Reward.objects.select_for_update()
            .filter(pk=rid,programme=programme,active=True)
            .filter(models.Q(start_at__isnull=True)|models.Q(start_at__lte=now))
            .filter(models.Q(end_at__isnull=True)|models.Q(end_at__gte=now)).first())
        if not reward:return ok({'detail':'Scratch card is not active'},400)
        assignment=RewardAssignment.objects.select_for_update(of=("self",)).filter(
            reward=reward,active=True,target_profile=p
        ).order_by('-assigned_at','-pk').first()
        if not assignment:
            assignment=RewardAssignment.objects.select_for_update(of=("self",)).filter(
                reward=reward,active=True,target_group__members=p,target_group__programme=programme
            ).order_by('-assigned_at','-pk').first()

        if not assignment:
            return ok({'detail':'This scratch card is not assigned to you or your group'},403)
        if assignment.parent_assignment_id:
            parent_is_valid = RewardAssignment.objects.select_for_update().filter(
                pk=assignment.parent_assignment_id, active=True,
                target_group__members=p, target_group__programme=programme,
            ).exists()
            if not parent_is_valid:
                assignment.active = False
                assignment.save(update_fields=['active'])
                return ok({'detail':'Your group scratch-card assignment is no longer active for you.'},403)
        if assignment.target_group_id and not ScratchClaim.objects.filter(reward_assignment=assignment, profile=p).exists():
            # Group awards are one entitlement per member. Materialize a personal
            # assignment so one member's scratch cannot consume another member's stock.
            personal, _ = RewardAssignment.objects.get_or_create(
                reward=reward, target_profile=p, active=True,
                defaults={
                    'assigned_by': assignment.assigned_by,
                    'parent_assignment': assignment,
                    'awards_remaining': fresh_reward_inventory(reward),
                },
            )
            assignment = RewardAssignment.objects.select_for_update().get(pk=personal.pk)
        if ScratchClaim.objects.filter(reward_assignment=assignment,profile=p).exists():
            return ok({'detail':'You have already claimed this assignment'},409)
        awards = assignment.awards_remaining if isinstance(assignment.awards_remaining, list) else fresh_reward_inventory(reward)
        available=[]
        for a in awards:
            if not isinstance(a,dict) or not a.get('available',True) or not str(a.get('name','')).strip(): continue
            try: remaining=int(a.get('remaining', a.get('quantity', 1)) or 0)
            except (TypeError,ValueError): remaining=0
            if remaining>0: available.append(a)
        award_type='xp'
        award_value=''
        if not available:
            amount=max(0,int(reward.fallback_xp or 0))
            if amount <= 0:return ok({'detail':'This scratch card has no awards remaining'},409)
            award_name='XP points'
        else:
            weighted=[]
            total_weight=0
            for candidate in available:
                try: weight=max(1,min(100,int(candidate.get('weightage',candidate.get('weight',1)) or 1)))
                except (TypeError,ValueError): weight=1
                try: remaining=max(1,int(candidate.get('remaining', candidate.get('quantity', 1)) or 0))
                except (TypeError,ValueError): remaining=1
                total_weight += remaining * weight
                weighted.append((candidate,total_weight))
            pick=secrets.randbelow(total_weight)+1
            award=next(candidate for candidate,cumulative in weighted if pick <= cumulative)
            award_name=str(award.get('name','Reward'))[:120]
            award_type=str(award.get('type') or '').strip().lower()
            try: amount=max(0,int(award.get('xp',0) or 0))
            except (TypeError,ValueError): amount=0
            if not award_type:
                award_type='xp' if amount > 0 else 'other'
            if award_type not in {'xp','physical','voucher','qr','text','other'}: award_type='other'
            if award_type != 'xp':
                award_value=str(award.get('value','')).strip()[:500]
            award['remaining']=max(0,int(award.get('remaining', award.get('quantity', 1)) or 0)-1)
            assignment.awards_remaining = awards
            assignment.save(update_fields=['awards_remaining'])
        if assignment.awards_remaining is None:
            assignment.awards_remaining = awards
            assignment.save(update_fields=['awards_remaining'])
        claim=ScratchClaim.objects.create(reward=reward,profile=p,reward_assignment=assignment,award_name=award_name,award_type=award_type,award_value=award_value,amount=amount)
        if award_type=='xp' and amount:
            award_xp(target=p,actor=request.user,amount=amount,source='scratch-card',reason=f'Scratch card: {award_name}',notify=False,programme=programme)
        reward_title='Scratch card reward'
        if award_type=='xp' and amount:
            reward_body=f'{award_name} · +{amount} XP'
        elif award_type in {'qr','text'}:
            reward_body=f'{award_name} is waiting for staff approval.'
        else:
            reward_body=f'{award_name} is waiting for a youth worker to approve and hand over.'
        # If the assignment notification has not been shown yet, turn that pending
        # event into the actual revealed reward instead of creating two popups for
        # the same scratch-card journey. If it was already delivered, the claim is
        # a genuinely new event and gets its own notification.
        notification=(p.notifications.filter(
            popup_delivered_at__isnull=True, kind='reward', title='New reward available',
            body__startswith=f'{reward.name} is now available.'
        ).order_by('-created_at','-id').first())
        if notification:
            notification.title=reward_title
            notification.body=reward_body[:300]
            notification.url='/rewards'
            notification.save(update_fields=['title','body','url'])
        else:
            notification=create_notification(profile=p,title=reward_title,body=reward_body,kind='reward',url='/rewards')
        AuditLog.objects.create(actor=request.user,action='scratch_award_claimed',target=str(p.id),detail={'rewardId':reward.id,'claimId':claim.id,'award':award_name,'awardType':award_type,'amount':amount})
        if award_type != 'xp':
            RewardFulfillment.objects.create(claim=claim)
    status='pending' if award_type != 'xp' else None
    if award_type == 'xp':
        message=f'{award_name} revealed and {amount} XP was added automatically.'
    elif award_type in {'qr','text'}:
        message=f'{award_name} is waiting for staff approval before its value can be viewed.'
    else:
        message=f'{award_name} is waiting for a youth worker to approve and hand over.'
    return ok({'claimId':claim.id,'award':award_name,'awardType':award_type,'amount':amount,'fulfillmentStatus':status,'approvalRequired':award_type != 'xp','message':message,'notificationId':notification.id if notification else None},201)

def drawing_xp_for_accuracy(game, accuracy):
    from core.game_engine import validate_drawing_ranges
    ranges, error = validate_drawing_ranges(game.score_ranges)
    if error:
        return 0
    for rule in ranges:
        if rule['min'] <= int(accuracy) <= rule['max']:
            return rule['xp']
    return 0


@require_http_methods(["POST"])
@auth_required
def drawing_submit(request):
    """Score drawing strokes only. No image/file data is accepted or stored."""
    p=profile_for(request)
    if not p or p.role!="youth": return ok({"detail":"Forbidden"},403)
    body=parse_json(request) or {}
    client_request_id=str(body.get('clientRequestId','')).strip()[:64] or None
    if client_request_id:
        existing=DrawingSubmission.objects.filter(profile=p,client_request_id=client_request_id).first()
        if existing:
            game = existing.game
            if game is None:
                return ok({'id':str(existing.id),'status':existing.status,'score':existing.score,'attemptsRemaining':0,'finalAttempt':True,'message':'Drawing already recorded.','alreadyCompleted':True})
            existing_assignment = existing.assignment if existing.assignment_id else None
            attempts_qs = DrawingSubmission.objects.filter(
                profile=p, game=game, assignment=existing_assignment
            ) if existing_assignment else DrawingSubmission.objects.filter(
                profile=p, game=game, created_at__gte=existing.created_at
            )
            attempts_used = attempts_qs.count()
            retries = int(game.retries_per_player or 1)
            remaining = max(0, retries - attempts_used)
            finalized = (existing_assignment is not None and existing_assignment.completed_at is not None) or remaining == 0
            awarded_total = int(attempts_qs.aggregate(total=models.Sum('xp_awarded'))['total'] or 0)
            completed_existing = list(attempts_qs.order_by('created_at','id'))
            selected_existing = _selected_drawing_submission(game, completed_existing) if finalized else None
            return ok({
                'id':str(existing.id), 'status':existing.status, 'score':existing.accuracy,
                'accuracy':existing.accuracy, 'attemptXp':drawing_xp_for_accuracy(game, existing.accuracy),
                'xp':awarded_total, 'awardedXp':awarded_total,
                'selectedScore':selected_existing.accuracy if selected_existing else None,
                'attemptsUsed':attempts_used, 'attemptsRemaining':0 if finalized else remaining,
                'finalAttempt':finalized, 'earlyCompleted':finalized and remaining>0,
                'scoringPolicy':game.scoring_policy,
                'message':f'{awarded_total} XP awarded.' if awarded_total else ('Game finished. No XP awarded.' if finalized else 'No XP awarded yet.'),
                'alreadyCompleted':True,
                **_drawing_progress(game, completed_existing, selected_existing),
            })
    strokes=body.get("strokes")
    if not isinstance(strokes,list) or not strokes or len(strokes)>12:
        return ok({"detail":"Please draw the target shape before submitting."},400)
    points=[]
    for stroke in strokes:
        if not isinstance(stroke,list) or len(stroke)<2 or len(stroke)>1500: continue
        clean=[]
        for point in stroke:
            if not isinstance(point,(list,tuple)) or len(point)!=2: continue
            try: x=float(point[0]); y=float(point[1])
            except (TypeError,ValueError): continue
            if not (0<=x<=1000 and 0<=y<=800): continue
            clean.append((x,y))
        if len(clean)>=2: points.append(clean)
    flat=[pt for stroke in points for pt in stroke]
    if len(flat)<8 or len(flat)>6000: return ok({"detail":"The drawing is too simple or too large to score."},400)
    if body.get('preview') is True:
        if not rate_limit(f'drawing-preview:{p.id}',60,60): return ok({'detail':'Preview is updating too quickly. Please pause briefly.'},429)
    elif not rate_limit(f'drawing:{p.id}',20,3600):
        return ok({'detail':'Too many drawing submissions. Try again later.'},429)
    programme=active_programme_for(p); now=timezone.now(); game_id=body.get('gameId')
    game_filter={'game__id':game_id} if game_id else {}
    assignment_id=body.get('assignmentId')
    assignment_filter={'id':assignment_id} if assignment_id not in (None, '') else {}
    assignment=GameAssignment.objects.filter(active=True,game__programme=programme,game__kind='drawing',**game_filter,**assignment_filter).filter(
        models.Q(target_profile=p) | models.Q(target_group__members=p, target_group__programme=programme)
    ).filter(models.Q(game__start_at__isnull=True)|models.Q(game__start_at__lte=now)).filter(models.Q(game__end_at__isnull=True)|models.Q(game__end_at__gte=now)).filter(models.Q(due_at__isnull=True)|models.Q(due_at__gte=now)).filter(models.Q(game__due_at__isnull=True)|models.Q(game__due_at__gte=now)).select_related('game').order_by('-target_profile_id','-assigned_at','-id').first()
    if not assignment:return ok({'detail':'The selected drawing game has not been assigned to you or your group, or is outside its active time.'},403)
    if assignment.completed_at is not None:return ok({'detail':'This drawing game is already finished.','attemptsRemaining':0,'finalAttempt':True},409)
    attempts=DrawingSubmission.objects.filter(profile=p,game=assignment.game,assignment=assignment).count()
    # Allow submission any time; if all retries are used the attempt will be
    # treated as the final score‑cash‑out.  The inside‑transaction check also
    # permits this but marks the attempt final.
    if DrawingSubmission.objects.filter(
        profile=p,game=assignment.game,assignment=assignment,xp_awarded__gt=0,
    ).exists():
        return ok({'detail':'This drawing assignment already contains XP awards from an earlier scoring version. Ask staff to reassign it before drawing again.'},409)

    # Normalize the user's strokes into a 0..1 coordinate space while preserving shape.
    minx=min(x for x,_ in flat); maxx=max(x for x,_ in flat); miny=min(y for _,y in flat); maxy=max(y for _,y in flat)
    bw=maxx-minx; bh=maxy-miny
    if bw<30 or bh<30:return ok({'detail':'Draw a larger, clearer version of the target shape.'},400)
    norm=[((x-minx)/bw,(y-miny)/bh) for x,y in flat]
    aspect=min(bw,bh)/max(bw,bh)

    import math
    def target_points(shape,n=200):
        # Targets are expressed in the same 0..1 bounding-box space as the
        # player's drawing. The previous implementation left an 8% inset on
        # polygon targets, which systematically penalised otherwise accurate
        # triangle/rectangle/polygon drawings.
        if shape=='circle':
            return [(0.5+0.48*math.cos(2*math.pi*i/n),0.5+0.48*math.sin(2*math.pi*i/n)) for i in range(n)]
        if shape=='rectangle':
            corners=[(0.03,0.03),(0.97,0.03),(0.97,0.97),(0.03,0.97)]
        else:
            sides={'triangle':3,'pentagon':5,'hexagon':6}.get(shape,4)
            r=0.48
            corners=[(0.5+r*math.cos(-math.pi/2+i*2*math.pi/sides),0.5+r*math.sin(-math.pi/2+i*2*math.pi/sides)) for i in range(sides)]
        out=[]; per_edge=max(2,n//len(corners))
        for i in range(len(corners)):
            a=corners[i]; b=corners[(i+1)%len(corners)]
            for j in range(per_edge):
                t=j/per_edge; out.append((a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t))
        return out
    target=target_points(assignment.game.shape)
    # Compare geometry without requiring the player's trace to land on a pixel-perfect
    # template. Drawing is intentionally forgiving: a recognisable hand-drawn shape
    # should earn useful XP rather than fail because of small stylus/mouse variation.
    def nearest_score(src,dst,tolerance=0.24):
        total=0.0
        for x,y in src:
            d=min(math.hypot(x-u,y-v) for u,v in dst)
            total += max(0.0,1.0-d/tolerance)
        return total/max(1,len(src))
    closed=math.hypot(norm[0][0]-norm[-1][0],norm[0][1]-norm[-1][1])
    closure=max(0.0,1.0-closed/0.45)
    if assignment.game.shape=='circle':
        # Circle scoring is based primarily on radial consistency around the drawn
        # centre. This makes a nearly circular hand-drawn loop reliably land above
        # the useful-score threshold while still penalising obvious ovals/open arcs.
        cx=sum(x for x,_ in norm)/len(norm); cy=sum(y for _,y in norm)/len(norm)
        radii=[math.hypot(x-cx,y-cy) for x,y in norm]
        mean_r=sum(radii)/len(radii) if radii else 0.0
        variance=(sum((r-mean_r)**2 for r in radii)/len(radii)) if radii else 1.0
        radial_cv=(math.sqrt(variance)/mean_r) if mean_r else 1.0
        radial_score=max(0.0,min(1.0,1.0-radial_cv/0.45))
        angles=sorted((math.atan2(y-cy,x-cx)%(2*math.pi)) for x,y in norm)
        gaps=[(angles[i+1]-angles[i]) for i in range(len(angles)-1)] + ([angles[0]+2*math.pi-angles[-1]] if angles else [2*math.pi])
        coverage_score=max(0.0,min(1.0,1.0-max(gaps)/(2*math.pi)))
        geometry=radial_score*0.60+closure*0.20+coverage_score*0.20
    else:
        forward=nearest_score(norm,target); backward=nearest_score(target,norm)
        shape_score=(forward*0.58+backward*0.42)
        geometry=shape_score*0.82+closure*0.18
        # Bounding-box normalization intentionally removes hand-size differences.
        # Only a rectangle benefits from an aspect check; the other polygon targets
        # are defined by their vertices and should not be penalised for canvas scale.
        if assignment.game.shape=='rectangle':
            expected_aspect=0.88
            aspect_score=max(0.0,1.0-abs(aspect-expected_aspect)*3.0)
            geometry=geometry*0.88+aspect_score*0.12
    accuracy=round(max(0,min(100,geometry*100)))
    if len(points)==1 and len(points[0])<25: accuracy=min(accuracy,35)
    amount=drawing_xp_for_accuracy(assignment.game, accuracy)
    if body.get('preview') is True:
        return ok({'preview':True,'accuracy':accuracy,'xp':amount,'message':f'Estimated match: {accuracy}%'})
    # Store only bounded drawing coordinates; never an image, data URL, filename or path.
    safe_strokes=[[[round(x,2),round(y,2)] for x,y in stroke] for stroke in points]
    selected_score=None
    selected_submission=None
    awarded=0
    finish_requested=bool(body.get('finish'))
    with transaction.atomic():
        locked_assignment=GameAssignment.objects.select_for_update().select_related('game').get(pk=assignment.pk)
        if locked_assignment.completed_at is not None:
            return ok({'detail':'This drawing game is already finished.','attemptsRemaining':0,'finalAttempt':True},409)
        locked_attempts_qs=DrawingSubmission.objects.select_for_update().filter(
            profile=p,game=locked_assignment.game,assignment=locked_assignment
        )
        locked_attempts=locked_attempts_qs.count()
        retries=max(1,int(locked_assignment.game.retries_per_player or 1))
        if locked_attempts_qs.filter(xp_awarded__gt=0).exists():
            return ok({'detail':'This drawing assignment already contains XP awards from an earlier scoring version. Ask staff to reassign it before drawing again.'},409)
        submission=DrawingSubmission.objects.create(
            profile=p,game=locked_assignment.game,assignment=locked_assignment,
            client_request_id=client_request_id,title=f"{locked_assignment.game.shape.title()} drawing",
            stroke_data=safe_strokes,score=accuracy,accuracy=accuracy,xp_awarded=0,
            status='approved',feedback=f'Accuracy {accuracy}% — attempt recorded.'
        )
        attempts_used=locked_attempts+1
        final_attempt=attempts_used>=retries or finish_requested
        attempts_remaining=0 if final_attempt else max(0,retries-attempts_used)
        if final_attempt:
            completed=list(locked_attempts_qs.exclude(pk=submission.pk).order_by('created_at','id'))+[submission]
            selected_submission=_selected_drawing_submission(locked_assignment.game, completed)
            awarded=drawing_xp_for_accuracy(locked_assignment.game,selected_submission.accuracy)
            selected_submission.xp_awarded=awarded
            selected_submission.save(update_fields=['xp_awarded'])
            selected_score=selected_submission.accuracy
            if awarded>0:
                award_xp(target=p,actor=request.user,amount=awarded,source='drawing-game',reason=f'Drawing: {locked_assignment.game.shape.title()} drawing',programme=locked_assignment.game.programme)
            locked_assignment.completed_at=now
            locked_assignment.save(update_fields=['completed_at'])
        drawing_progress=_drawing_progress(
            locked_assignment.game,
            locked_attempts_qs.order_by('created_at','id'),
            selected_submission,
        )
        AuditLog.objects.create(actor=request.user,action="drawing_attempt_completed",target=str(p.id),detail={
            'submissionId':str(submission.id),'attemptXp':amount,'accuracy':accuracy,'gameId':locked_assignment.game_id,
            'assignmentId':locked_assignment.id,'attemptsUsed':attempts_used,'attemptsRemaining':attempts_remaining,
            'finalAttempt':final_attempt,'earlyCompleted':finish_requested and attempts_used<retries,
            'scoringPolicy':locked_assignment.game.scoring_policy,
            'selectedScore':selected_score,'awardedXp':awarded,
        })
    message=(f'{awarded} XP awarded.' if awarded else (f'Drawing recorded: {amount} XP scored this attempt. XP is awarded after your final attempt.' if not final_attempt else 'Drawing recorded. No XP awarded.'))
    return ok({"id":str(submission.id),"status":submission.status,"score":accuracy,"accuracy":accuracy,"attemptXp":amount,"xp":awarded,"awardedXp":awarded,"selectedScore":selected_score,"attemptsUsed":attempts_used,"attemptsRemaining":attempts_remaining,"finalAttempt":final_attempt,"earlyCompleted":finish_requested and attempts_used<retries,"scoringPolicy":locked_assignment.game.scoring_policy,"message":message,**drawing_progress},201)

@require_http_methods(["POST"])
@auth_required
def drawing_finish(request):
    """End a drawing game early using the best submitted drawing so far."""
    p=profile_for(request)
    if not p or p.role!="youth": return ok({"detail":"Forbidden"},403)
    body=parse_json(request) or {}
    programme=active_programme_for(p); now=timezone.now()
    game_filter={'game__id':body.get('gameId')} if body.get('gameId') not in (None,'') else {}
    assignment_filter={'id':body.get('assignmentId')} if body.get('assignmentId') not in (None,'') else {}
    try:
        assignment=GameAssignment.objects.filter(
            active=True,game__programme=programme,game__kind='drawing',**game_filter,**assignment_filter
        ).filter(
            models.Q(target_profile=p)|models.Q(target_group__members=p,target_group__programme=programme)
        ).select_related('game').order_by('-target_profile_id','-assigned_at','-id').first()
    except (TypeError,ValueError):
        return ok({'detail':'Invalid drawing assignment'},400)
    if not assignment:return ok({'detail':'The selected drawing game has not been assigned to you or your group.'},403)
    if _game_has_ended(assignment.game, assignment, now):return ok({'detail':'This game has ended.'},400)
    if not rate_limit(f'drawing-finish:{p.id}',30,3600):return ok({'detail':'Too many requests. Please try again later.'},429)
    with transaction.atomic():
        locked_assignment=GameAssignment.objects.select_for_update().select_related('game').get(pk=assignment.pk)
        game=locked_assignment.game
        submissions_qs=DrawingSubmission.objects.select_for_update().filter(
            profile=p,game=game,assignment=locked_assignment
        ).exclude(status='rejected')
        already_finalized=locked_assignment.completed_at is not None
        if not already_finalized and submissions_qs.filter(xp_awarded__gt=0).exists():
            return ok({'detail':'This drawing assignment already contains XP awards from an earlier scoring version. Ask staff to reassign it before finishing.'},409)
        submissions=list(submissions_qs.order_by('created_at','id'))
        selected=_selected_drawing_submission(game, submissions) if submissions else None
        if already_finalized:
            awarded=int(DrawingSubmission.objects.filter(
                profile=p,game=game,assignment=locked_assignment
            ).aggregate(total=models.Sum('xp_awarded'))['total'] or 0)
        else:
            awarded=drawing_xp_for_accuracy(game, selected.accuracy) if selected else 0
            if selected:
                selected.xp_awarded=awarded
                selected.save(update_fields=['xp_awarded'])
                if awarded>0:
                    award_xp(target=p,actor=request.user,amount=awarded,source='drawing-game',reason=f'Drawing: {game.shape.title()} drawing',programme=game.programme)
            locked_assignment.completed_at=now
            locked_assignment.save(update_fields=['completed_at'])
            AuditLog.objects.create(actor=request.user,action='drawing_game_finished',target=str(p.id),detail={
                'gameId':game.id,'assignmentId':locked_assignment.id,'awardedXp':awarded,
                'selectedSubmissionId':str(selected.id) if selected else None,
                'completedAttempts':len(submissions),'earlyCompleted':True,
                'scoringPolicy':game.scoring_policy,
            })
        progress=_drawing_progress(game, submissions, selected)
        return ok({
            'id':str(selected.id) if selected else None,
            'status':selected.status if selected else 'approved',
            'score':int(selected.accuracy or 0) if selected else 0,
            'accuracy':int(selected.accuracy or 0) if selected else 0,
            'attemptXp':0,'xp':awarded,'awardedXp':awarded,
            'selectedScore':int(selected.accuracy or 0) if selected else None,
            'attemptsUsed':len(submissions),'attemptsRemaining':0,
            'finalAttempt':True,'earlyCompleted':True,'alreadyCompleted':already_finalized,
            'scoringPolicy':game.scoring_policy,
            'message':f'{awarded} XP awarded.' if awarded else 'Game finished. No XP awarded.',
            **progress,
        })

@require_http_methods(["GET"])
@auth_required
def drawing_list(request):
    p=profile_for(request); programme=active_programme_for(p); items=DrawingSubmission.objects.filter(profile=p,game__programme=programme).order_by('-created_at')[:20]
    return ok({'items':list(items.values('id','title','score','status','feedback','created_at','game_id'))})

@require_http_methods(['POST'])
def profile_avatar(request):
    p=profile_for(request)
    if not p:return ok({'detail':'Authentication required'},401)
    body=parse_json(request) or {}; avatar=str(body.get('avatar','orbit'))[:40]
    if avatar not in {'alex','ben','charlie','daniel','ethan','finley','george','henry','jack','logan','ava','bella','chloe','daisy','ella','freya','grace','holly','isabella','sophie','orbit','comet','rocket','star','moon','wave'}:return ok({'detail':'Avatar not available'},400)
    p.avatar=avatar
    if p.avatar_image: p.avatar_image.delete(save=False)
    p.save(update_fields=['avatar','avatar_image'])
    return ok({'ok':True,'avatar':p.avatar,'avatarImageUrl':None,'milestoneTier':milestone_tier(p),'milestoneColor':milestone_color(p),'milestoneNumber':milestone_number(p)})

