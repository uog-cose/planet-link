from datetime import date

from django.contrib.auth.models import User
from django.db.models import Case, Count, IntegerField, Prefetch, Q, Sum, When
from django.utils import timezone

from core.models import Group, Profile

from .models import (
    AccountRestriction,
    Incident,
    RestorativeSession,
    RestrictionEvent,
    WorkerGroupAssignment,
    restriction_label,
)
from .permissions import (
    actor_programme,
    group_players,
    manageable_groups,
    player_in_scope,
    scoped_incidents_queryset,
    worker_manages_group,
)
from .rules import LEVEL_LABELS, RESTRICTION_LABELS, RESTRICTION_MESSAGES
from .serializers import (
    assignments_payload,
    display_user,
    incident_payload,
    restoration_payload,
)
from .state import (
    active_restrictions_for,
    current_local_date,
    expire_due_restrictions,
    frozen_restriction_for,
    multiplier_for,
    status_from_restrictions,
    streak_for,
)


def incident_base_qs():
    return Incident.objects.select_related(
        "player",
        "origin_group",
        "session",
        "category",
        "issued_by",
        "restriction",
        "restriction__ended_by",
        "restorative_session",
        "restorative_session__completed_by",
        "revoked_by",
    ).prefetch_related(
        Prefetch(
            "restriction__events",
            queryset=RestrictionEvent.objects.select_related("actor").order_by("created_at", "id"),
        ),
    )


def _scoped_incident_qs(actor):
    return scoped_incidents_queryset(incident_base_qs(), actor)


def _parse_date(value):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _int_param(params, name, minimum=1, maximum=None):
    raw = params.get(name)
    if raw in (None, ""):
        return None
    try:
        number = int(raw)
    except (TypeError, ValueError):
        return None
    if number < minimum or (maximum is not None and number > maximum):
        return None
    return number


def groups_overview(actor):
    now = timezone.now()
    groups = list(
        manageable_groups(actor)
        .select_related("programme")
        .prefetch_related(
            Prefetch(
                "members",
                queryset=Profile.objects.filter(role="youth", user__is_active=True).only("id"),
            ),
        )
        .order_by("programme__name", "name", "id")
    )
    players_by_group = {
        group.id: list(group_players(group).values_list("id", flat=True))
        for group in groups
    }
    all_player_ids = {player_id for ids in players_by_group.values() for player_id in ids}
    active_rows = active_restrictions_for(all_player_ids, now) if all_player_ids else []
    kinds_by_player = {}
    for row in active_rows:
        kinds_by_player.setdefault(row.player_id, set()).add(row.kind)
    local_dates = {
        group.programme_id: current_local_date(group.programme, now)
        for group in groups
    }
    items = []
    for group in groups:
        local_date = local_dates[group.programme_id]
        card_counts = {
            row["card_type"]: row["total"]
            for row in Incident.objects.filter(
                origin_group=group,
                session__programme_id=group.programme_id,
                session__local_date=local_date,
                revoked_at__isnull=True,
            ).values("card_type").annotate(total=Count("id"))
        }
        player_ids = players_by_group[group.id]
        session_locked = 0
        restorative_locked = 0
        for player_id in player_ids:
            kinds = kinds_by_player.get(player_id, set())
            if "session_cooldown" in kinds:
                session_locked += 1
            if kinds & {"restorative_lock", "maintenance_pause"}:
                restorative_locked += 1
        outstanding = RestorativeSession.objects.filter(
            group=group, status="outstanding",
        ).count()
        items.append({
            "id": group.id,
            "name": group.name,
            "programmeId": group.programme_id,
            "programmeName": group.programme.name,
            "memberCount": len(player_ids),
            "overview": {
                "yellowCards": card_counts.get("yellow", 0),
                "redCards": card_counts.get("red", 0),
                "sessionLocked": session_locked,
                "restorativeLocked": restorative_locked,
                "outstandingRestorations": outstanding,
            },
        })
    return {
        "currentDate": timezone.localtime(now).date().isoformat(),
        "role": actor.role,
        "groups": items,
    }


