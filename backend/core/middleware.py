import hashlib
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone as datetime_timezone
from django.http import JsonResponse, HttpResponse
from django.db import IntegrityError
from django.utils import timezone
from .models import IdempotencyRecord, RefreshToken
from .session import IDLE_ACTIVITY_SESSION_KEY, IDLE_TIMEOUT_SECONDS

logger = logging.getLogger('youthquest.request')
_REQUEST_ID = re.compile(r'^[A-Za-z0-9._:-]{1,64}$')

IDEMPOTENCY_METHODS={'POST','PUT','PATCH','DELETE'}
IDEMPOTENCY_EXCLUDE={'/api/auth/login/','/api/auth/refresh/','/api/auth/logout/','/api/auth/activity/','/api/csrf/'}

def _idempotency_key(request):
    key=request.headers.get('X-Idempotency-Key','').strip()
    return key if _REQUEST_ID.fullmatch(key) else None


class IdleSessionMiddleware:
    """Enforce the 12-hour inactivity limit before any authenticated API work.

    Activity timestamps are written only by the explicit activity endpoint;
    dashboard polling and background refreshes therefore cannot keep a session
    alive indefinitely. Refresh-token validation provides the same protection
    when the Django session cookie has already expired.
    """

    EXEMPT_PATHS = {"/api/auth/login/", "/api/csrf/", "/api/health/"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (not request.path.startswith("/api/") or not user
                or not user.is_authenticated or request.path in self.EXEMPT_PATHS):
            return self.get_response(request)

        now = timezone.now()
        last_activity = request.session.get(IDLE_ACTIVITY_SESSION_KEY)
        if last_activity is None:
            # Existing sessions predate this policy. Recover their best available
            # activity time from the refresh token rather than expiring everyone
            # immediately on deployment.
            raw_token = request.COOKIES.get("yq_refresh", "")
            if raw_token:
                token = RefreshToken.objects.filter(
                    token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
                    revoked_at__isnull=True,
                ).first()
                if token:
                    last_activity = (token.last_activity_at or token.last_used_at or token.created_at).timestamp()
            if last_activity is None:
                last_activity = now.timestamp()
            request.session[IDLE_ACTIVITY_SESSION_KEY] = last_activity
            remember_me = bool(request.session.get("remember_me", True))
            request.session.set_expiry(IDLE_TIMEOUT_SECONDS if remember_me else 0)

        try:
            last_activity_at = datetime.fromtimestamp(float(last_activity), tz=datetime_timezone.utc)
        except (TypeError, ValueError, OverflowError, OSError):
            last_activity_at = now
            request.session[IDLE_ACTIVITY_SESSION_KEY] = now.timestamp()

        if (now - last_activity_at).total_seconds() >= IDLE_TIMEOUT_SECONDS:
            raw_token = request.COOKIES.get("yq_refresh", "")
            if raw_token:
                token = RefreshToken.objects.filter(
                    token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
                ).first()
                if token:
                    RefreshToken.objects.filter(
                        family_id=token.family_id, revoked_at__isnull=True,
                    ).update(revoked_at=now)

            from django.contrib.auth import logout
            logout(request)
            response = JsonResponse({"detail": "Your session expired after 12 hours of inactivity. Please sign in again."}, status=401)
            response.delete_cookie("yq_refresh", path="/")
            return response

        return self.get_response(request)


class RequestIdMiddleware:
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        candidate = request.headers.get('X-Request-ID', '')
        request.request_id = candidate if _REQUEST_ID.fullmatch(candidate) else str(uuid.uuid4())
        # Validate JSON bodies once at the API boundary. This prevents individual
        # endpoints from accidentally treating malformed JSON as an empty object.
        if request.path.startswith('/api/') and request.body and request.content_type == 'application/json':
            try:
                parsed = json.loads(request.body)
                if not isinstance(parsed, dict):
                    return JsonResponse({'detail': 'JSON request body must be an object.'}, status=400, headers={'X-Request-ID': request.request_id})
            except (TypeError, ValueError):
                return JsonResponse({'detail': 'Invalid JSON request body.'}, status=400, headers={'X-Request-ID': request.request_id})
        idem_key = _idempotency_key(request) if request.method in IDEMPOTENCY_METHODS and request.path.startswith('/api/') and request.path not in IDEMPOTENCY_EXCLUDE and getattr(request.user, 'is_authenticated', False) else None
        if idem_key:
            # Keep the replay store bounded without adding a scheduled job dependency.
            if request.request_id.endswith('0'):
                IdempotencyRecord.objects.filter(created_at__lt=timezone.now()-timedelta(days=7)).delete()
            existing=IdempotencyRecord.objects.filter(user=request.user,path=request.path,request_key=idem_key).first()
            if existing:
                response=HttpResponse(existing.response_body,status=existing.status_code,content_type=existing.content_type)
                response['X-Idempotency-Replay']='true'
                response['X-Request-ID']=request.request_id
                return response
        try:
            response = self.get_response(request)
        except (TypeError, ValueError) as exc:
            # Bad client input must never become a raw HTML 500 response.
            # Keep the real exception in server logs, but expose only a safe
            # validation message to API clients.
            logger.warning(
                'request_invalid request_id=%s method=%s path=%s error=%s',
                request.request_id, request.method, request.path, exc,
            )
            if request.path.startswith('/api/'):
                response = JsonResponse({'detail': 'Invalid request data.'}, status=400)
            else:
                raise
        except Exception:
            logger.exception('request_failed request_id=%s method=%s path=%s', request.request_id, request.method, request.path)
            if request.path.startswith('/api/'):
                # Never leak exception details, SQL, filesystem paths, or
                # framework tracebacks through the API.
                response = JsonResponse({'detail': 'An unexpected server error occurred.'}, status=500)
            else:
                raise
        if idem_key and 'application/json' in (response.get('Content-Type','')) and not getattr(response, 'streaming', False):
            try:
                IdempotencyRecord.objects.create(user=request.user,path=request.path,request_key=idem_key,status_code=response.status_code,content_type=response.get('Content-Type','application/json'),response_body=response.content.decode('utf-8'))
            except IntegrityError:
                # Another identical request completed first; its response is authoritative.
                pass
        response['X-Request-ID'] = request.request_id
        logger.info('request_complete request_id=%s method=%s path=%s status=%s', request.request_id, request.method, request.path, response.status_code)
        return response
