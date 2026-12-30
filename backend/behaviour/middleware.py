from django.http import JsonResponse
from django.utils import timezone
from django.db.models import Q

from .models import AccountRestriction
from .rules import (
    FROZEN_RESTRICTIONS,
    RESTRICTION_MAINTENANCE,
    RESTRICTION_MESSAGES,
    RESTRICTION_RESTORATIVE,
    RESTRICTION_SESSION,
)

BLOCKED_PATH_PREFIXES = (
    "/api/attendance/scan/",
    "/api/event-attendance/",
    "/api/games/start/",
    "/api/games/submit/",
    "/api/games/finish/",
    "/api/skills/progress/",
    "/api/scratch/claim/",
    "/api/drawings/submit/",
    "/api/drawings/finish/",
    "/api/public/points-request/",
    "/api/points/qr/",
    "/api/points/public-requests/",
)

# Kinds that require a 1-to-1 but should NOT block account actions
# (Level 3 restorative_lock: account stays accessible, only Level 4 freezes).
EXEMPT_FROM_BLOCKED_ACTION = {RESTRICTION_RESTORATIVE}

# A frozen account may only load its warning screen and manage its session.
FROZEN_ALLOWED_PATHS = {
    "/api/auth/me/",
    "/api/auth/logout/",
    "/api/auth/activity/",
    "/api/auth/refresh/",
    "/api/auth/login/",
    "/api/behaviour/restriction/",
}


def _is_blocked_action(request):
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return False
    path = request.path
    return any(path.startswith(prefix) for prefix in BLOCKED_PATH_PREFIXES)


def _active_restriction_kinds(profile, now):
    return list(
        AccountRestriction.objects.filter(
            player=profile,
            ended_at__isnull=True,
            incident__revoked_at__isnull=True,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .values_list("kind", flat=True)
    )


def _frozen_message(kinds):
    kind = (
        RESTRICTION_MAINTENANCE
        if RESTRICTION_MAINTENANCE in kinds
        else RESTRICTION_RESTORATIVE
    )
    return RESTRICTION_MESSAGES.get(
        kind, "Your account is paused until you complete a 1-to-1 with a youth worker."
    )


class BehaviourRestrictionMiddleware:
    """Lock frozen accounts to one warning screen and pause other actions."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            profile = getattr(user, "profile", None)
            if profile and profile.role == "youth":
                now = timezone.now()
                kinds = _active_restriction_kinds(profile, now)
                frozen = [kind for kind in kinds if kind in FROZEN_RESTRICTIONS]
                if frozen:
                    if request.path not in FROZEN_ALLOWED_PATHS:
                        return JsonResponse(
                            {
                                "detail": _frozen_message(frozen),
                                "code": "behaviour_frozen",
                            },
                            status=423,
                        )
                elif kinds and _is_blocked_action(request):
                    # Do not block actions when an exempt restriction kind is active
                    # (Level 3 restorative_lock: account stays accessible, 1-to-1 needed).
                    # Level 4 maintenance_pause still triggers the full freeze.
                    if any(k in EXEMPT_FROM_BLOCKED_ACTION for k in kinds):
                        pass  # allow the request through
                    else:
                        return JsonResponse(
                            {
                                "detail": "Your account is paused. Speak to your youth worker before continuing.",
                                "code": "behaviour_restricted",
                            },
                            status=423,
                        )
        return self.get_response(request)
