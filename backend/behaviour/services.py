import hashlib
import json
import uuid
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import AuditLog, ProgrammeMemberProgress
from core.models import Group as CoreGroup
from core.models import Profile as CoreProfile
from core.services import award_xp, create_notification

from .models import (
    AccountRestriction,
    AttendanceReset,
    BehaviourSession,
    Incident,
    IncidentCategory,
    RestorativeSession,
    RestrictionEvent,
    WorkerGroupAssignment,
)
from .permissions import get_group_player, get_manageable_group, is_admin, worker_manages_group
from .rules import (
    CARD_RED,
    CARD_TYPES,
    CARD_YELLOW,
    LEVEL_DESCRIPTIONS,
    LEVEL_LABELS,
    LEVEL_RULES,
)
from .state import (
    REVOCATION_SOURCE,
    active_restrictions_for,
    apply_attendance_reset,
    attendance_award_available,
    current_local_date,
    expire_due_restrictions,
    local_day_bounds,
    multiplier_for,
    status_from_restrictions,
    streak_for,
)


class BehaviourError(Exception):
    def __init__(self, detail, status=400, data=None):
        super().__init__(detail)
        self.detail = detail
        self.status = status
        self.data = data


def _safe_int(value, field, minimum=1, maximum=None):
    if isinstance(value, bool) or value in (None, ""):
        raise BehaviourError(f"{field} is required")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise BehaviourError(f"{field} is invalid")
    if number < minimum or (maximum is not None and number > maximum):
        raise BehaviourError(f"{field} is invalid")
    return number


