from core.models import Group, Profile

from .models import Incident


def staff_actor(request):
    from api.common import profile_for

    profile = profile_for(request)
    if profile and profile.role in {"worker", "admin"}:
        return profile
    return None


def is_admin(actor):
    return bool(actor and actor.role == "admin")


def actor_programme(actor):
    """The active programme instance a staff member is operating in."""
    if not actor:
        return None
    from api.common import active_programme_for

    return active_programme_for(actor)


def manageable_groups(actor):
    """Staff see every group in the programme instance they are operating in."""
    if not actor:
        return Group.objects.none()
    programme = actor_programme(actor)
    if not programme:
        return Group.objects.none()
    return Group.objects.filter(programme=programme)


def worker_manages_group(actor, group_id):
    if not actor:
        return False
    programme = actor_programme(actor)
    if not programme:
        return False
    return Group.objects.filter(pk=group_id, programme=programme).exists()


def get_manageable_group(actor, group_id):
    return manageable_groups(actor).filter(pk=group_id).first()


def group_players(group):
    from api.common import profiles_in_programme

    return Profile.objects.filter(
        role="youth",
        user__is_active=True,
        groups=group,
        id__in=profiles_in_programme(group.programme).values("id"),
    ).select_related("user").distinct()


def get_group_player(actor, group_id, player_id):
    group = get_manageable_group(actor, group_id)
    if not group:
        return None, None
    player = group_players(group).filter(pk=player_id).first()
    return group, player


def scoped_incidents_queryset(queryset, actor):
    """Limit incidents to the staff member's active programme instance."""
    programme = actor_programme(actor)
    if not programme:
        return queryset.none()
    return queryset.filter(origin_group__programme=programme)


def visible_incidents(actor):
    return scoped_incidents_queryset(Incident.objects.all(), actor)


def player_in_scope(actor, player):
    if not actor or not player:
        return False
    programme = actor_programme(actor)
    if not programme:
        return False
    from api.common import profiles_in_programme

    return profiles_in_programme(programme).filter(pk=player.pk).exists()