def _filter_by_restriction(rows, restriction_filter):
    if restriction_filter == "session":
        return [r for r in rows if r.kind == "session_cooldown"]
    if restriction_filter == "restorative":
        return [r for r in rows if r.kind in {"restorative_lock", "maintenance_pause"}]
    if restriction_filter == "maintenance":
        return [r for r in rows if r.kind == "maintenance_pause"]
    return rows


def group_roster(actor, group, params):
    now = timezone.now()
    local_date = current_local_date(group.programme, now)
    query = str(params.get("q") or "").strip()[:100]
    status_filter = str(params.get("status") or "all").strip().lower()
    restriction_filter = str(params.get("restriction") or "all").strip().lower()
    level_filter = _int_param(params, "level", 1, 4)
    players = list(
        group_players(group).filter(
            Q(gamertag__icontains=query) | Q(user__username__icontains=query)
        ).order_by("gamertag", "id")
    )
    player_ids = [player.id for player in players]
    active_rows = active_restrictions_for(player_ids, now) if player_ids else []
    restrictions_by_player = {}
    for row in active_rows:
        restrictions_by_player.setdefault(row.player_id, []).append(row)
    yellow_counts = {}
    if player_ids:
        for row in Incident.objects.filter(
            player_id__in=player_ids,
            programme=group.programme,
            card_type="yellow",
            session__local_date=local_date,
            revoked_at__isnull=True,
        ).values("player_id").annotate(total=Count("id")):
            yellow_counts[row["player_id"]] = row["total"]
    items = []
    for player in players:
        rows = restrictions_by_player.get(player.id, [])
        filtered_rows = _filter_by_restriction(rows, restriction_filter)
        if restriction_filter != "all" and not filtered_rows:
            continue
        if level_filter and not any(r.incident.level == level_filter for r in rows):
            continue
        status_payload = status_from_restrictions(rows)
        if status_filter == "clear" and status_payload["restricted"]:
            continue
        if status_filter == "restricted" and not status_payload["restricted"]:
            continue
        streak = streak_for(player, group.programme, now)
        items.append({
            "id": player.id,
            "gamertag": player.gamertag,
            "username": player.user.username,
            "yellowCount": yellow_counts.get(player.id, 0),
            "streak": streak,
            "multiplier": float(multiplier_for(group.programme, streak)),
            "status": status_payload,
            "restrictionLabels": sorted({
                RESTRICTION_LABELS.get(row.kind, row.kind) for row in rows
            }),
        })
    return {
        "group": {
            "id": group.id,
            "name": group.name,
            "programmeId": group.programme_id,
            "programmeName": group.programme.name,
        },
        "sessionDate": local_date.isoformat(),
        "items": items,
    }


def players_overview(actor, params):
    from api.common import profiles_in_programme

    now = timezone.now()
    groups = list(
        manageable_groups(actor)
        .select_related("programme")
        .order_by("programme__name", "name", "id")
    )
    if not groups:
        return {
            "currentDate": timezone.localtime(now).date().isoformat(),
            "items": [],
            "count": 0,
        }
    group_ids = [group.id for group in groups]
    query = str(params.get("q") or "").strip()[:100]
    status_filter = str(params.get("status") or "all").strip().lower()
    restriction_filter = str(params.get("restriction") or "all").strip().lower()
    level_filter = _int_param(params, "level", 1, 4)
    base = profiles_in_programme(actor_programme(actor)).filter(
        groups__in=groups,
    )
    base = base.filter(
        Q(gamertag__icontains=query) | Q(user__username__icontains=query)
    ).select_related("user", "programme").prefetch_related(
        Prefetch(
            "groups",
            queryset=Group.objects.filter(id__in=group_ids).select_related("programme"),
            to_attr="scoped_groups",
        ),
    ).distinct()
    players = list(base.order_by("gamertag", "id"))
    player_ids = [player.id for player in players]
    active_rows = active_restrictions_for(player_ids, now) if player_ids else []
    restrictions_by_player = {}
    for row in active_rows:
        restrictions_by_player.setdefault(row.player_id, []).append(row)

    yellow_counts = {}
    for programme in {group.programme for group in groups}:
        local_date = current_local_date(programme, now)
        rows = (
            Incident.objects.filter(
                player_id__in=player_ids,
                programme=programme,
                card_type="yellow",
                session__local_date=local_date,
                revoked_at__isnull=True,
            )
            .values("player_id")
            .annotate(total=Count("id"))
        )
        for row in rows:
            player_id = row["player_id"]
            yellow_counts[player_id] = yellow_counts.get(player_id, 0) + row["total"]

    items = []
    for player in players:
        rows = restrictions_by_player.get(player.id, [])
        filtered_rows = _filter_by_restriction(rows, restriction_filter)
        if restriction_filter != "all" and not filtered_rows:
            continue
        if level_filter and not any(r.incident.level == level_filter for r in rows):
            continue
        status_payload = status_from_restrictions(rows)
        if status_filter == "clear" and status_payload["restricted"]:
            continue
        if status_filter == "restricted" and not status_payload["restricted"]:
            continue
        scoped_groups = getattr(player, "scoped_groups", [])
        if not scoped_groups:
            continue
        programme = scoped_groups[0].programme
        streak = streak_for(player, programme, now)
        items.append({
            "id": player.id,
            "gamertag": player.gamertag,
            "username": player.user.username,
            "yellowCount": yellow_counts.get(player.id, 0),
            "streak": streak,
            "multiplier": float(multiplier_for(programme, streak)),
            "status": status_payload,
            "restrictionLabels": sorted({
                RESTRICTION_LABELS.get(row.kind, row.kind) for row in rows
            }),
            "groups": [
                {
                    "id": group.id,
                    "name": group.name,
                    "programmeName": group.programme.name,
                }
                for group in scoped_groups
            ],
        })
    return {
        "currentDate": timezone.localtime(now).date().isoformat(),
        "items": items,
        "count": len(items),
    }


