from .models import AccountRestriction, RestorativeSession, restriction_label
from .rules import LEVEL_LABELS, RESTRICTION_LABELS


def display_user(user):
    if not user:
        return None
    full_name = user.get_full_name().strip()
    return full_name or user.username


def incident_payload(incident, *, include_description=True):
    try:
        restriction = incident.restriction
    except AccountRestriction.DoesNotExist:
        restriction = None
    try:
        restoration = incident.restorative_session
    except RestorativeSession.DoesNotExist:
        restoration = None
    restriction_payload = None
    if restriction:
        events = []
        for event in restriction.events.all():
            events.append({
                "id": event.id,
                "kind": event.kind,
                "label": {
                    "issued": "Restriction applied",
                    "expired": "Session cooldown ended",
                    "restoration_completed": "1-to-1 completed",
                    "unlocked": "Restriction unlocked",
                    "revoked": "Card revoked",
                }.get(event.kind, event.kind),
                "actor": display_user(event.actor),
                "note": event.note,
                "at": event.created_at.isoformat(),
            })
        restriction_payload = {
            "id": restriction.id,
            "kind": restriction.kind,
            "label": restriction_label(restriction.kind),
            "requiredRestorative": restriction.required_restorative,
            "startsAt": restriction.starts_at.isoformat(),
            "expiresAt": restriction.expires_at.isoformat() if restriction.expires_at else None,
            "endedAt": restriction.ended_at.isoformat() if restriction.ended_at else None,
            "endedBy": display_user(restriction.ended_by) if restriction.ended_by_id else None,
            "endReason": restriction.end_reason,
            "unlockReason": restriction.unlock_reason,
            "eventHistory": events,
        }
    restoration_payload = None
    if restoration:
        restoration_payload = {
            "id": restoration.id,
            "status": restoration.status,
            "completedBy": display_user(restoration.completed_by) if restoration.completed_by_id else None,
            "completedAt": restoration.completed_at.isoformat() if restoration.completed_at else None,
            "notes": restoration.notes,
        }
    return {
        "id": incident.id,
        "player": {"id": incident.player_id, "gamertag": incident.player.gamertag},
        "group": {"id": incident.origin_group_id, "name": incident.origin_group.name},
        "sessionDate": incident.session.local_date.isoformat(),
        "cardType": incident.card_type,
        "cardTypeLabel": "Yellow Card" if incident.card_type == "yellow" else "Red Card",
        "level": incident.level,
        "levelLabel": LEVEL_LABELS.get(incident.level, ""),
        "autoEscalated": incident.auto_escalated,
        "category": incident.category.label if incident.category_id else "",
        "description": incident.description if include_description else "",
        "issuedBy": {
            "id": incident.issued_by_id,
            "username": incident.issued_by.username,
            "name": display_user(incident.issued_by),
        },
        "issuedAt": incident.issued_at.isoformat(),
        "multiplierBefore": float(incident.multiplier_before),
        "multiplierAfter": float(incident.multiplier_after),
        "streakBefore": incident.streak_before,
        "streakAfter": incident.streak_after,
        "attendanceXpReversed": incident.attendance_xp_reversed,
        "revoked": bool(incident.revoked_at),
        "revokedAt": incident.revoked_at.isoformat() if incident.revoked_at else None,
        "revokedBy": (
            display_user(incident.revoked_by) if incident.revoked_by_id else None
        ),
        "revokeReason": incident.revoke_reason,
        "restriction": restriction_payload,
        "restoration": restoration_payload,
    }


def restoration_payload(row):
    return {
        "id": row.id,
        "incidentId": row.incident_id,
        "player": {"id": row.player_id, "gamertag": row.player.gamertag},
        "group": {"id": row.group_id, "name": row.group.name},
        "level": row.incident.level,
        "levelLabel": LEVEL_LABELS.get(row.incident.level, ""),
        "status": row.status,
        "createdAt": row.created_at.isoformat(),
        "completedBy": display_user(row.completed_by) if row.completed_by_id else None,
        "completedAt": row.completed_at.isoformat() if row.completed_at else None,
        "notes": row.notes,
        "issuedAt": row.incident.issued_at.isoformat(),
    }


def assignments_payload(groups, workers, assignments):
    by_group = {}
    for row in assignments:
        by_group.setdefault(row.group_id, []).append(row.worker_id)
    return {
        "groups": [
            {
                "id": group.id,
                "name": group.name,
                "programmeId": group.programme_id,
                "programmeName": group.programme.name,
                "workerIds": by_group.get(group.id, []),
            }
            for group in groups
        ],
        "workers": [
            {
                "id": worker.id,
                "username": worker.username,
                "name": display_user(worker),
            }
            for worker in workers
        ],
    }


def category_payload(category):
    return {"id": category.id, "level": category.level, "label": category.label}


def restriction_label_map():
    return dict(RESTRICTION_LABELS)
