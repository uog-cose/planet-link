import json
import uuid
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.utils import timezone

from core.models import (
    Attendance,
    AttendanceSession,
    AuditLog,
    Group,
    Notification,
    Programme,
    ProgrammeMemberProgress,
    Profile,
)
from core.services import award_xp

from .models import (
    AccountRestriction,
    AttendanceReset,
    Incident,
    RestorativeSession,
)
from .selectors import player_dashboard_behaviour
from .state import attendance_award_available, current_local_date


class BehaviourApiTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name="Programme", location="Site")
        self.other_programme = Programme.objects.create(name="Other", location="Site")
        self.admin_user = User.objects.create_user("admin", password="YouthQuest123!")
        self.admin = Profile.objects.create(
            user=self.admin_user, role="admin", gamertag="Admin", programme=self.programme
        )
        self.worker_user = User.objects.create_user("worker", password="YouthQuest123!")
        self.worker = Profile.objects.create(
            user=self.worker_user, role="worker", gamertag="Worker", programme=self.programme
        )
        self.outsider_user = User.objects.create_user("outsider", password="YouthQuest123!")
        self.outsider = Profile.objects.create(
            user=self.outsider_user,
            role="worker",
            gamertag="Outsider",
            programme=self.other_programme,
        )
        self.player_user = User.objects.create_user("player", password="YouthQuest123!")
        self.player = Profile.objects.create(
            user=self.player_user, role="youth", gamertag="Player One", programme=self.programme
        )
        self.group = Group.objects.create(name="Group A", programme=self.programme)
        self.group.members.add(self.player)
        self.other_group = Group.objects.create(name="Group B", programme=self.programme)
        self.other_group.members.add(self.player)
        self.foreign_player_user = User.objects.create_user("foreign", password="YouthQuest123!")
        self.foreign_player = Profile.objects.create(
            user=self.foreign_player_user,
            role="youth",
            gamertag="Foreign Player",
            programme=self.other_programme,
        )
        self.foreign_group = Group.objects.create(name="Foreign Group", programme=self.other_programme)
        self.foreign_group.members.add(self.foreign_player)

    def login(self, username):
        self.client.logout()
        cache.clear()
        response = self.client.post(
            "/api/auth/login/",
            data=json.dumps({"username": username, "password": "YouthQuest123!"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

    def post(self, path, body):
        return self.client.post(path, data=json.dumps(body), content_type="application/json")

    def preview(self, **overrides):
        body = {
            "groupId": self.group.id,
            "playerId": self.player.id,
            "level": 1,
            "description": "Phone used during group activity",
        }
        body.update(overrides)
        return self.post("/api/behaviour/cards/preview/", body)

    def issue(self, preview, key=None, level=None, **overrides):
        requested_level = level
        if requested_level is None:
            requested_level = 1 if preview["cardType"] == "yellow" else preview["level"]
        body = {
            "groupId": self.group.id,
            "playerId": self.player.id,
            "level": requested_level,
            "description": preview["description"],
            "previewToken": preview["previewToken"],
            "idempotencyKey": key or str(uuid.uuid4()),
        }
        body.update(overrides)
        return self.post("/api/behaviour/cards/", body)

    def test_workers_see_all_groups_and_players_in_their_instance(self):
        groups = self.client.get("/api/behaviour/groups/")
        self.assertEqual(groups.status_code, 401)
        self.login("worker")
        groups = self.client.get("/api/behaviour/groups/").json()["groups"]
        self.assertEqual(
            {row["id"] for row in groups},
            {self.group.id, self.other_group.id},
        )
        players = self.client.get("/api/behaviour/players/").json()["items"]
        self.assertEqual([row["id"] for row in players], [self.player.id])
        self.assertEqual(
            {group["id"] for group in players[0]["groups"]},
            {self.group.id, self.other_group.id},
        )
        self.assertEqual(
            self.client.get(f"/api/behaviour/groups/{self.group.id}/players/").status_code,
            200,
        )
        self.assertEqual(
            self.client.get(f"/api/behaviour/groups/{self.foreign_group.id}/players/").status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/api/behaviour/players/{self.foreign_player.id}/timeline/").status_code,
            404,
        )
        denied_preview = self.preview(
            groupId=self.foreign_group.id,
            playerId=self.foreign_player.id,
        )
        self.assertEqual(denied_preview.status_code, 404)

    def test_workers_can_search_all_players_in_instance(self):
        self.login("worker")
        result = self.client.get("/api/behaviour/players/?q=Player").json()
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["items"][0]["gamertag"], "Player One")
        empty = self.client.get("/api/behaviour/players/?q=Foreign").json()
        self.assertEqual(empty["count"], 0)

    def test_admin_sees_selected_programme_only_and_switch_updates_scope(self):
        self.login("admin")
        groups = self.client.get("/api/behaviour/groups/").json()["groups"]
        self.assertEqual(
            {row["id"] for row in groups},
            {self.group.id, self.other_group.id},
        )
        players = self.client.get("/api/behaviour/players/").json()["items"]
        self.assertEqual([row["id"] for row in players], [self.player.id])
        self.assertEqual(
            self.client.get(f"/api/behaviour/groups/{self.foreign_group.id}/players/").status_code,
            404,
        )
        switched = self.post(
            "/api/admin/instances/",
            {"action": "switch", "programmeId": self.other_programme.id},
        )
        self.assertEqual(switched.status_code, 200)
        groups = self.client.get("/api/behaviour/groups/").json()["groups"]
        self.assertEqual({row["id"] for row in groups}, {self.foreign_group.id})
        players = self.client.get("/api/behaviour/players/").json()["items"]
        self.assertEqual([row["id"] for row in players], [self.foreign_player.id])
        self.assertEqual(
            self.client.get(f"/api/behaviour/groups/{self.group.id}/players/").status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/api/behaviour/players/{self.player.id}/timeline/").status_code,
            404,
        )

    def test_only_admin_can_access_stats(self):
        self.login("worker")
        self.assertEqual(self.client.get("/api/behaviour/stats/").status_code, 403)
        self.assertEqual(self.client.get("/api/behaviour/assignments/").status_code, 403)
        self.login("admin")
        self.assertEqual(self.client.get("/api/behaviour/stats/").status_code, 200)
        self.assertEqual(self.client.get("/api/behaviour/assignments/").status_code, 200)

    def test_card_validation_requires_level_and_description(self):
        self.login("worker")
        self.assertEqual(self.preview(level=None).status_code, 400)
        self.assertEqual(self.preview(level=5).status_code, 400)
        self.assertEqual(self.preview(description="").status_code, 400)
        self.assertEqual(self.preview(level=2).status_code, 200)

    def test_free_text_reason_and_levels_one_to_four(self):
        self.login("worker")
        for level, expected_type, restriction_kind in (
            (1, "yellow", None),
            (2, "red", "session_cooldown"),
            (3, "red", "restorative_lock"),
            (4, "red", "maintenance_pause"),
        ):
            player_user = User.objects.create_user(f"p{level}", password="YouthQuest123!")
            player = Profile.objects.create(
                user=player_user, role="youth", gamertag=f"Player {level}", programme=self.programme
            )
            group = Group.objects.create(name=f"Group {level}", programme=self.programme)
            group.members.add(player)
            preview = self.preview(
                groupId=group.id,
                playerId=player.id,
                level=level,
                description=f"Free text reason for level {level}",
            )
            self.assertEqual(preview.status_code, 200)
            data = preview.json()
            self.assertEqual(data["cardType"], expected_type)
            self.assertEqual(data["level"], level)
            self.assertEqual(data["description"], f"Free text reason for level {level}")
            if restriction_kind:
                self.assertEqual(data["restriction"]["kind"], restriction_kind)
            else:
                self.assertIsNone(data["restriction"])
            issued = self.issue(
                data,
                groupId=group.id,
                playerId=player.id,
                level=level,
            )
            self.assertEqual(issued.status_code, 201)

    def test_yellow_card_and_second_yellow_escalation(self):
        self.login("worker")
        first = self.preview(level=1)
        self.assertEqual(first.status_code, 200)
        first_data = first.json()
        self.assertEqual(first_data["level"], 1)
        self.assertFalse(first_data["autoEscalated"])
        self.assertIsNone(first_data["restriction"])

        response = self.issue(first_data, level=1)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["created"])
        self.assertEqual(Incident.objects.filter(player=self.player).count(), 1)

        second = self.preview(level=1).json()
        self.assertEqual(second["level"], 2)
        self.assertTrue(second["autoEscalated"])
        self.assertEqual(second["restriction"]["kind"], "session_cooldown")
        self.assertEqual(second["streakAfter"], 0)
        self.assertEqual(second["multiplierAfter"], 1.0)
        response = self.issue(second, level=1)
        self.assertEqual(response.status_code, 201)
        incident = Incident.objects.filter(player=self.player, level=2).get()
        self.assertTrue(incident.auto_escalated)
        self.assertTrue(AccountRestriction.objects.filter(player=self.player, kind="session_cooldown").exists())
        self.assertTrue(AuditLog.objects.filter(action="behaviour_card_issued").count() >= 2)

        roster = self.client.get(f"/api/behaviour/groups/{self.group.id}/players/").json()
        self.assertEqual(roster["items"][0]["yellowCount"], 2)
        self.assertTrue(roster["items"][0]["status"]["restricted"])

    def test_duplicate_submission_is_idempotent(self):
        self.login("worker")
        preview = self.preview().json()
        key = str(uuid.uuid4())
        first = self.issue(preview, key=key, level=1)
        second = self.issue(preview, key=key, level=1)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.json()["created"])
        self.assertEqual(Incident.objects.count(), 1)
        conflict = self.issue(preview, key=key, level=1, description="Different description")
        self.assertEqual(conflict.status_code, 409)

    def test_preview_token_rejects_stale_state(self):
        self.login("worker")
        preview = self.preview(level=1).json()
        self.issue(preview, level=1)
        stale = self.issue(preview, level=1)
        self.assertEqual(stale.status_code, 409)
        self.assertIn("preview", stale.json())

    def test_red_card_level3_requires_restoration_before_unlock_and_keeps_history(self):
        self.login("worker")
        preview = self.preview(
            level=3,
            description="Vandalism in the community",
        )
        self.assertEqual(preview.status_code, 200)
        preview_data = preview.json()
        self.assertEqual(preview_data["level"], 3)
        self.assertEqual(preview_data["restriction"]["kind"], "restorative_lock")
        self.assertTrue(preview_data["restriction"]["requiredRestorative"])
        self.assertEqual(preview_data["streakAfter"], 0)
        self.assertEqual(preview_data["multiplierAfter"], 1.0)

        issued = self.issue(preview_data, level=3)
        self.assertEqual(issued.status_code, 201)
        restriction = AccountRestriction.objects.get(player=self.player, kind="restorative_lock")
        restoration = RestorativeSession.objects.get(player=self.player)
        self.assertEqual(restoration.status, "outstanding")

        blocked_unlock = self.post(
            f"/api/behaviour/restrictions/{restriction.id}/unlock/",
            {"reason": "Trying too early"},
        )
        self.assertEqual(blocked_unlock.status_code, 400)

        completed = self.post(
            f"/api/behaviour/restorations/{restoration.id}/complete/",
            {"notes": "1-to-1 held with worker"},
        )
        self.assertEqual(completed.status_code, 200)
        unlocked = self.post(
            f"/api/behaviour/restrictions/{restriction.id}/unlock/",
            {"reason": "1-to-1 completed and reviewed"},
        )
        self.assertEqual(unlocked.status_code, 200)

        timeline = self.client.get(f"/api/behaviour/players/{self.player.id}/timeline/").json()
        self.assertEqual(len(timeline["incidents"]), 1)
        incident = timeline["incidents"][0]
        self.assertEqual(incident["category"], "")
        self.assertEqual(incident["restriction"]["endReason"], "unlocked")
        self.assertEqual(incident["restoration"]["status"], "completed")
        kinds = [event["kind"] for event in incident["restriction"]["eventHistory"]]
        self.assertIn("issued", kinds)
        self.assertIn("restoration_completed", kinds)
        self.assertIn("unlocked", kinds)
        self.assertFalse(timeline["accountStatus"]["restricted"])

    def test_restriction_is_visible_across_groups_in_instance(self):
        self.login("worker")
        preview = self.preview(
            level=3,
            description="Community disturbance",
        ).json()
        self.issue(preview, level=3)
        roster = self.client.get(f"/api/behaviour/groups/{self.other_group.id}/players/").json()
        self.assertTrue(roster["items"][0]["status"]["restricted"])
        self.assertIn("Restorative lock", roster["items"][0]["restrictionLabels"])
        players = self.client.get("/api/behaviour/players/").json()["items"]
        self.assertTrue(players[0]["status"]["restricted"])

    def test_worker_from_another_instance_cannot_unlock(self):
        self.login("worker")
        preview = self.preview(level=3, description="Community disturbance").json()
        self.issue(preview, level=3)
        restriction = AccountRestriction.objects.get(player=self.player)
        self.login("outsider")
        response = self.post(
            f"/api/behaviour/restrictions/{restriction.id}/unlock/",
            {"reason": "Not my instance"},
        )
        self.assertEqual(response.status_code, 404)

    def test_card_notifies_player_and_dashboard_shows_penalty(self):
        self.login("worker")
        preview = self.preview(level=3, description="Community disturbance").json()
        issued = self.issue(preview, level=3)
        self.assertEqual(issued.status_code, 201)
        note = Notification.objects.filter(profile=self.player, kind="behaviour").first()
        self.assertIsNotNone(note)
        self.assertIn("Red card", note.title)
        summary = player_dashboard_behaviour(self.player, self.programme)
        self.assertTrue(summary["status"]["restricted"])
        self.assertEqual(len(summary["active"]), 1)
        self.assertEqual(summary["active"][0]["level"], 3)
        self.assertEqual(summary["active"][0]["restorativeStatus"], "outstanding")
        self.assertEqual(summary["outstandingRestorations"], 1)

    def test_worker_can_revoke_card_and_active_consequences_end(self):
        self.login("worker")
        preview = self.preview(level=3, description="Community disturbance").json()
        self.issue(preview, level=3)
        incident = Incident.objects.get(player=self.player, level=3)
        restriction = AccountRestriction.objects.get(incident=incident)
        restoration = RestorativeSession.objects.get(incident=incident)
        # Complete the 1-to-1 before revoking
        restoration.status = "completed"
        restoration.completed_by = self.worker_user
        restoration.completed_at = timezone.now()
        restoration.save()

        revoked = self.post(
            f"/api/behaviour/incidents/{incident.id}/revoke/",
            {"reason": "Recorded in error"},
        )
        self.assertEqual(revoked.status_code, 200)
        data = revoked.json()["incident"]
        self.assertTrue(data["revoked"])
        self.assertEqual(data["revokeReason"], "Recorded in error")
        self.assertEqual(data["restoration"]["status"], "completed")
        self.assertEqual(data["restriction"]["endReason"], "revoked")
        self.assertIsNotNone(data["restriction"]["endedAt"])
        restriction.refresh_from_db()
        restoration.refresh_from_db()
        self.assertIsNotNone(restriction.ended_at)
        self.assertEqual(restriction.end_reason, "revoked")
        self.assertEqual(restoration.status, "completed")
        note = Notification.objects.filter(
            profile=self.player, title="Card revoked",
        ).first()
        self.assertIsNotNone(note)
        self.assertEqual(note.kind, "behaviour_revoked")
        self.assertTrue(AuditLog.objects.filter(action="behaviour_card_revoked").exists())

        timeline = self.client.get(
            f"/api/behaviour/players/{self.player.id}/timeline/",
        ).json()
        self.assertTrue(timeline["incidents"][0]["revoked"])
        self.assertFalse(timeline["accountStatus"]["restricted"])
        event_kinds = [
            event["kind"]
            for event in timeline["incidents"][0]["restriction"]["eventHistory"]
        ]
        self.assertIn("revoked", event_kinds)

        again = self.post(
            f"/api/behaviour/incidents/{incident.id}/revoke/",
            {"reason": "Again"},
        )
        self.assertEqual(again.status_code, 409)
        blocked_complete = self.post(
            f"/api/behaviour/restorations/{restoration.id}/complete/",
            {"notes": "Too late"},
        )
        self.assertEqual(blocked_complete.status_code, 409)
        restorations = self.client.get("/api/behaviour/restorations/").json()
        # Completed 1-to-1 remains visible in history even after card revocation.
        self.assertEqual(restorations["count"], 1)
        self.assertEqual(restorations["items"][0]["status"], "completed")

    def test_revoked_yellow_does_not_escalate_next_yellow(self):
        self.login("worker")
        first = self.preview(level=1).json()
        issued = self.issue(first, level=1)
        self.assertEqual(issued.status_code, 201)
        incident_id = issued.json()["incident"]["id"]
        revoked = self.post(
            f"/api/behaviour/incidents/{incident_id}/revoke/",
            {"reason": "Mistake"},
        )
        self.assertEqual(revoked.status_code, 200)
        next_preview = self.preview(level=1).json()
        self.assertEqual(next_preview["level"], 1)
        self.assertFalse(next_preview["autoEscalated"])
        roster = self.client.get(
            f"/api/behaviour/groups/{self.group.id}/players/",
        ).json()
        self.assertEqual(roster["items"][0]["yellowCount"], 0)

    def test_outsider_cannot_revoke_card(self):
        self.login("worker")
        preview = self.preview(level=1).json()
        incident_id = self.issue(preview, level=1).json()["incident"]["id"]
        self.login("outsider")
        response = self.post(
            f"/api/behaviour/incidents/{incident_id}/revoke/",
            {"reason": "Not my instance"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertIsNone(Incident.objects.get(pk=incident_id).revoked_at)

    def test_revoking_card_restores_attendance_point_and_group_xp(self):
        now = timezone.now()
        local_date = current_local_date(self.programme, now)
        session = AttendanceSession.objects.create(
            programme=self.programme,
            created_by=self.admin_user,
            token="attendance-test-token",
            expires_at=now + timedelta(hours=1),
        )
        Attendance.objects.create(
            session=session,
            participant=self.player,
            programme=self.programme,
            attendance_date=local_date,
        )
        award_xp(
            target=self.player,
            actor=self.admin_user,
            amount=10,
            source="attendance",
            reason="Attendance",
            notify=False,
            programme=self.programme,
            evaluate_rungs=False,
        )
        self.login("worker")
        preview = self.preview(level=3, description="Community disturbance").json()
        self.assertEqual(preview["attendanceXpReversal"], 10)
        issued = self.issue(preview, level=3)
        self.assertEqual(issued.status_code, 201)
        incident = Incident.objects.get(player=self.player, level=3)
        progress = ProgrammeMemberProgress.objects.get(
            profile=self.player, programme=self.programme,
        )
        self.assertEqual(progress.current_xp, 0)
        self.group.refresh_from_db()
        self.assertEqual(self.group.xp, 0)
        self.assertTrue(AttendanceReset.objects.filter(incident=incident).exists())
        self.assertEqual(attendance_award_available(self.player, self.programme, local_date), 0)
        # Complete the outstanding 1-to-1 before revoking
        restoration = RestorativeSession.objects.get(incident=incident)
        restoration.status = "completed"
        restoration.completed_by = self.worker_user
        restoration.completed_at = timezone.now()
        restoration.save()

        revoked = self.post(
            f"/api/behaviour/incidents/{incident.id}/revoke/",
            {"reason": "Recorded in error"},
        )
        self.assertEqual(revoked.status_code, 200)
        progress.refresh_from_db()
        self.assertEqual(progress.current_xp, 10)
        self.group.refresh_from_db()
        self.assertEqual(self.group.xp, 10)
        self.assertFalse(AttendanceReset.objects.filter(incident=incident).exists())
        self.assertEqual(attendance_award_available(self.player, self.programme, local_date), 10)

    def test_frozen_account_only_sees_warning_screen_and_session_endpoints(self):
        self.login("worker")
        preview = self.preview(
            level=4,
            description="Police involvement at the session",
        ).json()
        issued = self.issue(preview, level=4)
        self.assertEqual(issued.status_code, 201)
        restriction = AccountRestriction.objects.get(
            player=self.player, kind="maintenance_pause",
        )
        restoration = RestorativeSession.objects.get(incident=restriction.incident)

        self.login("player")
        state = self.client.get("/api/behaviour/restriction/")
        self.assertEqual(state.status_code, 200)
        payload = state.json()
        self.assertTrue(payload["locked"])
        self.assertEqual(
            payload["restriction"]["title"],
            "Red Card · Level 4 — Maintenance pause",
        )
        self.assertEqual(
            payload["restriction"]["message"],
            "Your account is paused until you complete a 1-to-1 with a youth worker.",
        )
        for path in (
            "/api/dashboard/",
            "/api/rewards/",
            "/api/notifications/",
            "/api/behaviour/groups/",
        ):
            blocked = self.client.get(path)
            self.assertEqual(blocked.status_code, 423, path)
            self.assertEqual(blocked.json()["code"], "behaviour_frozen")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/activity/", {}).status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 200)

        self.login("worker")
        self.assertEqual(
            self.post(
                f"/api/behaviour/restorations/{restoration.id}/complete/",
                {"notes": "1-to-1 held with youth worker"},
            ).status_code,
            200,
        )
        self.assertEqual(
            self.post(
                f"/api/behaviour/restrictions/{restriction.id}/unlock/",
                {"reason": "1-to-1 completed and reviewed"},
            ).status_code,
            200,
        )
        self.login("player")
        self.assertFalse(
            self.client.get("/api/behaviour/restriction/").json()["locked"]
        )
        self.assertEqual(self.client.get("/api/dashboard/").status_code, 200)

    def test_session_cooldown_is_paused_but_not_frozen(self):
        self.login("worker")
        preview = self.preview(
            level=2,
            description="Verbal aggression in the session",
        ).json()
        self.assertEqual(self.issue(preview, level=2).status_code, 201)
        self.login("player")
        self.assertFalse(
            self.client.get("/api/behaviour/restriction/").json()["locked"]
        )
        self.assertEqual(self.client.get("/api/dashboard/").status_code, 200)
        blocked = self.post("/api/games/start/", {"assignmentId": 1})
        self.assertEqual(blocked.status_code, 423)
        self.assertEqual(blocked.json()["code"], "behaviour_restricted")

    def test_restorative_lock_is_not_full_freeze(self):
        # Level 3 restorative_lock: account stays accessible, 1-to-1 needed but
        # not blocked.  Only Level 4 maintenance_pause triggers the full freeze.
        self.login("worker")
        preview = self.preview(
            level=3,
            description="Community disturbance",
        ).json()
        self.assertEqual(self.issue(preview, level=3).status_code, 201)
        self.login("player")
        # The restriction state endpoint should show NOT locked for Level 3,
        # because restorative_lock is exempt from the frozen block.
        state = self.client.get("/api/behaviour/restriction/")
        self.assertEqual(state.status_code, 200)
        payload = state.json()
        self.assertFalse(payload["locked"],
            "Level 3 restorative_lock should not freeze the account")
        self.assertEqual(self.client.get("/api/dashboard/").status_code, 200)