def player_timeline(actor, player, params=None):
    params = params or {}
    now = timezone.now()
    active_rows = active_restrictions_for([player.id], now)
    qs = _scoped_incident_qs(actor).filter(player=player).order_by("-issued_at", "-id")
    total = qs.count()
    page = _int_param(params, "page") or 1
    page = max(1, page)
    page_size = _int_param(params, "pageSize") or 10
    page_size = max(1, min(page_size, 100))
    start = (page - 1) * page_size
    incidents = list(qs[start:start + page_size])
    hidden = any(
        not worker_manages_group(actor, row.incident.origin_group_id)
        for row in active_rows
    )
    return {
        "player": {
            "id": player.id,
            "gamertag": player.gamertag,
            "username": player.user.username,
        },
        "accountStatus": status_from_restrictions(active_rows),
        "hiddenRestrictions": hidden,
        "count": total,
        "page": page,
        "pageSize": page_size,
        "incidents": [incident_payload(row) for row in incidents],
    }


def _date_filter(qs, params):
    date_from = _parse_date(params.get("dateFrom"))
    date_to = _parse_date(params.get("dateTo"))
    if date_from:
        qs = qs.filter(issued_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(issued_at__date__lte=date_to)
    return qs


def _incident_filters(qs, params, *, search=True):
    qs = _date_filter(qs, params)
    group_id = _int_param(params, "groupId")
    worker_id = _int_param(params, "workerId")
    level = _int_param(params, "level", 1, 4)
    card_type = str(params.get("cardType") or "").strip().lower()
    if group_id:
        qs = qs.filter(origin_group_id=group_id)
    if worker_id:
        qs = qs.filter(issued_by_id=worker_id)
    if level:
        qs = qs.filter(level=level)
    if card_type in {"yellow", "red"}:
        qs = qs.filter(card_type=card_type)
    query = str(params.get("q") or "").strip()[:100]
    if search and query:
        qs = qs.filter(
            Q(player__gamertag__icontains=query)
            | Q(description__icontains=query)
            | Q(category__label__icontains=query)
            | Q(origin_group__name__icontains=query)
            | Q(issued_by__username__icontains=query)
        )
    return qs


def incident_feed(actor, params):
    qs = _incident_filters(_scoped_incident_qs(actor), params)
    qs = qs.order_by("-issued_at", "-id")
    total = qs.count()
    page = _int_param(params, "page") or 1
    page = max(1, page)
    page_size = _int_param(params, "pageSize") or 20
    page_size = max(1, min(page_size, 100))
    start = (page - 1) * page_size
    rows = qs[start:start + page_size]
    return {
        "count": total,
        "page": page,
        "pageSize": page_size,
        "items": [incident_payload(row) for row in rows],
    }


def restoration_feed(actor, params):
    qs = RestorativeSession.objects.select_related(
        "incident", "incident__issued_by", "player", "group", "completed_by",
    )
    programme = actor_programme(actor)
    qs = qs.filter(group__programme=programme) if programme else qs.none()
    status_filter = str(params.get("status") or "").strip().lower()
    if status_filter == "outstanding":
        qs = qs.filter(status="outstanding", incident__revoked_at__isnull=True)
    elif status_filter == "completed":
        qs = qs.filter(status="completed")
    else:
        qs = qs.filter(
            Q(status="completed")
            | Q(status="outstanding", incident__revoked_at__isnull=True)
        )
    group_id = _int_param(params, "groupId")
    if group_id:
        qs = qs.filter(group_id=group_id)
    qs = qs.annotate(
        status_order=Case(
            When(status="outstanding", then=0),
            default=1,
            output_field=IntegerField(),
        ),
    ).order_by("status_order", "-created_at", "-id")
    rows = list(qs[:200])
    return {
        "count": qs.count(),
        "items": [restoration_payload(row) for row in rows],
    }


def stats_payload(actor, params):
    now = timezone.now()
    programme = actor_programme(actor)
    qs = _incident_filters(_scoped_incident_qs(actor), params).filter(
        revoked_at__isnull=True,
    )
    total = qs.count()
    by_level = {
        row["level"]: row["total"]
        for row in qs.values("level").annotate(total=Count("id"))
    }
    by_type = {
        row["card_type"]: row["total"]
        for row in qs.values("card_type").annotate(total=Count("id"))
    }
    by_group = [
        {
            "groupId": row["origin_group_id"],
            "groupName": row["origin_group__name"],
            "cards": row["total"],
            "reversedXp": int(row["reversed"] or 0),
        }
        for row in qs.values("origin_group_id", "origin_group__name").annotate(
            total=Count("id"), reversed=Sum("attendance_xp_reversed"),
        ).order_by("-total", "origin_group__name")
    ]
    by_worker = [
        {
            "workerId": row["issued_by_id"],
            "workerName": display_user(User.objects.filter(pk=row["issued_by_id"]).first()),
            "username": row["issued_by__username"],
            "cards": row["total"],
        }
        for row in qs.values("issued_by_id", "issued_by__username").annotate(
            total=Count("id"),
        ).order_by("-total", "issued_by__username")
    ]
    expire_due_restrictions(None, now)
    active_qs = AccountRestriction.objects.filter(ended_at__isnull=True)
    active_qs = active_qs.filter(incident__programme=programme) if programme else active_qs.none()
    active = list(active_qs.filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now),
    ).values_list("player_id", "kind"))
    restriction_counts = {}
    for _, kind in active:
        restriction_counts[kind] = restriction_counts.get(kind, 0) + 1
    restoration_counts = {
        row["status"]: row["total"]
        for row in RestorativeSession.objects.filter(incident__in=qs).values("status").annotate(total=Count("id"))
    }
    point_audit = [
        {
            "incidentId": row.id,
            "player": row.player.gamertag,
            "groupId": row.origin_group_id,
            "groupName": row.origin_group.name,
            "cardType": row.card_type,
            "level": row.level,
            "amount": row.attendance_xp_reversed,
            "issuedAt": row.issued_at.isoformat(),
            "issuedBy": display_user(row.issued_by),
            "sessionDate": row.session.local_date.isoformat(),
        }
        for row in qs.filter(attendance_xp_reversed__gt=0).select_related(
            "player", "origin_group", "issued_by", "session",
        ).order_by("-issued_at")[:100]
    ]
    return {
        "totals": {
            "cards": total,
            "yellow": by_type.get("yellow", 0),
            "red": by_type.get("red", 0),
            "reversedXp": sum(row["reversedXp"] for row in by_group),
            "lockedPlayers": len({player_id for player_id, _ in active}),
            "outstandingRestorations": restoration_counts.get("outstanding", 0),
            "completedRestorations": restoration_counts.get("completed", 0),
        },
        "byLevel": [
            {"level": level, "label": LEVEL_LABELS[level], "count": by_level.get(level, 0)}
            for level in (1, 2, 3, 4)
        ],
        "byGroup": by_group,
        "byWorker": by_worker,
        "restrictions": [
            {"kind": kind, "label": RESTRICTION_LABELS.get(kind, kind), "count": count}
            for kind, count in restriction_counts.items()
        ],
        "groupContribution": by_group,
        "missingPointAudit": point_audit,
    }


