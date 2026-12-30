from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from core.models import Attendance, ProgrammeMemberProgress, XPTransaction
from core.services import (
    attendance_streak_multiplier,
    programme_local_date,
    scheduled_attendance_streak,
)

from .models import (
    AccountRestriction,
    AttendanceReset,
    RestrictionEvent,
    restriction_label,
    restriction_priority,
)
from .rules import (
    FROZEN_RESTRICTIONS,
    RESTRICTION_LABELS,
    RESTRICTION_MAINTENANCE,
    RESTRICTION_RESTORATIVE,
    RESTRICTION_SESSION,
)

REVERSAL_SOURCE = "behaviour_attendance_reversal"
REVOCATION_SOURCE = "behaviour_revocation"
PRIORITY_BY_KIND = {
    RESTRICTION_SESSION: 1,
    RESTRICTION_RESTORATIVE: 2,
    RESTRICTION_MAINTENANCE: 3,
}


def programme_zone(programme):
    config = programme.login_reward_config if isinstance(programme.login_reward_config, dict) else {}
    try:
        return ZoneInfo(str(config.get("timezone") or settings.TIME_ZONE))
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.get_current_timezone()


def local_day_bounds(programme, local_date):
    zone = programme_zone(programme)
    start = datetime.combine(local_date, time.min, tzinfo=zone)
    end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=zone)
    return start, end


def current_local_date(programme, moment=None):
    return programme_local_date(programme, moment or timezone.now())


def expire_due_restrictions(player_ids=None, now=None):
    """Close elapsed cooldowns and append their expiry history."""
    now = now or timezone.now()
    qs = AccountRestriction.objects.filter(ended_at__isnull=True, expires_at__lte=now)
    if player_ids is not None:
        qs = qs.filter(player_id__in=list(player_ids))
    with transaction.atomic():
        due = list(qs.select_for_update().only("id", "ended_at"))
        if not due:
            return 0
        ids = [row.id for row in due]
        AccountRestriction.objects.filter(pk__in=ids, ended_at__isnull=True).update(
            ended_at=now, end_reason="expired", unlock_reason="Session ended",
        )
        RestrictionEvent.objects.bulk_create([
            RestrictionEvent(
                restriction_id=row_id,
                kind="expired",
                note="Session ended",
                created_at=now,
            )
            for row_id in ids
        ])
    return len(ids)


def active_restrictions_for(player_ids, now=None):
    now = now or timezone.now()
    expire_due_restrictions(player_ids, now)
    return list(
        AccountRestriction.objects.filter(
            player_id__in=list(player_ids), ended_at__isnull=True,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .select_related("incident", "incident__origin_group")
    )


def frozen_restriction_for(player, now=None):
    """Return the highest-priority active restriction that freezes the account."""
    if not player:
        return None
    rows = active_restrictions_for([player.id], now)
    frozen = [
        row for row in rows
        if row.kind in FROZEN_RESTRICTIONS and not row.incident.revoked_at
    ]
    if not frozen:
        return None
    return max(frozen, key=lambda row: PRIORITY_BY_KIND.get(row.kind, 0))


def status_from_restrictions(restrictions, extra_kind=None):
    kinds = [row.kind for row in restrictions]
    if extra_kind:
        kinds.append(extra_kind)
    if not kinds:
        return {"code": "clear", "label": "Clear", "restricted": False, "activeCount": 0}
    top = max(kinds, key=lambda kind: PRIORITY_BY_KIND.get(kind, 0))
    return {
        "code": top,
        "label": RESTRICTION_LABELS.get(top, top),
        "restricted": True,
        "activeCount": len(kinds),
    }


def player_status(player_id, now=None):
    now = now or timezone.now()
    return status_from_restrictions(active_restrictions_for([player_id], now))


def streak_for(player, programme, moment=None):
    return scheduled_attendance_streak(player, programme, moment or timezone.now())


def multiplier_for(programme, streak):
    value = attendance_streak_multiplier(programme, streak)
    return Decimal(str(value)).quantize(Decimal("0.01"))


def attendance_award_available(player, programme, local_date):
    """Return today's attendance XP not yet reversed by a behaviour incident."""
    if not Attendance.objects.filter(
        participant=player, programme=programme, attendance_date=local_date,
    ).exists():
        return 0
    start, end = local_day_bounds(programme, local_date)
    rows = XPTransaction.objects.filter(
        target=player,
        programme=programme,
        created_at__gte=start,
        created_at__lt=end,
        source__in=["attendance", REVERSAL_SOURCE, REVOCATION_SOURCE],
    ).values_list("amount", flat=True)
    return max(0, sum(int(amount) for amount in rows))


def apply_attendance_reset(player, programme, local_date, incident, amount, actor):
    """Record the reset, reverse available points and mirror the zero streak."""
    AttendanceReset.objects.create(
        player=player,
        programme=programme,
        incident=incident,
        effective_date=local_date,
    )
    transaction_row = None
    if amount > 0:
        from core.services import award_xp

        transaction_row, _ = award_xp(
            target=player,
            actor=actor,
            amount=-amount,
            source=REVERSAL_SOURCE,
            reason=f"Attendance point removed by behaviour incident #{incident.id}",
            notify=False,
            programme=programme,
            evaluate_rungs=False,
        )
    progress = ProgrammeMemberProgress.objects.filter(
        profile=player, programme=programme,
    ).first()
    if progress:
        progress.streak = 0
        progress.save(update_fields=["streak", "updated_at"])
    if player.programme_id == programme.id:
        player.streak = 0
        player.save(update_fields=["streak", "updated_at"])
    return transaction_row


def attendance_blocked_today(player, programme, local_date):
    return AttendanceReset.objects.filter(
        player=player, programme=programme, effective_date=local_date,
    ).exists()


def account_summary(player_id, now=None):
    rows = active_restrictions_for([player_id], now)
    return status_from_restrictions(rows), rows


def restriction_priority_value(kind):
    return restriction_priority(kind)


def restriction_display(kind):
    return restriction_label(kind)
