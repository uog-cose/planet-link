from django.urls import path

from . import views

urlpatterns = [
    path("meta/", views.meta, name="behaviour_meta"),
    path("restriction/", views.restriction_state, name="behaviour_restriction_state"),
    path("groups/", views.groups, name="behaviour_groups"),
    path("players/", views.players, name="behaviour_players"),
    path("groups/<int:group_id>/players/", views.group_players, name="behaviour_group_players"),
    path("players/<int:player_id>/timeline/", views.player_timeline, name="behaviour_player_timeline"),
    path("cards/preview/", views.card_preview, name="behaviour_card_preview"),
    path("cards/", views.cards, name="behaviour_cards"),
    path("restrictions/<int:restriction_id>/unlock/", views.restriction_unlock, name="behaviour_restriction_unlock"),
    path("restorations/", views.restorations, name="behaviour_restorations"),
    path("restorations/<int:restoration_id>/complete/", views.restoration_complete, name="behaviour_restoration_complete"),
    path("restorations/<int:restoration_id>/reopen/", views.restoration_reopen, name="behaviour_restoration_reopen"),
    path("incidents/<int:incident_id>/", views.incident_detail, name="behaviour_incident_detail"),
    path("incidents/", views.incidents, name="behaviour_incidents"),
    path("incidents/<int:incident_id>/revoke/", views.incident_revoke, name="behaviour_incident_revoke"),
    path("stats/", views.stats, name="behaviour_stats"),
    path("assignments/", views.assignments, name="behaviour_assignments"),
]