def assignments_data(actor=None):
    groups_qs = Group.objects.select_related("programme")
    if actor is not None:
        programme = actor_programme(actor)
        groups_qs = groups_qs.filter(programme=programme) if programme else groups_qs.none()
    groups = list(groups_qs.order_by("programme__name", "name", "id"))
    workers = list(
        User.objects.filter(is_active=True, profile__role="worker")
        .select_related("profile")
        .order_by("username")
    )
    assignments = list(
        WorkerGroupAssignment.objects.filter(ended_at__isnull=True).only("group_id", "worker_id")
    )
    return assignments_payload(groups, workers, assignments)


def get_player_for_timeline(actor, player_id):
    player = Profile.objects.select_related("user").filter(pk=player_id, role="youth").first()
    if not player or not player_in_scope(actor, player):
        return None
    return player


_PENALTY_MESSAGES = RESTRICTION_MESSAGES


def player_frozen_warning(player, now=None):
    """Minimal warning shown when an account is frozen for a 1-to-1."""
    now = now or timezone.now()
    restriction = frozen_restriction_for(player, now)
    if not restriction:
        return {"locked": False}
    incident = restriction.incident
    restoration = RestorativeSession.objects.filter(incident=incident).first()
    card_label = "Red Card" if incident.card_type == "red" else "Yellow Card"
    restriction_label_text = restriction_label(restriction.kind)
    return {
        "locked": True,
        "restriction": {
            "incidentId": incident.id,
            "cardType": incident.card_type,
            "cardTypeLabel": card_label,
            "level": incident.level,
            "levelLabel": LEVEL_LABELS.get(incident.level, ""),
            "restrictionKind": restriction.kind,
            "restrictionLabel": restriction_label_text,
            "title": f"{card_label} · Level {incident.level} — {restriction_label_text}",
            "message": RESTRICTION_MESSAGES.get(
                restriction.kind,
                "Your account has a behaviour restriction.",
            ),
            "requiredRestorative": restriction.required_restorative,
            "restorativeStatus": restoration.status if restoration else None,
        },
    }


