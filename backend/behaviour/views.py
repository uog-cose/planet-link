from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from api.common import ok, parse_json, profile_for, safe_int

from . import selectors
from .models import Incident, IncidentCategory, RestorativeSession
from .permissions import get_manageable_group, is_admin, staff_actor
from .rules import CARD_TYPES, LEVEL_DESCRIPTIONS, LEVEL_LABELS
from .serializers import category_payload, incident_payload, restoration_payload
from .selectors import get_player_for_timeline, incident_base_qs
from .services import (
    BehaviourError,
    complete_restorative,
    issue_card,
    preview_card,
    reopen_restorative,
    revoke_card,
    unlock_restriction,
    update_worker_assignments,
)


def _error(message, status=400, **extra):
    return JsonResponse({"detail": message, **extra}, status=status)


def _staff(request):
    actor = staff_actor(request)
    if actor:
        return actor, None
    if not profile_for(request):
        return None, _error("Authentication required", 401)
    return None, _error("Forbidden", 403)


def _admin(request):
    actor, error = _staff(request)
    if error:
        return None, error
    if not is_admin(actor):
        return None, _error("Only administrators can access this resource", 403)
    return actor, None


def _int(value):
    try:
        return safe_int(value, minimum=1)
    except ValueError:
        return None


@require_http_methods(["GET"])
def meta(request):
    actor, error = _staff(request)
    if error:
        return error
    categories = [
        {**category_payload(row), "levelLabel": LEVEL_LABELS.get(row.level, "")}
        for row in IncidentCategory.objects.filter(active=True).order_by("level", "label", "id")
    ]
    return ok({
        "role": actor.role,
        "categories": categories,
        "cardTypes": [{"value": value, "label": label} for value, label in CARD_TYPES],
        "levels": [
            {
                "level": level,
                "label": label,
                "description": LEVEL_DESCRIPTIONS[level],
                "shortLabel": {1: "Warning", 2: "Cooldown", 3: "Restorative lock", 4: "Maintenance pause"}[level],
            }
            for level, label in LEVEL_LABELS.items()
        ],
    })


@require_http_methods(["GET"])
def restriction_state(request):
    """Publicly scoped warning for a frozen youth account."""
    profile = profile_for(request)
    if not profile:
        return _error("Authentication required", 401)
    if profile.role != "youth":
        return ok({"locked": False})
    return ok(selectors.player_frozen_warning(profile))


@require_http_methods(["GET"])
def groups(request):
    actor, error = _staff(request)
    if error:
        return error
    return ok(selectors.groups_overview(actor))


@require_http_methods(["GET"])
def players(request):
    actor, error = _staff(request)
    if error:
        return error
    return ok(selectors.players_overview(actor, request.GET))


@require_http_methods(["GET"])
def group_players(request, group_id):
    actor, error = _staff(request)
    if error:
        return error
    group = get_manageable_group(actor, group_id)
    if not group:
        return _error("Group not found", 404)
    return ok(selectors.group_roster(actor, group, request.GET))


@require_http_methods(["GET"])
def player_timeline(request, player_id):
    actor, error = _staff(request)
    if error:
        return error
    player = get_player_for_timeline(actor, player_id)
    if not player:
        return _error("Player not found", 404)
    return ok(selectors.player_timeline(actor, player, request.GET))


@require_http_methods(["POST"])
def card_preview(request):
    actor, error = _staff(request)
    if error:
        return error
    body = parse_json(request)
    if body is None:
        return _error("Invalid JSON")
    try:
        return ok(preview_card(actor, body))
    except BehaviourError as exc:
        return _error(exc.detail, exc.status, **({"preview": exc.data} if exc.data else {}))


@require_http_methods(["POST"])
def cards(request):
    actor, error = _staff(request)
    if error:
        return error
    body = parse_json(request)
    if body is None:
        return _error("Invalid JSON")
    try:
        incident, created = issue_card(actor, body)
    except BehaviourError as exc:
        extra = {"preview": exc.data} if exc.data else {}
        return _error(exc.detail, exc.status, **extra)
    full = incident_base_qs().get(pk=incident.pk)
    return ok(
        {"incident": incident_payload(full), "created": created},
        status=201 if created else 200,
    )


@require_http_methods(["POST"])
def incident_revoke(request, incident_id):
    actor, error = _staff(request)
    if error:
        return error
    body = parse_json(request) or {}
    try:
        incident = revoke_card(actor, incident_id, body.get("reason"))
    except BehaviourError as exc:
        return _error(exc.detail, exc.status)
    full = incident_base_qs().get(pk=incident.pk)
    return ok({"ok": True, "incident": incident_payload(full)})


@require_http_methods(["GET"])
def incident_detail(request, incident_id):
    actor, error = _staff(request)
    if error:
        return error
    incident = Incident.objects.select_related(
        "player", "origin_group", "programme", "session",
    ).get(pk=incident_id)
    full = incident_base_qs().get(pk=incident.pk)
    return ok({"ok": True, "incident": incident_payload(full)})


@require_http_methods(["POST"])
def restriction_unlock(request, restriction_id):
    actor, error = _staff(request)
    if error:
        return error
    body = parse_json(request) or {}
    try:
        row = unlock_restriction(actor, restriction_id, body.get("reason"))
    except BehaviourError as exc:
        return _error(exc.detail, exc.status)
    return ok({"ok": True, "restrictionId": row.id})


@require_http_methods(["GET"])
def restorations(request):
    actor, error = _staff(request)
    if error:
        return error
    return ok(selectors.restoration_feed(actor, request.GET))


@require_http_methods(["POST"])
def restoration_complete(request, restoration_id):
    actor, error = _staff(request)
    if error:
        return error
    body = parse_json(request) or {}
    try:
        complete_restorative(actor, restoration_id, body.get("notes"))
    except BehaviourError as exc:
        return _error(exc.detail, exc.status)
    row = RestorativeSession.objects.select_related(
        "incident", "incident__issued_by", "player", "group", "completed_by",
    ).get(pk=restoration_id)
    return ok({"ok": True, "restoration": restoration_payload(row)})


@require_http_methods(["POST"])
def restoration_reopen(request, restoration_id):
    actor, error = _staff(request)
    if error:
        return error
    body = parse_json(request) or {}
    try:
        reopen_restorative(actor, restoration_id, body.get("reason"))
    except BehaviourError as exc:
        return _error(exc.detail, exc.status)
    row = RestorativeSession.objects.select_related(
        "incident", "incident__issued_by", "player", "group", "completed_by",
    ).get(pk=restoration_id)
    return ok({"ok": True, "restoration": restoration_payload(row)})


@require_http_methods(["GET"])
def incidents(request):
    actor, error = _staff(request)
    if error:
        return error
    return ok(selectors.incident_feed(actor, request.GET))


@require_http_methods(["GET"])
def stats(request):
    actor, error = _admin(request)
    if error:
        return error
    return ok(selectors.stats_payload(actor, request.GET))


@require_http_methods(["GET", "POST"])
def assignments(request):
    actor, error = _admin(request)
    if error:
        return error
    if request.method == "GET":
        return ok(selectors.assignments_data(actor))
    body = parse_json(request)
    if body is None:
        return _error("Invalid JSON")
    group_id = _int(body.get("groupId"))
    if not group_id:
        return _error("Group is required")
    try:
        update_worker_assignments(actor, group_id, body.get("workerIds", []))
    except BehaviourError as exc:
        return _error(exc.detail, exc.status)
    return ok(selectors.assignments_data(actor))