def _parse_uuid(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        raise BehaviourError("A valid submission key is required")


def request_hash(body):
    payload = {
        "playerId": str(body.get("playerId") or "").strip(),
        "groupId": str(body.get("groupId") or "").strip(),
        "cardType": str(body.get("cardType") or "").strip().lower(),
        "level": "" if body.get("level") in (None, "") else str(body.get("level")).strip(),
        "categoryId": str(body.get("categoryId") or "").strip(),
        "description": str(body.get("description") or "").strip(),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_card_input(actor, body):
    if not isinstance(body, dict):
        raise BehaviourError("Invalid request")
    group_id = _safe_int(body.get("groupId"), "Group")
    player_id = _safe_int(body.get("playerId"), "Player")
    group = get_manageable_group(actor, group_id)
    if not group:
        raise BehaviourError("Group not found", 404)
    player = CoreProfile.objects.filter(pk=player_id, role="youth").first()
    if not player or not CoreGroup.objects.filter(pk=group.pk, members=player).exists():
        raise BehaviourError("Player is not in this group", 404)
    raw_level = body.get("level")
    requested_type = str(body.get("cardType") or "").strip().lower()
    requested_level = None
    if raw_level in (None, ""):
        if requested_type == CARD_YELLOW:
            card_type = CARD_YELLOW
        elif requested_type == CARD_RED:
            card_type = CARD_RED
            requested_level = _safe_int(raw_level, "Level", 2, 4)
        else:
            raise BehaviourError("Choose a level from 1 to 4")
    else:
        level = _safe_int(raw_level, "Level", 1, 4)
        if level == 1:
            card_type = CARD_YELLOW
        else:
            card_type = CARD_RED
            requested_level = level
    category = None
    if body.get("categoryId") not in (None, ""):
        category_id = _safe_int(body.get("categoryId"), "Category")
        category = IncidentCategory.objects.filter(pk=category_id, active=True).first()
        if not category:
            raise BehaviourError("Category not found")
    description = str(body.get("description") or "").strip()
    if len(description) < 3:
        raise BehaviourError("Describe what happened")
    if len(description) > 2000:
        raise BehaviourError("Description must be 2,000 characters or fewer")
    return {
        "group": group,
        "player": player,
        "card_type": card_type,
        "requested_level": requested_level,
        "category": category,
        "description": description,
    }


def _preview_token(payload):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_preview(actor, data, now=None, player=None):
    now = now or timezone.now()
    player = player or data["player"]
    group = data["group"]
    programme = group.programme
    local_date = current_local_date(programme, now)
    expire_due_restrictions([player.id], now)
    yellow_count = Incident.objects.filter(
        player=player,
        programme=programme,
        card_type=CARD_YELLOW,
        session__local_date=local_date,
        revoked_at__isnull=True,
    ).count()
    if data["card_type"] == CARD_YELLOW:
        level = 2 if yellow_count >= 1 else 1
        auto_escalated = yellow_count >= 1
    else:
        level = data["requested_level"]
        auto_escalated = False
    rule = LEVEL_RULES[level]
    streak_before = streak_for(player, programme, now)
    multiplier_before = multiplier_for(programme, streak_before)
    if rule["reset"]:
        streak_after = 0
        multiplier_after = Decimal("1.00")
        reversal = attendance_award_available(player, programme, local_date)
    else:
        streak_after = streak_before
        multiplier_after = multiplier_before
        reversal = 0
    active = active_restrictions_for([player.id], now)
    current_status = status_from_restrictions(active)
    after_status = status_from_restrictions(active, rule["restriction"])
    restriction = None
    expires_at = None
    if rule["restriction"]:
        expires_at = (
            local_day_bounds(programme, local_date)[1] if level == 2 else None
        )
        restriction = {
            "kind": rule["restriction"],
            "label": rule["label"],
            "requiredRestorative": rule["required_restorative"],
            "expiresAt": expires_at.isoformat() if expires_at else None,
        }
    token_payload = {
        "player": player.id,
        "group": group.id,
        "cardType": data["card_type"],
        "level": level,
        "autoEscalated": auto_escalated,
        "category": data["category"].id if data["category"] else None,
        "description": data["description"],
        "yellowCount": yellow_count,
        "streakBefore": streak_before,
        "streakAfter": streak_after,
        "multiplierBefore": str(multiplier_before),
        "multiplierAfter": str(multiplier_after),
        "reversal": reversal,
        "activeRestrictions": sorted(row.id for row in active),
        "restriction": restriction,
    }
    return {
        "player": {"id": player.id, "gamertag": player.gamertag},
        "group": {"id": group.id, "name": group.name, "programmeId": programme.id, "programmeName": programme.name},
        "cardType": data["card_type"],
        "cardTypeLabel": dict(CARD_TYPES)[data["card_type"]],
        "level": level,
        "levelLabel": LEVEL_LABELS[level],
        "levelDescription": LEVEL_DESCRIPTIONS[level],
        "autoEscalated": auto_escalated,
        "existingYellowCount": yellow_count,
        "category": (
            {"id": data["category"].id, "label": data["category"].label}
            if data["category"]
            else None
        ),
        "description": data["description"],
        "multiplierBefore": float(multiplier_before),
        "multiplierAfter": float(multiplier_after),
        "streakBefore": streak_before,
        "streakAfter": streak_after,
        "attendanceXpReversal": reversal,
        "resetStreak": bool(rule["reset"]),
        "accountStatus": current_status,
        "accountStatusAfter": after_status,
        "restriction": restriction,
        "sessionDate": local_date.isoformat(),
        "previewToken": _preview_token(token_payload),
    }


def preview_card(actor, body):
    data = validate_card_input(actor, body)
    return build_preview(actor, data)


def _create_restriction(incident, preview, actor, now):
    restriction_data = preview["restriction"]
    if not restriction_data:
        return None
    expires_at = None
    if restriction_data["expiresAt"]:
        from datetime import datetime

        expires_at = datetime.fromisoformat(restriction_data["expiresAt"])
    restriction = AccountRestriction.objects.create(
        player=incident.player,
        incident=incident,
        kind=restriction_data["kind"],
        required_restorative=restriction_data["requiredRestorative"],
        starts_at=now,
        expires_at=expires_at,
    )
    RestrictionEvent.objects.create(
        restriction=restriction,
        kind="issued",
        actor=actor.user,
        note=f"{preview['cardTypeLabel']}: Level {preview['level']} — {preview['levelLabel']}",
    )
    if restriction_data["requiredRestorative"]:
        RestorativeSession.objects.create(
            incident=incident,
            player=incident.player,
            group=incident.origin_group,
        )
    return restriction


def issue_card(actor, body):
    """Apply a confirmed card exactly once. Returns (incident, created)."""
    if not isinstance(body, dict):
        raise BehaviourError("Invalid request")
    key = _parse_uuid(body.get("idempotencyKey"))
    digest = request_hash(body)
    with transaction.atomic():
        existing = Incident.objects.select_related(
            "player", "origin_group", "session", "category", "issued_by",
        ).filter(issued_by=actor.user, idempotency_key=key).first()
        if existing:
            if existing.request_hash != digest:
                raise BehaviourError("This submission key was already used.", 409)
            return existing, False
        data = validate_card_input(actor, body)
        player = CoreProfile.objects.select_for_update().get(pk=data["player"].pk)
        group = CoreGroup.objects.select_related("programme").get(pk=data["group"].pk)
        if not CoreGroup.objects.filter(pk=group.pk, members=player).exists():
            raise BehaviourError("Player is no longer in this group", 409)
        data["player"] = player
        data["group"] = group
        now = timezone.now()
        preview = build_preview(actor, data, now, player=player)
        if str(body.get("previewToken") or "") != preview["previewToken"]:
            raise BehaviourError(
                "The player's behaviour state changed. Review the updated consequences.",
                409,
                data=preview,
            )
        programme = group.programme
        local_date = current_local_date(programme, now)
        session, _ = BehaviourSession.objects.get_or_create(
            programme=programme, local_date=local_date,
        )
        incident = Incident.objects.create(
            player=player,
            origin_group=group,
            session=session,
            programme=programme,
            card_type=preview["cardType"],
            level=preview["level"],
            auto_escalated=preview["autoEscalated"],
            category=data["category"],
            description=data["description"],
            issued_by=actor.user,
            issued_at=now,
            multiplier_before=Decimal(str(preview["multiplierBefore"])).quantize(Decimal("0.01")),
            multiplier_after=Decimal(str(preview["multiplierAfter"])).quantize(Decimal("0.01")),
            streak_before=preview["streakBefore"],
            streak_after=preview["streakAfter"],
            attendance_xp_reversed=preview["attendanceXpReversal"],
            idempotency_key=key,
            request_hash=digest,
        )
        if preview["resetStreak"]:
            reversal_tx = apply_attendance_reset(
                player, programme, local_date, incident,
                preview["attendanceXpReversal"], actor.user,
            )
            if reversal_tx:
                incident.reversal_transaction = reversal_tx
                incident.save(update_fields=["reversal_transaction"])
        _create_restriction(incident, preview, actor, now)
        AuditLog.objects.create(
            actor=actor.user,
            programme=programme,
            action="behaviour_card_issued",
            target=str(player.id),
            detail={
                "incidentId": incident.id,
                "playerId": player.id,
                "groupId": group.id,
                "sessionDate": local_date.isoformat(),
                "cardType": preview["cardType"],
                "level": preview["level"],
                "autoEscalated": bool(preview["autoEscalated"]),
                "category": data["category"].label if data["category"] else "",
                "description": data["description"],
                "multiplierBefore": preview["multiplierBefore"],
                "multiplierAfter": preview["multiplierAfter"],
                "streakBefore": preview["streakBefore"],
                "streakAfter": preview["streakAfter"],
                "attendanceXpReversed": preview["attendanceXpReversal"],
                "accountStatusAfter": preview["accountStatusAfter"],
            },
        )
        _notify_card_issued(player, preview)
    return incident, True


def _notify_card_issued(player, preview):
    if preview["cardType"] == CARD_YELLOW:
        title = "Yellow card warning"
        body = (
            "You received a yellow card. A second yellow today becomes a "
            "Level 2 card."
        )
    else:
        title = f"Red card · Level {preview['level']}"
        restriction = preview.get("restriction") or {}
        if restriction.get("kind") == "session_cooldown":
            body = "Your account is paused for today's session. Speak to a youth worker."
        else:
            body = (
                "Your account is frozen until you complete a 1-to-1 with a "
                "youth worker."
            )
    return create_notification(
        profile=player,
        title=title,
        body=body,
        kind="behaviour",
        url="/dashboard",
    )


def _refresh_player_streak(player, programme, now):
    value = int(streak_for(player, programme, now))
    progress = ProgrammeMemberProgress.objects.filter(
        profile=player, programme=programme,
    ).first()
    if progress and progress.streak != value:
        progress.streak = value
        progress.save(update_fields=["streak", "updated_at"])
    if player.programme_id == programme.id and player.streak != value:
        player.streak = value
        player.save(update_fields=["streak", "updated_at"])


def _check_restorative_complete(incident):
    """Return True if a 1-to-1 for this incident is completed or absent.

    Revoke is only allowed when no outstanding restorative session
    exists.  If a session is outstanding the worker must complete it
    before the card can be revoked.
    """
    restoration = RestorativeSession.objects.filter(
        incident=incident, status="outstanding",
    ).first()
    return restoration is None  # allow only when no outstanding session


def revoke_card(actor, incident_id, reason=None):
    """Revoke an issued card and undo its active consequences."""
    reason = str(reason or "").strip()[:1000] or "Revoked by staff"
    now = timezone.now()
    incident = Incident.objects.select_related(
        "player", "origin_group", "programme",
    ).filter(pk=incident_id).first()
    if not incident or not worker_manages_group(actor, incident.origin_group_id):
        raise BehaviourError("Card not found", 404)
    with transaction.atomic():
        locked = Incident.objects.select_for_update().select_related(
            "player", "origin_group", "programme", "session",
        ).get(pk=incident.pk)
        if locked.revoked_at:
            raise BehaviourError("This card has already been revoked.", 409)
        # Block revocation until any outstanding 1-to-1 is completed.
        if not _check_restorative_complete(locked):
            raise BehaviourError(
                "Complete the outstanding 1-to-1 before revoking this card.",
                409,
            )
        locked.revoked_at = now
        locked.revoked_by = actor.user
        locked.revoke_reason = reason
        locked.save(update_fields=["revoked_at", "revoked_by", "revoke_reason"])

        restriction_ended = False
        restriction = AccountRestriction.objects.select_for_update().filter(
            incident=locked,
        ).first()
        if restriction and not restriction.ended_at:
            restriction.ended_at = now
            restriction.ended_by = actor.user
            restriction.end_reason = "revoked"
            restriction.unlock_reason = reason
            restriction.save(update_fields=[
                "ended_at", "ended_by", "end_reason", "unlock_reason",
            ])
            RestrictionEvent.objects.create(
                restriction=restriction,
                kind="revoked",
                actor=actor.user,
                note=reason,
            )
            restriction_ended = True

        restoration_cancelled = False
        restoration = RestorativeSession.objects.select_for_update().filter(
            incident=locked, status="outstanding",
        ).first()
        if restoration:
            restoration.status = "cancelled"
            restoration.save(update_fields=["status"])
            restoration_cancelled = True

        attendance_restored = 0
        had_reset = AttendanceReset.objects.filter(incident=locked).exists()
        if had_reset:
            AttendanceReset.objects.filter(incident=locked).delete()
            if locked.attendance_xp_reversed > 0:
                award_xp(
                    target=locked.player,
                    actor=actor.user,
                    amount=locked.attendance_xp_reversed,
                    source=REVOCATION_SOURCE,
                    reason=(
                        f"Attendance point restored after card #{locked.id} "
                        "was revoked"
                    ),
                    notify=False,
                    programme=locked.programme,
                    evaluate_rungs=False,
                )
                attendance_restored = locked.attendance_xp_reversed
            _refresh_player_streak(locked.player, locked.programme, now)

        AuditLog.objects.create(
            actor=actor.user,
            programme=locked.programme,
            action="behaviour_card_revoked",
            target=str(locked.player_id),
            detail={
                "incidentId": locked.id,
                "playerId": locked.player_id,
                "groupId": locked.origin_group_id,
                "sessionDate": locked.session.local_date.isoformat() if locked.session_id else "",
                "cardType": locked.card_type,
                "level": locked.level,
                "reason": reason,
                "restrictionEnded": restriction_ended,
                "restorationCancelled": restoration_cancelled,
                "attendanceXpRestored": attendance_restored,
            },
        )
        create_notification(
            profile=locked.player,
            title="Card revoked",
            body=(
                f"Your {'yellow' if locked.card_type == CARD_YELLOW else 'red'} "
                "card was revoked by staff."
            ),
            kind="behaviour_revoked",
            url="/dashboard",
        )
    return locked


def unlock_restriction(actor, restriction_id, reason):
    reason = str(reason or "").strip()
    if len(reason) < 3:
        raise BehaviourError("Add a reason for unlocking")
    if len(reason) > 1000:
        raise BehaviourError("Reason must be 1,000 characters or fewer")
    now = timezone.now()
    restriction = AccountRestriction.objects.select_related(
        "player", "incident", "incident__origin_group", "incident__programme",
    ).filter(pk=restriction_id).first()
    if not restriction or not worker_manages_group(actor, restriction.incident.origin_group_id):
        raise BehaviourError("Restriction not found", 404)
    with transaction.atomic():
        expire_due_restrictions([restriction.player_id], now)
        locked = AccountRestriction.objects.select_for_update().select_related(
            "player", "incident", "incident__origin_group", "incident__programme",
        ).get(pk=restriction.pk)
        if locked.incident.revoked_at:
            raise BehaviourError("This card was revoked.", 409)
        if locked.ended_at:
            raise BehaviourError("This restriction has already ended.", 409)
        if locked.required_restorative:
            completed = RestorativeSession.objects.filter(
                incident=locked.incident, status="completed",
            ).exists()
            if not completed:
                raise BehaviourError("Complete the required 1-to-1 before unlocking.")
        locked.ended_at = now
        locked.ended_by = actor.user
        locked.end_reason = "unlocked"
        locked.unlock_reason = reason
        locked.save(update_fields=["ended_at", "ended_by", "end_reason", "unlock_reason"])
        RestrictionEvent.objects.create(
            restriction=locked, kind="unlocked", actor=actor.user, note=reason,
        )
        AuditLog.objects.create(
            actor=actor.user,
            programme=locked.incident.programme,
            action="behaviour_restriction_unlocked",
            target=str(locked.player_id),
            detail={
                "restrictionId": locked.id,
                "incidentId": locked.incident_id,
                "groupId": locked.incident.origin_group_id,
                "reason": reason,
            },
        )
    return locked


def complete_restorative(actor, restoration_id, notes):
    notes = str(notes or "").strip()
    if len(notes) > 2000:
        raise BehaviourError("Notes must be 2,000 characters or fewer")
    restoration = RestorativeSession.objects.select_related(
        "incident", "incident__programme", "player", "group",
    ).filter(pk=restoration_id).first()
    if not restoration or not worker_manages_group(actor, restoration.group_id):
        raise BehaviourError("Restorative session not found", 404)
    now = timezone.now()
    with transaction.atomic():
        locked = RestorativeSession.objects.select_for_update().select_related(
            "incident", "incident__programme", "player", "group",
        ).get(pk=restoration.pk)
        if locked.incident.revoked_at or locked.status == "cancelled":
            raise BehaviourError("This card was revoked.", 409)
        if locked.status == "completed":
            raise BehaviourError("This 1-to-1 is already recorded as complete.", 409)
        locked.status = "completed"
        locked.completed_by = actor.user
        locked.completed_at = now
        locked.notes = notes
        locked.save(update_fields=["status", "completed_by", "completed_at", "notes"])
        restriction = AccountRestriction.objects.filter(incident=locked.incident).first()
        if restriction:
            RestrictionEvent.objects.create(
                restriction=restriction,
                kind="restoration_completed",
                actor=actor.user,
                note=notes or "1-to-1 completed",
            )
        AuditLog.objects.create(
            actor=actor.user,
            programme=locked.incident.programme,
            action="behaviour_restoration_completed",
            target=str(locked.player_id),
            detail={
                "restorationId": locked.id,
                "incidentId": locked.incident_id,
                "groupId": locked.group_id,
                "notes": notes,
            },
        )
    return locked


def update_worker_assignments(actor, group_id, worker_ids):
    if not is_admin(actor):
        raise BehaviourError("Only administrators can manage group assignments", 403)
    group = get_manageable_group(actor, group_id)
    if not group:
        raise BehaviourError("Group not found", 404)
    try:
        wanted = {_safe_int(value, "Youth worker") for value in (worker_ids or [])}
    except TypeError:
        raise BehaviourError("Worker selection is invalid")
    workers = list(User.objects.filter(
        id__in=wanted, is_active=True, profile__role="worker",
    ).select_related("profile"))
    if len(workers) != len(wanted):
        raise BehaviourError("One or more selected youth workers are unavailable")
    now = timezone.now()
    with transaction.atomic():
        current = WorkerGroupAssignment.objects.select_for_update().filter(
            group=group, ended_at__isnull=True,
        )
        current_worker_ids = set(current.values_list("worker_id", flat=True))
        removed = current_worker_ids - wanted
        added = wanted - current_worker_ids
        if removed:
            current.filter(worker_id__in=removed).update(ended_at=now)
        WorkerGroupAssignment.objects.bulk_create([
            WorkerGroupAssignment(worker_id=worker_id, group=group, assigned_by=actor.user)
            for worker_id in sorted(added)
        ])
        AuditLog.objects.create(
            actor=actor.user,
            programme=group.programme,
            action="behaviour_group_workers_updated",
            target=str(group.id),
            detail={"addedWorkerIds": sorted(added), "removedWorkerIds": sorted(removed)},
        )
    return group


def reopen_restorative(actor, restoration_id, reason=""):
    reason = str(reason or "").strip()
    if len(reason) > 2000:
        raise BehaviourError("Reason must be 2,000 characters or fewer")
    restoration = RestorativeSession.objects.select_related(
        "incident", "incident__programme", "player", "group",
    ).filter(pk=restoration_id).first()
    if not restoration or not worker_manages_group(actor, restoration.group_id):
        raise BehaviourError("Restorative session not found", 404)
    with transaction.atomic():
        locked = RestorativeSession.objects.select_for_update().select_related(
            "incident", "incident__programme", "player", "group",
        ).get(pk=restoration.pk)
        if locked.incident.revoked_at or locked.status == "cancelled":
            raise BehaviourError("This card was revoked.", 409)
        if locked.status != "completed":
            raise BehaviourError("Only a completed 1-to-1 can be reopened.", 409)
        locked.status = "outstanding"
        locked.completed_by = None
        locked.completed_at = None
        # keep notes history by appending? better keep previous notes but mark reopened; 
        # simplest: preserve notes, add reopen note.
        reopen_note = reason or "Another 1-to-1 arranged"
        locked.notes = (locked.notes + "\n" if locked.notes else "") + f"[Reopened] {reopen_note}"
        locked.save(update_fields=["status", "completed_by", "completed_at", "notes"])
        restriction = AccountRestriction.objects.filter(incident=locked.incident).first()
        if restriction:
            RestrictionEvent.objects.create(
                restriction=restriction,
                kind="restoration_reopened",
                actor=actor.user,
                note=reopen_note,
            )
        AuditLog.objects.create(
            actor=actor.user,
            programme=locked.incident.programme,
            action="behaviour_restoration_reopened",
            target=str(locked.player_id),
            detail={
                "restorationId": locked.id,
                "incidentId": locked.incident_id,
                "groupId": locked.group_id,
                "reason": reopen_note,
            },
        )
    return locked