def player_dashboard_behaviour(player, programme, now=None):
    """Player-facing warning and active penalty summary for the dashboard hero."""
    now = now or timezone.now()
    local_date = current_local_date(programme, now)
    active_rows = active_restrictions_for([player.id], now)
    active = []
    for restriction in active_rows:
        incident = restriction.incident
        if incident.revoked_at:
            continue
        restoration = RestorativeSession.objects.filter(incident=incident).first()
        active.append({
            "id": incident.id,
            "restrictionId": restriction.id,
            "cardType": incident.card_type,
            "cardTypeLabel": "Yellow Card" if incident.card_type == "yellow" else "Red Card",
            "level": incident.level,
            "levelLabel": LEVEL_LABELS.get(incident.level, ""),
            "reason": incident.description,
            "issuedAt": incident.issued_at.isoformat(),
            "sessionDate": incident.session.local_date.isoformat(),
            "groupName": incident.origin_group.name,
            "restrictionLabel": restriction_label(restriction.kind),
            "requiredRestorative": restriction.required_restorative,
            "restorativeStatus": restoration.status if restoration else None,
            "expiresAt": restriction.expires_at.isoformat() if restriction.expires_at else None,
            "message": _PENALTY_MESSAGES.get(
                restriction.kind,
                "Your account has a behaviour restriction.",
            ),
        })
    yellow_count = Incident.objects.filter(
        player=player,
        programme=programme,
        card_type="yellow",
        session__local_date=local_date,
        revoked_at__isnull=True,
    ).count()
    outstanding = RestorativeSession.objects.filter(
        player=player,
        group__programme=programme,
        status="outstanding",
        incident__revoked_at__isnull=True,
    ).count()
    return {
        "status": status_from_restrictions(active_rows),
        "active": active,
        "yellowCountToday": yellow_count,
        "outstandingRestorations": outstanding,
    }
