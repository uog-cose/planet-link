"""Shared inactivity-session policy for browser and refresh-token auth."""
from django.utils import timezone

IDLE_TIMEOUT_SECONDS = 12 * 60 * 60
IDLE_ACTIVITY_SESSION_KEY = "yq_last_activity_at"


def mark_session_activity(request):
    """Persist a genuine user-activity timestamp and a sliding session expiry."""
    request.session[IDLE_ACTIVITY_SESSION_KEY] = timezone.now().timestamp()
    remember_me = bool(request.session.get("remember_me", True))
    request.session.set_expiry(IDLE_TIMEOUT_SECONDS if remember_me else 0)
