from django.core.cache import cache
from django.test import TestCase as DjangoTestCase, Client
from django.db import IntegrityError, transaction
from django.contrib.auth.models import User
from core.models import *
from django.utils import timezone
import json
from datetime import timedelta
from api.common import active_programme_for, milestone_tier


class TestCase(DjangoTestCase):
    """Keep cache-backed state isolated between tests.

    Production rate limits remain enabled; each test starts with a clean cache,
    while repeated requests inside one test still exercise the real limits.
    """

    def setUp(self):
        super().setUp()
        cache.clear()

    def tearDown(self):
        try:
            super().tearDown()
        finally:
            cache.clear()

class CoreApiTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user('alex', password='YouthQuest123!')
        self.programme = Programme.objects.create(name='P',location='L')
        self.p = Profile.objects.create(user=self.u, role='youth', gamertag='Nova', current_xp=10, lifetime_xp=10,programme=self.programme)
        self.client = Client()

    def csrf_login(self, username='alex', password='YouthQuest123!'):
        self.client.get('/api/csrf/')
        return self.client.post('/api/auth/login/', data={'username': username, 'password': password}, content_type='application/json')

    def test_group_tier_unlock_is_recorded_once_from_xp_ledger(self):
        from core.services import award_xp
        group = Group.objects.create(name='Independent Group', programme=self.programme, tier_targets=[{'name':'Tier 1','xp':50,'prize':'Group outing'}])
        group.members.add(self.p)
        award_xp(target=self.p, actor=self.u, amount=50, source='test', reason='Activity completed')
        self.assertEqual(GroupTierUnlock.objects.filter(group=group, threshold=50).count(), 1)
        self.assertEqual(Group.objects.get(pk=group.pk).xp, 50)
        award_xp(target=self.p, actor=self.u, amount=1, source='test', reason='Follow-up')
        self.assertEqual(GroupTierUnlock.objects.filter(group=group, threshold=50).count(), 1)

    def test_dashboard_group_average_uses_current_member_xp_not_historical_group_balance(self):
        from core.services import award_xp
        second_user = User.objects.create_user('second-player', password='YouthQuest123!')
        second = Profile.objects.create(user=second_user, role='youth', gamertag='Second', programme=self.programme, current_xp=0)
        self.p.current_xp = 0
        self.p.lifetime_xp = 0
        self.p.save(update_fields=['current_xp', 'lifetime_xp'])
        group = Group.objects.create(name='Test Group 2', programme=self.programme, xp=80)
        group.members.add(self.p, second)
        award_xp(target=self.p, actor=self.u, amount=435, source='test', reason='Player two XP', programme=self.programme)
        award_xp(target=second, actor=self.u, amount=60, source='test', reason='Player four XP', programme=self.programme)
        self.assertEqual(Group.objects.get(pk=group.pk).xp, 575)
        self.client.force_login(self.u)
        dashboard = self.client.get('/api/dashboard/')
        self.assertEqual(dashboard.status_code, 200)
        row = next(item for item in dashboard.json()['groups'] if item['id'] == group.id)
        self.assertEqual(row['scoringXp'], 495)
        self.assertEqual(row['averageXpPerMember'], 247.5)

    def test_dashboard_skill_tree_uses_live_assignments_and_worker_milestones(self):
        worker_user = User.objects.create_user('skill-worker', password='YouthQuest123!')
        Profile.objects.create(user=worker_user, role='worker', gamertag='Coach', programme=self.programme)
        skill = Skill.objects.create(programme=self.programme, name='Cooking', description='Learn to cook', xp_reward=50)
        SkillAssignment.objects.create(skill=skill, target_profile=self.p, assigned_by=worker_user)
        ProfileSkill.objects.create(profile=self.p, skill=skill, progress=40)
        SkillMilestone.objects.create(skill=skill, name='Prepare', progress=25, xp=5, order=0)
        SkillMilestone.objects.create(skill=skill, name='Cook', progress=75, xp=10, order=1)
        self.client.force_login(self.u)
        first = self.client.get('/api/dashboard/').json()['skills'][0]
        self.assertEqual(first['currentLevel'], 2)
        worker_client = Client()
        worker_client.force_login(worker_user)
        updated = worker_client.post('/api/skills/', data=json.dumps({
            'id': skill.id, 'name': 'Cooking', 'description': 'Learn to cook', 'xp_reward': 50,
            'milestones': [
                {'name': 'Prepare', 'progress': 50, 'xp': 5},
                {'name': 'Cook', 'progress': 80, 'xp': 10},
            ],
        }), content_type='application/json')
        self.assertEqual(updated.status_code, 200)
        refreshed = self.client.get('/api/dashboard/').json()['skills'][0]
        self.assertEqual(refreshed['currentLevel'], 1)
        self.assertEqual(refreshed['milestones'][0]['progress'], 50)

    def test_programme_milestone_can_award_bonus_xp(self):
        from core.services import award_xp
        self.p.current_xp = 0
        self.p.lifetime_xp = 0
        self.p.save(update_fields=['current_xp', 'lifetime_xp'])
        self.programme.milestones = [{'tier':'Bronze', 'xp':50, 'bonusXp':20, 'color':'#ffaa00'}]
        self.programme.save(update_fields=['milestones'])
        award_xp(target=self.p, actor=self.u, amount=50, source='test', reason='Milestone threshold', programme=self.programme)
        progress = ProgrammeMemberProgress.objects.get(profile=self.p, programme=self.programme)
        self.assertEqual(progress.current_xp, 70)
        self.assertTrue(XPTransaction.objects.filter(target=self.p, programme=self.programme, source='milestone-bonus', amount=20).exists())

    def test_programme_milestone_bonus_uses_admin_value_without_50000_cap(self):
        from core.services import award_xp
        self.p.current_xp = 0
        self.p.lifetime_xp = 0
        self.p.save(update_fields=['current_xp', 'lifetime_xp'])
        self.programme.milestones = [{'tier':'Silver', 'xp':50, 'bonusXp':75000, 'color':'#ffaa00'}]
        self.programme.save(update_fields=['milestones'])
        award_xp(target=self.p, actor=self.u, amount=50, source='test', reason='Milestone threshold', programme=self.programme)
        progress = ProgrammeMemberProgress.objects.get(profile=self.p, programme=self.programme)
        self.assertEqual(progress.current_xp, 75050)
        self.assertTrue(XPTransaction.objects.filter(target=self.p, programme=self.programme, source='milestone-bonus', amount=75000).exists())

    def test_dashboard_requires_auth(self):
        self.assertEqual(self.client.get('/api/dashboard/').status_code, 401)

    def test_refresh_rotates_and_reuse_revokes_family(self):
        self.assertEqual(self.csrf_login().status_code, 200)
        cookie = self.client.cookies['yq_refresh'].value
        first = self.client.post('/api/auth/refresh/', data={}, content_type='application/json')
        self.assertEqual(first.status_code, 200)
        second_cookie = self.client.cookies['yq_refresh'].value
        self.assertNotEqual(cookie, second_cookie)
        self.client.cookies['yq_refresh'] = cookie
        reused = self.client.post('/api/auth/refresh/', data={}, content_type='application/json')
        self.assertEqual(reused.status_code, 401)
        self.assertFalse(RefreshToken.objects.filter(family_id=RefreshToken.objects.first().family_id, revoked_at__isnull=True).exists())

    def test_public_has_no_private_fields(self):
        Group.objects.create(name='G', programme=Programme.objects.create(name='P', location='L'))
        data = self.client.get('/api/public/').json()
        self.assertNotIn('gamertag', data)
        self.assertNotIn('realName', data)

    def test_drawing_submission_stores_strokes_only(self):
        self.assertEqual(self.csrf_login().status_code, 200)
        game=Challenge.objects.create(programme=self.programme,kind='drawing',title='Draw',description='Draw',xp_reward=100,shape='circle',score_ranges=[{'min':0,'max':100,'xp':10}])
        GameAssignment.objects.create(game=game,assigned_by=self.u,target_profile=self.p)
        strokes=[[[100,100],[150,100],[200,150],[150,200],[100,150],[100,100]]] * 1
        response=self.client.post('/api/drawings/submit/',data=json.dumps({'gameId':game.id,'strokes':strokes}),content_type='application/json')
        self.assertEqual(response.status_code,201)
        sub=DrawingSubmission.objects.get()
        self.assertEqual(sub.stroke_data,strokes)


class V46DataIntegrityTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='V46',location='L',max_worker_points=50)
        self.worker_u=User.objects.create_user('v46-worker',password='YouthQuest123!'); self.worker=Profile.objects.create(user=self.worker_u,role='worker',gamertag='Worker',programme=self.programme)
        self.player_u=User.objects.create_user('v46-player',password='YouthQuest123!'); self.player=Profile.objects.create(user=self.player_u,role='youth',gamertag='Player',programme=self.programme)
    def login(self, username='v46-worker'):
        r=self.client.post('/api/auth/login/',data=json.dumps({'username':username,'password':'YouthQuest123!'}),content_type='application/json'); self.assertEqual(r.status_code,200)
    def test_completed_game_can_be_assigned_again_to_same_player(self):
        self.login()
        game=Challenge.objects.create(programme=self.programme,kind='reaction',title='Reaction',description='React',retries_per_player=3)
        old=GameAssignment.objects.create(game=game,assigned_by=self.worker_u,target_profile=self.player)
        GameAttempt.objects.create(assignment=old,profile=self.player,game=game,status='completed',started_at=old.assigned_at,completed_at=old.assigned_at,raw_score=300,score_unit='ms',performance=80,xp_awarded=10,challenge_data={})
        r=self.client.post('/api/staff/games/',data=json.dumps({'gameId':game.id,'profileIds':[self.player.id]}),content_type='application/json')
        self.assertEqual(r.status_code,201)
        old.refresh_from_db()
        self.assertFalse(old.active)
        new=GameAssignment.objects.get(id=r.json()['ids'][0])
        self.assertTrue(new.active)
        self.assertGreater(new.assigned_at,old.assigned_at)

    def test_game_can_be_reassigned_repeatedly_without_reconfiguring_it(self):
        self.login()
        game=Challenge.objects.create(programme=self.programme,kind='reaction',title='Reusable reaction',description='React',retries_per_player=3)
        first=GameAssignment.objects.create(game=game,assigned_by=self.worker_u,target_profile=self.player)
        other_profiles=[]
        for index in (2,3):
            user=User.objects.create_user(f'v46-player-{index}',password='YouthQuest123!')
            other_profiles.append(Profile.objects.create(user=user,role='youth',gamertag=f'Player {index}',programme=self.programme))
        second_response=self.client.post('/api/staff/games/',data=json.dumps({
            'action':'reassign_assignment','assignmentId':first.id,'profileId':other_profiles[0].id,
        }),content_type='application/json')
        self.assertEqual(second_response.status_code,200,second_response.json())
        second=GameAssignment.objects.get(pk=second_response.json()['id'])
        third_response=self.client.post('/api/staff/games/',data=json.dumps({
            'action':'reassign_assignment','assignmentId':second.id,'profileId':other_profiles[1].id,
        }),content_type='application/json')
        self.assertEqual(third_response.status_code,200,third_response.json())
        third=GameAssignment.objects.get(pk=third_response.json()['id'])
        first.refresh_from_db(); second.refresh_from_db(); game.refresh_from_db()
        self.assertFalse(first.active)
        self.assertFalse(second.active)
        self.assertTrue(third.active)
        self.assertTrue(game.active)
        self.assertEqual(GameAssignment.objects.filter(game=game).count(),3)

    def test_reassignment_creates_new_lifecycle(self):
        self.login(); game=Challenge.objects.create(programme=self.programme,kind='drawing',title='Triangle',description='Draw',shape='triangle',retries_per_player=1,score_ranges=[{'min':0,'max':100,'xp':10}])
        old=GameAssignment.objects.create(game=game,assigned_by=self.worker_u,target_profile=self.player)
        DrawingSubmission.objects.create(
            profile=self.player, game=game, assignment=old, title='Triangle drawing',
            stroke_data=[[[1,1],[2,2]]], score=10, accuracy=10, xp_awarded=10, status='approved',
        )
        r=self.client.post('/api/staff/games/',data=json.dumps({'action':'reassign_assignment','assignmentId':old.id,'profileId':self.player.id}),content_type='application/json')
        self.assertEqual(r.status_code,200); old.refresh_from_db(); new=GameAssignment.objects.get(id=r.json()['id'])
        self.assertFalse(old.active); self.assertTrue(new.active); self.assertGreater(new.assigned_at,old.assigned_at)
        self.assertEqual(DrawingSubmission.objects.filter(profile=self.player,game=game,assignment=new).count(),0)
    def test_non_player_cannot_become_group_member(self):
        self.login(); group=Group.objects.create(name='G',programme=self.programme)
        r=self.client.post('/api/staff/groups/members/',data=json.dumps({'groupId':group.id,'memberIds':[self.worker.id]}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertFalse(group.members.filter(pk=self.worker.id).exists())
    def test_bulk_points_award_is_atomic(self):
        other_u=User.objects.create_user('v46-player2',password='YouthQuest123!'); other=Profile.objects.create(user=other_u,role='youth',gamertag='Player2',programme=self.programme)
        self.login(); r=self.client.post('/api/points/awards/',data=json.dumps({'profileIds':[self.player.id,other.id],'amount':25,'reason':'Team activity'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.player.refresh_from_db(); other.refresh_from_db(); self.assertEqual(self.player.current_xp,25); self.assertEqual(other.current_xp,25)
    def test_notifications_default_on_for_players(self):
        self.assertTrue(self.player.notifications_opt_in)

    def test_game_cannot_exceed_configured_rounds(self):
        self.login('v46-worker')
        game=Challenge.objects.create(programme=self.programme,kind='reaction',title='Limited reaction',description='React',retries_per_player=1,active=True)
        assignment=GameAssignment.objects.create(game=game,assigned_by=self.worker_u,target_profile=self.player)
        self.client.logout()
        self.client.post('/api/auth/login/',data=json.dumps({'username':'v46-player','password':'YouthQuest123!'}),content_type='application/json')
        started=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(started.status_code,201)
        attempt=started.json()['attemptId']
        finished=self.client.post('/api/games/submit/',data=json.dumps({'attemptId':attempt,'result':{'milliseconds':300},'durationMs':300}),content_type='application/json')
        self.assertEqual(finished.status_code,201)
        second=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(second.status_code,400)
        self.assertEqual(second.json().get('attemptsRemaining'),0)

    def test_started_round_consumes_slot_and_active_round_is_resumed(self):
        self.login('v46-worker')
        game=Challenge.objects.create(programme=self.programme,kind='sequence',title='Two rounds',description='Sequence',retries_per_player=2,active=True)
        assignment=GameAssignment.objects.create(game=game,assigned_by=self.worker_u,target_profile=self.player)
        self.client.logout()
        self.client.post('/api/auth/login/',data=json.dumps({'username':'v46-player','password':'YouthQuest123!'}),content_type='application/json')
        first=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(first.status_code,201); self.assertEqual(first.json()['attemptsRemaining'],1)
        resumed=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(resumed.status_code,200); self.assertEqual(resumed.json()['attemptId'],first.json()['attemptId']); self.assertEqual(resumed.json()['attemptsRemaining'],1)
        GameAttempt.objects.filter(id=first.json()['attemptId']).update(started_at=timezone.now()-timedelta(minutes=31))
        second=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(second.status_code,201); self.assertEqual(second.json()['attemptsRemaining'],0)
        third=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(third.status_code,400); self.assertEqual(third.json().get('attemptsRemaining'),0)


    def test_started_round_consumes_slot_and_active_round_is_resumed(self):
        self.login('v46-worker')
        game=Challenge.objects.create(programme=self.programme,kind='sequence',title='Two rounds',description='Sequence',retries_per_player=2,active=True)
        assignment=GameAssignment.objects.create(game=game,assigned_by=self.worker_u,target_profile=self.player)
        self.client.logout()
        self.client.post('/api/auth/login/',data=json.dumps({'username':'v46-player','password':'YouthQuest123!'}),content_type='application/json')
        first=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(first.status_code,201); self.assertEqual(first.json()['attemptsRemaining'],1)
        resumed=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(resumed.status_code,200); self.assertEqual(resumed.json()['attemptId'],first.json()['attemptId']); self.assertEqual(resumed.json()['attemptsRemaining'],1)
        GameAttempt.objects.filter(id=first.json()['attemptId']).update(started_at=timezone.now()-timedelta(minutes=31))
        second=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(second.status_code,201); self.assertEqual(second.json()['attemptsRemaining'],0)
        third=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        self.assertEqual(third.status_code,400); self.assertEqual(third.json().get('attemptsRemaining'),0)


class SecurityRegressionTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.user = User.objects.create_user(username='security', password='StrongPass123!')
        self.profile = Profile.objects.create(user=self.user, role='youth', gamertag='Secure')

    def _login(self):
        response = self.client.post('/api/auth/login/', data=json.dumps({'username':'security','password':'StrongPass123!'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        return response.cookies['yq_refresh'].value

    def test_refresh_rotation_and_reuse_detection(self):
        raw = self._login()
        self.client.cookies['yq_refresh'] = raw
        first = self.client.post('/api/auth/refresh/', data='{}', content_type='application/json')
        self.assertEqual(first.status_code, 200)
        replacement = first.cookies['yq_refresh'].value
        self.client.cookies['yq_refresh'] = raw
        reused = self.client.post('/api/auth/refresh/', data='{}', content_type='application/json')
        self.assertEqual(reused.status_code, 401)
        self.client.cookies['yq_refresh'] = replacement
        self.assertEqual(self.client.post('/api/auth/refresh/', data='{}', content_type='application/json').status_code, 401)

    def test_refresh_rejects_token_after_twelve_hours_without_activity(self):
        from api.common import token_hash
        raw = self._login()
        token = RefreshToken.objects.get(token_hash=token_hash(raw))
        token.last_activity_at = timezone.now() - timedelta(hours=12, seconds=1)
        token.save(update_fields=['last_activity_at'])
        self.client.cookies['yq_refresh'] = raw
        response = self.client.post('/api/auth/refresh/', data='{}', content_type='application/json')
        self.assertEqual(response.status_code, 401)
        token.refresh_from_db()
        self.assertIsNotNone(token.revoked_at)

    def test_refresh_rotation_does_not_extend_idle_window(self):
        from api.common import token_hash
        raw = self._login()
        token = RefreshToken.objects.get(token_hash=token_hash(raw))
        token.last_activity_at = timezone.now() - timedelta(hours=11)
        token.save(update_fields=['last_activity_at'])
        response = self.client.post('/api/auth/refresh/', data='{}', content_type='application/json')
        self.assertEqual(response.status_code, 200)
        replacement = RefreshToken.objects.get(token_hash=token_hash(response.cookies['yq_refresh'].value))
        self.assertEqual(replacement.last_activity_at, token.last_activity_at)

    def test_activity_endpoint_updates_idle_timestamp(self):
        from api.common import token_hash
        raw = self._login()
        token = RefreshToken.objects.get(token_hash=token_hash(raw))
        previous = token.last_activity_at
        response = self.client.post('/api/auth/activity/', data='{}', content_type='application/json')
        self.assertEqual(response.status_code, 200, response.json())
        token.refresh_from_db()
        self.assertGreater(token.last_activity_at, previous)

    def test_authenticated_session_is_logged_out_after_twelve_hours_idle(self):
        from core.session import IDLE_ACTIVITY_SESSION_KEY
        raw = self._login()
        session = self.client.session
        session[IDLE_ACTIVITY_SESSION_KEY] = (timezone.now() - timedelta(hours=12, seconds=1)).timestamp()
        session.save()
        response = self.client.get('/api/auth/me/')
        self.assertEqual(response.status_code, 401)
        from api.common import token_hash
        token = RefreshToken.objects.get(token_hash=token_hash(raw))
        self.assertIsNotNone(token.revoked_at)



class AttendanceAuthRegressionTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Test Programme', location='Test')
        self.youth_user = User.objects.create_user('youth', password='YouthQuest123!')
        self.youth = Profile.objects.create(user=self.youth_user, role='youth', gamertag='Youth', programme=self.programme)
        self.worker_user = User.objects.create_user('worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)

    def login(self, username):
        response = self.client.post('/api/auth/login/', data=json.dumps({'username': username, 'password': 'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_me_returns_401_when_session_is_missing(self):
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    def test_attendance_scan_requires_young_person_login(self):
        self.login('worker')
        token = self.client.post('/api/attendance/session/', data='{}', content_type='application/json').json()['token']
        self.client.logout()
        response = self.client.post('/api/attendance/scan/', data=json.dumps({'token': token}), content_type='application/json')
        self.assertEqual(response.status_code, 401)
        self.login('youth')
        response = self.client.post('/api/attendance/scan/', data=json.dumps({'token': token}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_new_attendance_session_invalidates_previous_session(self):
        self.login('worker')
        first = self.client.post('/api/attendance/session/', data='{}', content_type='application/json').json()['token']
        second = self.client.post('/api/attendance/session/', data=json.dumps({'previousToken': first}), content_type='application/json').json()['token']
        self.assertNotEqual(first, second)
        self.client.logout()
        self.login('youth')
        old_scan = self.client.post('/api/attendance/scan/', data=json.dumps({'token': first}), content_type='application/json')
        self.assertEqual(old_scan.status_code, 400)
        current_scan = self.client.post('/api/attendance/scan/', data=json.dumps({'token': second}), content_type='application/json')
        self.assertEqual(current_scan.status_code, 200)

class QrAndThemeTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.admin_user=User.objects.create_user('admin',password='YouthQuest123!')
        self.programme=Programme.objects.create(name='P',location='L')
        self.admin=Profile.objects.create(user=self.admin_user,role='admin',gamertag='Admin',programme=self.programme)
        self.worker_user=User.objects.create_user('worker2',password='YouthQuest123!')
        self.worker=Profile.objects.create(user=self.worker_user,role='worker',gamertag='Worker',programme=self.programme)
        self.youth_user=User.objects.create_user('youth2',password='YouthQuest123!')
        self.youth=Profile.objects.create(user=self.youth_user,role='youth',gamertag='Nova',programme=self.programme)
    def login(self,u):
        self.client.post('/api/auth/login/',data=json.dumps({'username':u,'password':'YouthQuest123!'}),content_type='application/json')
    def test_password_reset_qr_is_single_use_and_expires(self):
        self.login('admin')
        qr=self.client.post('/api/admin/password-reset-qr/',data=json.dumps({'userId':self.youth_user.id}),content_type='application/json').json()
        self.client.logout()
        first=self.client.post('/api/auth/password-reset/',data=json.dumps({'token':qr['token'],'password':'NewStrongPass123!'}),content_type='application/json')
        self.assertEqual(first.status_code,200)
        self.assertTrue(first.json().get('loggedOut'))
        self.assertNotIn('_auth_user_id', self.client.session)
        second=self.client.post('/api/auth/password-reset/',data=json.dumps({'token':qr['token'],'password':'AnotherStrongPass123!'}),content_type='application/json')
        self.assertEqual(second.status_code,400)
    def test_first_login_password_change_logs_out_for_fresh_login(self):
        self.youth.must_change_password = True
        self.youth.save(update_fields=['must_change_password'])
        self.login('youth2')
        response = self.client.post('/api/auth/change-password/', data=json.dumps({
            'currentPassword':'YouthQuest123!', 'password':'NewYouthQuest123!',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get('loggedOut'))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.youth.refresh_from_db()
        self.assertFalse(self.youth.must_change_password)
        login_again = self.client.post('/api/auth/login/', data=json.dumps({
            'username':'youth2', 'password':'NewYouthQuest123!',
        }), content_type='application/json')
        self.assertEqual(login_again.status_code, 200)

    def test_theme_requires_admin(self):
        self.login('worker2')
        self.assertEqual(self.client.post('/api/admin/config/',data=json.dumps({'programmeId':self.programme.id,'theme':'cosmic'}),content_type='application/json').status_code,403)
        self.client.logout(); self.login('admin')
        self.assertEqual(self.client.post('/api/admin/config/',data=json.dumps({'programmeId':self.programme.id,'theme':'cosmic'}),content_type='application/json').status_code,200)
    def test_avatar_assignment_changes_avatar(self):
        self.login('worker2')
        r=self.client.post('/api/worker/avatar/',data=json.dumps({'profileId':self.youth.id,'avatar':'rocket'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.youth.refresh_from_db(); self.assertEqual(self.youth.avatar,'rocket')
    def test_public_points_qr_is_available_even_when_public_leaderboard_is_hidden(self):
        self.login('youth2')
        generated=self.client.post('/api/points/qr/',data=json.dumps({'renew':False}),content_type='application/json')
        self.assertEqual(generated.status_code,200)
        token=generated.json()['token']
        self.programme.public_enabled=False
        self.programme.save(update_fields=['public_enabled'])
        self.client.logout()
        info=self.client.get('/api/public/points-info/',{'token':token})
        self.assertEqual(info.status_code,200)
        self.assertEqual(info.json()['gamertag'],'Nova')


class FeaturePermissionTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='P',location='L',max_worker_points=50,milestones=[{'tier':'bronze','xp':10},{'tier':'silver','xp':100},{'tier':'gold','xp':200},{'tier':'diamond','xp':500},{'tier':'platinum','xp':1000}])
        self.admin_u=User.objects.create_user('adm',password='YouthQuest123!'); self.admin=Profile.objects.create(user=self.admin_u,role='admin',gamertag='Admin',programme=self.programme)
        self.worker_u=User.objects.create_user('wrk',password='YouthQuest123!'); self.worker=Profile.objects.create(user=self.worker_u,role='worker',gamertag='Worker',programme=self.programme)
        self.youth_u=User.objects.create_user('kid',password='YouthQuest123!'); self.youth=Profile.objects.create(user=self.youth_u,role='youth',gamertag='Kid',programme=self.programme)
    def login(self,u):
        r=self.client.post('/api/auth/login/',data=json.dumps({'username':u,'password':'YouthQuest123!'}),content_type='application/json'); self.assertEqual(r.status_code,200)
    def test_dynamic_milestones_persist(self):
        self.login('adm')
        r=self.client.post('/api/admin/config/',data=json.dumps({'programmeId':self.programme.id,'milestones':[{'tier':'bronze','xp':10},{'tier':'silver','xp':100},{'tier':'gold','xp':200},{'tier':'diamond','xp':500},{'tier':'platinum','xp':1000}]}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.programme.refresh_from_db(); self.assertEqual(len(self.programme.milestones),5)
    def test_admin_can_reassign_youth_and_worker_accounts_to_any_instance(self):
        destination=Programme.objects.create(name='Destination instance',location='Other')
        youth_user=User.objects.create_user('transfer-youth',password='YouthQuest123!')
        youth=Profile.objects.create(user=youth_user,role='youth',gamertag='Transfer Youth',programme=self.programme)
        worker_user=User.objects.create_user('transfer-worker',password='YouthQuest123!')
        worker=Profile.objects.create(user=worker_user,role='worker',gamertag='Transfer Worker',programme=self.programme)
        self.login('adm')
        instances=self.client.get('/api/admin/instances/')
        self.assertEqual(instances.status_code,200)
        self.assertIn(destination.id,[x['id'] for x in instances.json()['items']])
        for account in (youth,worker):
            response=self.client.post('/api/staff/accounts/',data=json.dumps({
                'action':'reassign_programme','userId':account.user_id,'programmeId':destination.id,
            }),content_type='application/json')
            self.assertEqual(response.status_code,200,response.json())
            account.refresh_from_db()
            self.assertEqual(account.programme_id,destination.id)
    def test_worker_over_limit_creates_pending_request(self):
        self.login('wrk')
        r=self.client.post('/api/points/awards/',data=json.dumps({'profileId':self.youth.id,'amount':51,'reason':'Big award'}),content_type='application/json')
        self.assertEqual(r.status_code,202); self.assertEqual(PointAwardRequest.objects.count(),1); self.youth.refresh_from_db(); self.assertEqual(self.youth.current_xp,0)
    def test_youth_cannot_call_staff_endpoints(self):
        self.login('kid')
        self.assertEqual(self.client.get('/api/staff/accounts/').status_code,403)
        self.assertEqual(self.client.get('/api/staff/games/').status_code,403)
        self.assertEqual(self.client.get('/api/admin/config/').status_code,403)
    def test_drawing_requires_assignment(self):
        self.login('kid')
        payload={'gameId':game.id if 'game' in locals() else None,'strokes':[[[100,100],[150,100],[200,150],[150,200],[100,150],[100,100]]]}
        self.assertEqual(self.client.post('/api/drawings/submit/',data=json.dumps(payload),content_type='application/json').status_code,403)
        game=Challenge.objects.create(programme=self.programme,kind='drawing',title='Draw',description='Draw')
        GameAssignment.objects.create(game=game,assigned_by=self.worker_u,target_profile=self.youth)
        self.assertEqual(self.client.post('/api/drawings/submit/',data=json.dumps(payload),content_type='application/json').status_code,201)

class GroupFairnessRegressionTests(TestCase):
    def test_group_size_does_not_change_average_and_departed_xp_is_not_reassigned(self):
        from core.services import award_xp
        programme = Programme.objects.create(name='Fairness', location='Test', group_scoring_config={'minimum_group_size': 1, 'ranking_periods': ['overall']})
        actor = User.objects.create_user('fairness-admin', password='YouthQuest123!')
        five_person_group = Group.objects.create(name='Five people', programme=programme)
        four_person_group = Group.objects.create(name='Four people', programme=programme)
        five_people = []
        for index in range(5):
            user = User.objects.create_user(f'five-{index}', password='YouthQuest123!')
            profile = Profile.objects.create(user=user, role='youth', gamertag=f'Five {index}', programme=programme)
            five_person_group.members.add(profile)
            five_people.append(profile)
        for index in range(4):
            user = User.objects.create_user(f'four-{index}', password='YouthQuest123!')
            profile = Profile.objects.create(user=user, role='youth', gamertag=f'Four {index}', programme=programme)
            four_person_group.members.add(profile)
            award_xp(target=profile, actor=actor, amount=100, source='test', reason='Fair share')
        for profile in five_people:
            award_xp(target=profile, actor=actor, amount=100, source='test', reason='Fair share')
        five_person_group.members.remove(five_people[-1])
        response = Client().get('/api/public/')
        self.assertEqual(response.status_code, 200)
        rows = {row['name']: row for row in response.json()['groups']}
        self.assertEqual(rows['Five people']['averageXpPerMember'], 100)
        self.assertEqual(rows['Four people']['averageXpPerMember'], 100)
        self.assertEqual(rows['Five people']['xp'], 500)


class AttendanceAutomationTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='Attendance',location='L',attendance_points=100,streak_rules=[{'days':3,'multiplier':1.3},{'days':7,'multiplier':1.5}],attendance_attention_days=7,points_attention_days=7,attention_grace_days=1)
        self.wu=User.objects.create_user('coach',password='YouthQuest123!'); self.worker=Profile.objects.create(user=self.wu,role='worker',gamertag='Coach',programme=self.programme)
        self.yu=User.objects.create_user('player',password='YouthQuest123!'); self.player=Profile.objects.create(user=self.yu,role='youth',gamertag='Player',programme=self.programme)
    def login(self,name):
        r=self.client.post('/api/auth/login/',data=json.dumps({'username':name,'password':'YouthQuest123!'}),content_type='application/json'); self.assertEqual(r.status_code,200)
    def session(self):
        self.login('coach')
        return self.client.post('/api/attendance/session/',data='{}',content_type='application/json').json()['token']
    def test_dashboard_exposes_ordered_attendance_multiplier_rules(self):
        self.login('player')
        response = self.client.get('/api/dashboard/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()['onsiteAttendanceStreak']['rules'],
            [{'events': 3, 'multiplier': 1.3}, {'events': 7, 'multiplier': 1.5}],
        )

    def test_attendance_awards_once_per_day_and_updates_streak(self):
        token=self.session(); self.client.logout(); self.login('player')
        first=self.client.post('/api/attendance/scan/',data=json.dumps({'token':token}),content_type='application/json').json()
        self.assertEqual(first['awarded'],100); self.assertEqual(first['streak'],1); self.assertEqual(first['multiplier'],1.0)
        self.client.logout(); token2=self.session(); self.client.logout(); self.login('player')
        second=self.client.post('/api/attendance/scan/',data=json.dumps({'token':token2}),content_type='application/json').json()
        self.assertEqual(second['awarded'],0); self.assertTrue(second['alreadyRewardedToday'])

    def test_attendance_qr_session_does_not_require_a_map_event(self):
        self.login('coach')
        response=self.client.post('/api/attendance/session/',data='{}',content_type='application/json')
        self.assertEqual(response.status_code,200)
        session=AttendanceSession.objects.get(token=response.json()['token'])
        self.assertIsNone(session.event_id)

    def test_attendance_schedule_inheritance_and_individual_override(self):
        from core.services import effective_attendance_days
        self.programme.attendance_config={'default_days':[0,2,4]}
        self.programme.save(update_fields=['attendance_config'])
        group=Group.objects.create(name='Schedule group',programme=self.programme,attendance_days=[1,3])
        group.members.add(self.player)
        self.assertEqual(effective_attendance_days(self.player,self.programme),[1,3])
        self.player.attendance_days=[5]
        self.player.save(update_fields=['attendance_days'])
        self.assertEqual(effective_attendance_days(self.player,self.programme),[5])
        self.player.attendance_days=None
        self.player.save(update_fields=['attendance_days'])
        group.attendance_days=None
        group.save(update_fields=['attendance_days'])
        self.assertEqual(effective_attendance_days(self.player,self.programme),[0,2,4])

    def test_attendance_streak_continues_across_week_until_today_closes(self):
        from datetime import date, datetime
        from core.services import scheduled_attendance_streak
        self.programme.attendance_config = {'default_days': [0, 2, 4]}
        self.programme.save(update_fields=['attendance_config'])
        for index, attended_on in enumerate((date(2026, 11, 30), date(2026, 12, 2), date(2026, 12, 4))):
            session = AttendanceSession.objects.create(
                programme=self.programme, created_by=self.wu,
                token=f'week-streak-{index}', expires_at=timezone.now() + timedelta(days=1),
            )
            Attendance.objects.create(
                session=session, participant=self.player, programme=self.programme,
                attendance_date=attended_on,
            )
        monday_midday = timezone.make_aware(datetime(2026, 12, 7, 12, 0))
        self.assertEqual(scheduled_attendance_streak(self.player, self.programme, monday_midday), 3)

    def test_attendance_schedule_changes_do_not_rewrite_past_streak_rules(self):
        from datetime import date
        from core.models import AttendanceScheduleChange
        from core.services import effective_attendance_days
        self.programme.attendance_config={'default_days':[0,2,4]}
        self.programme.save(update_fields=['attendance_config'])
        AttendanceScheduleChange.objects.create(programme=self.programme,scope_type='programme',days=[0,2,4],effective_from=date(1970,1,1))
        AttendanceScheduleChange.objects.create(programme=self.programme,scope_type='programme',days=[1],effective_from=date(2026,11,20))
        self.assertEqual(effective_attendance_days(self.player,self.programme,on_date=date(2026,11,18)),[0,2,4])
        self.assertEqual(effective_attendance_days(self.player,self.programme,on_date=date(2026,11,24)),[1])

class InstanceVisibilityRegressionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user('visibility-admin', password='YouthQuest123!')
        self.programme = Programme.objects.create(name='Visible Base', location='London', active=True, status='active', public_enabled=True)
        self.hidden = Programme.objects.create(name='Hidden Instance', location='Leeds', active=True, status='active', public_enabled=False)
        self.profile = Profile.objects.create(user=self.user, role='admin', gamertag='Admin', programme=self.programme)
        ProgrammeMembership.objects.create(user=self.user, programme=self.programme)
        ProgrammeMembership.objects.create(user=self.user, programme=self.hidden)
        self.client.force_login(self.user)

    def test_hidden_instance_remains_admin_visible_and_can_be_unhidden(self):
        response = self.client.get('/api/admin/instances/')
        self.assertEqual(response.status_code, 200)
        items = response.json()['items']
        hidden = next(item for item in items if item['id'] == self.hidden.id)
        self.assertFalse(hidden['publicEnabled'])

        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'unhide','programmeId':self.hidden.id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.hidden.refresh_from_db()
        self.assertTrue(self.hidden.public_enabled)

    def test_admin_can_switch_to_hidden_instance(self):
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'switch','programmeId':self.hidden.id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.programme_id, self.hidden.id)

    def test_delete_instance_handles_all_current_protected_dependencies(self):
        youth_user = User.objects.create_user('delete-instance-youth', password='YouthQuest123!')
        youth = Profile.objects.create(
            user=youth_user, role='youth', gamertag='Delete Test', programme=self.hidden,
        )
        group = Group.objects.create(name='Protected group', programme=self.hidden)
        xp_transaction = XPTransaction.objects.create(
            target=youth, actor=self.user, programme=self.hidden,
            amount=25, source='test', reason='Programme deletion regression',
        )
        contribution = GroupXPContribution.objects.create(
            group=group, transaction=xp_transaction, amount=25,
        )
        event = MapEvent.objects.create(
            programme=self.hidden, title='Protected event', description='Test event',
        )
        session = AttendanceSession.objects.create(
            programme=self.hidden, event=event, created_by=self.user,
            token='delete-instance-attendance-token',
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        checkin = EventCheckIn.objects.create(
            event=event, participant=youth, verified_by=self.user,
        )
        challenge = Challenge.objects.create(
            programme=self.hidden, title='Protected challenge', description='Test challenge',
        )
        assignment = GameAssignment.objects.create(
            game=challenge, assigned_by=self.user, target_profile=youth,
        )
        attempt = GameAttempt.objects.create(
            assignment=assignment, profile=youth, game=challenge,
        )
        drawing = DrawingSubmission.objects.create(
            profile=youth, game=challenge, title='Protected drawing', stroke_data=[],
        )

        response = self.client.post(
            '/api/admin/instances/',
            data=json.dumps({'action':'delete','programmeId':self.hidden.id}),
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(Programme.objects.filter(pk=self.hidden.id).exists())
        self.assertFalse(Group.objects.filter(pk=group.pk).exists())
        self.assertFalse(MapEvent.objects.filter(pk=event.pk).exists())
        self.assertFalse(Challenge.objects.filter(pk=challenge.pk).exists())
        self.assertFalse(GroupXPContribution.objects.filter(pk=contribution.pk).exists())
        self.assertFalse(AttendanceSession.objects.filter(pk=session.pk).exists())
        self.assertFalse(EventCheckIn.objects.filter(pk=checkin.pk).exists())
        self.assertFalse(GameAttempt.objects.filter(pk=attempt.pk).exists())
        self.assertFalse(DrawingSubmission.objects.filter(pk=drawing.pk).exists())
        self.assertTrue(AuditLog.objects.filter(
            action='programme_deleted', target=str(self.hidden.id),
        ).exists())


class MultiProgrammeSecurityTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme_a = Programme.objects.create(name='Alpha', location='A', milestones=[{'tier':'silver','xp':100,'color':'#aaaaaa'}])
        self.programme_b = Programme.objects.create(name='Beta', location='B', milestones=[{'tier':'gold','xp':200,'color':'#bbbbbb'}])
        self.admin_user = User.objects.create_user('multi-admin', password='YouthQuest123!')
        self.admin = Profile.objects.create(user=self.admin_user, role='admin', gamertag='Admin', programme=self.programme_a)
        ProgrammeMembership.objects.create(user=self.admin_user, programme=self.programme_a)
        ProgrammeMembership.objects.create(user=self.admin_user, programme=self.programme_b)
        self.a_user = User.objects.create_user('alpha-kid', password='YouthQuest123!')
        self.a_profile = Profile.objects.create(user=self.a_user, role='youth', gamertag='AlphaKid', programme=self.programme_a)
        self.b_user = User.objects.create_user('beta-kid', password='YouthQuest123!')
        self.b_profile = Profile.objects.create(user=self.b_user, role='youth', gamertag='BetaKid', programme=self.programme_b)

    def login(self):
        response = self.client.post('/api/auth/login/', data=json.dumps({'username':'multi-admin','password':'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_admin_can_switch_between_authorised_instances_without_cross_scope(self):
        self.login()
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'switch','programmeId':self.programme_b.id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.programme_id, self.programme_b.id)
        overview = self.client.get('/api/admin/overview/').json()
        self.assertEqual(overview['programme']['id'], self.programme_b.id)
        self.assertEqual(overview['participants'], 1)
        self.assertEqual(overview['programme']['name'], 'Beta')
        audit = self.client.get('/api/admin/audit/').json()
        self.assertTrue(all(AuditLog.objects.get(pk=item['id']).programme_id == self.programme_b.id for item in audit['items']))

    def test_admin_can_create_and_switch_to_new_instance(self):
        self.login()
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'create','name':'Glasgow Quest','location':'Glasgow'}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        new_id = response.json()['id']
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'switch','programmeId':new_id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.programme_id, new_id)
        overview = self.client.get('/api/admin/overview/').json()
        self.assertEqual(overview['programme']['name'], 'Glasgow Quest')

    def test_admin_cannot_switch_to_unassigned_instance(self):
        self.login()
        outsider = Programme.objects.create(name='Private', location='P')
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'switch','programmeId':outsider.id}), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.programme_id, self.programme_a.id)

    def test_config_changes_are_scoped_to_selected_instance(self):
        self.login()
        response = self.client.post('/api/admin/config/', data=json.dumps({'programmeId':self.programme_a.id,'milestones':[{'tier':'silver','xp':150,'color':'#112233'}], 'streak_rules':[{'days':3,'multiplier':1.5}]}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.programme_a.refresh_from_db(); self.programme_b.refresh_from_db()
        self.assertEqual(self.programme_a.milestones[0]['xp'], 150)
        self.assertEqual(self.programme_b.milestones[0]['xp'], 200)
        self.assertEqual(self.programme_b.streak_rules, [{'days':3,'multiplier':1.3},{'days':7,'multiplier':1.5},{'days':14,'multiplier':2.0}])

    def test_admin_can_save_milestone_bonus_above_50000(self):
        self.login()
        response = self.client.post('/api/admin/config/', data=json.dumps({
            'programmeId': self.programme_a.id,
            'milestones': [{'tier':'silver', 'xp':100, 'color':'#112233', 'bonusXp':75000}],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.json())
        self.programme_a.refresh_from_db()
        self.assertEqual(self.programme_a.milestones[0]['bonusXp'], 75000)

    def test_public_explicit_instance_selection_returns_requested_instance(self):
        self.programme_a.public_enabled = True; self.programme_a.save(update_fields=['public_enabled'])
        self.programme_b.public_enabled = True; self.programme_b.save(update_fields=['public_enabled'])
        response = self.client.get(f'/api/public/?instanceId={self.programme_b.id}')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['instanceId'], self.programme_b.id)
        self.assertEqual(data['programme'], self.programme_b.name)
        self.assertEqual(response.headers.get('Cache-Control'), 'no-store, no-cache, must-revalidate, max-age=0')

    def test_public_only_exposes_enabled_instance(self):
        self.programme_a.public_enabled = True; self.programme_a.save(update_fields=['public_enabled'])
        self.programme_b.public_enabled = False; self.programme_b.save(update_fields=['public_enabled'])
        public = self.client.get('/api/public/').json()
        self.assertEqual(public['instanceId'], self.programme_a.id)
        self.assertEqual([x['id'] for x in public['instances']], [self.programme_a.id])
        self.assertEqual(self.client.get(f'/api/public/?instanceId={self.programme_b.id}').status_code, 404)

    def test_admin_can_hide_and_unhide_non_current_programme(self):
        self.login()
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'hide','programmeId':self.programme_b.id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.programme_b.refresh_from_db()
        self.assertFalse(self.programme_b.public_enabled)
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'unhide','programmeId':self.programme_b.id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.programme_b.refresh_from_db()
        self.assertTrue(self.programme_b.public_enabled)

    def test_admin_can_delete_non_current_programme(self):
        self.login()
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'delete','programmeId':self.programme_b.id}), content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Programme.objects.filter(pk=self.programme_b.id).exists())

class ProgrammeCloneTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.source = Programme.objects.create(name='Template', location='T')
        reward = Reward.objects.create(programme=self.source, name='Template Reward', description='Reward', awards=[{'name':'10 XP','xp':10,'quantity':1,'remaining':1,'available':True}])
        skill = Skill.objects.create(programme=self.source, name='Template Skill', description='Skill', xp_reward=50)
        SkillMilestone.objects.create(skill=skill, name='First', progress=50, xp=20, reward=reward, order=1)
        Challenge.objects.create(programme=self.source, title='Template Game', description='Game', xp_reward=100)
        self.user = User.objects.create_user('clone-admin', password='YouthQuest123!')
        self.profile = Profile.objects.create(user=self.user, role='admin', gamertag='Admin', programme=self.source)
        ProgrammeMembership.objects.create(user=self.user, programme=self.source)

    def test_clone_copies_configuration_without_assignments_or_people(self):
        self.client.post('/api/auth/login/', data=json.dumps({'username':'clone-admin','password':'YouthQuest123!'}), content_type='application/json')
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'create','name':'Cloned Programme','location':'C','cloneFromId':self.source.id}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        clone = Programme.objects.get(pk=response.json()['id'])
        self.assertFalse(clone.public_enabled)
        self.assertEqual(Skill.objects.filter(programme=clone).count(), 1)
        self.assertEqual(Reward.objects.filter(programme=clone).count(), 1)
        self.assertEqual(Challenge.objects.filter(programme=clone).count(), 1)
        self.assertEqual(SkillMilestone.objects.filter(skill__programme=clone).count(), 1)
        self.assertFalse(Group.objects.filter(programme=clone).exists())

class LiveDashboardTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Live Programme', location='Test')
        self.user = User.objects.create_user('live-youth', password='YouthQuest123!')
        self.profile = Profile.objects.create(user=self.user, role='youth', gamertag='Live', programme=self.programme)

    def test_youth_dashboard_loads_successfully(self):
        self.client.post('/api/auth/login/', data=json.dumps({'username':'live-youth','password':'YouthQuest123!'}), content_type='application/json')
        response = self.client.get('/api/dashboard/')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['profile']['gamertag'], 'Live')
        self.assertIn('achievementStats', payload)
        self.assertIn('events', payload)

    def test_relevant_changes_touch_programme_revision(self):
        before = self.programme.updated_at
        group = Group.objects.create(name='Live Group', programme=self.programme)
        self.programme.refresh_from_db()
        self.assertGreaterEqual(self.programme.updated_at, before)
        before = self.programme.updated_at
        XPTransaction.objects.create(target=self.profile, actor=self.user, amount=10, source='test', reason='Live update')
        self.programme.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertGreaterEqual(self.programme.updated_at, before)
        self.assertIsNotNone(self.profile.updated_at)

    def test_public_live_stream_is_scoped_to_public_programme(self):
        self.programme.public_enabled = True
        self.programme.save(update_fields=['public_enabled'])
        response = self.client.get(f'/api/live/events/?scope=public&instanceId={self.programme.id}')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get('Content-Type'), 'text/event-stream')
        self.assertEqual(response.get('Cache-Control'), 'no-store, no-cache, must-revalidate, max-age=0')

class PublicProgrammeIntegrityTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.a = Programme.objects.create(name='Alpha Public', location='A', public_enabled=True, status='active')
        self.b = Programme.objects.create(name='Beta Public', location='B', public_enabled=True, status='active')
        self.a_group = Group.objects.create(name='Alpha Group', programme=self.a, xp=111)
        self.b_group = Group.objects.create(name='Beta Group', programme=self.b, xp=222)
        self.a_user = User.objects.create_user('alpha-public', password='YouthQuest123!')
        self.a_profile = Profile.objects.create(user=self.a_user, role='youth', gamertag='Alpha Player', programme=self.a, public_opt_in=True, current_xp=111)
        self.b_user = User.objects.create_user('beta-public', password='YouthQuest123!')
        self.b_profile = Profile.objects.create(user=self.b_user, role='youth', gamertag='Beta Player', programme=self.b, public_opt_in=True, current_xp=222)

    def test_selected_public_instance_contains_only_selected_programme_data(self):
        data = self.client.get(f'/api/public/?instanceId={self.b.id}').json()
        self.assertEqual(data['instanceId'], self.b.id)
        self.assertEqual(data['programme'], self.b.name)
        self.assertEqual(data['location'], self.b.location)
        self.assertEqual([g['name'] for g in data['groups']], ['Beta Group'])
        self.assertEqual(data['stats']['participants'], 1)
        self.assertNotIn('Alpha Group', {g['name'] for g in data['groups']})

    def test_public_instance_search_is_bounded_and_filters_by_name_or_location(self):
        for index in range(40):
            Programme.objects.create(name=f'Long Programme {index:02d}', location='North', public_enabled=True, status='active')
        response = self.client.get('/api/public/instances/?q=Long')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['total'], 40)
        self.assertLessEqual(len(payload['items']), 30)
        response = self.client.get('/api/public/instances/?q=Beta')
        self.assertEqual([item['id'] for item in response.json()['items']], [self.b.id])

    def test_profile_without_programme_never_falls_back_to_another_programme(self):
        user = User.objects.create_user('unassigned-user', password='YouthQuest123!')
        profile = Profile.objects.create(user=user, role='youth', gamertag='Unassigned')
        self.assertIsNone(active_programme_for(profile))
        self.assertEqual(milestone_tier(profile), 'grey')

class XPProgrammeIntegrityTests(TestCase):
    def test_xp_history_is_pinned_to_the_programme_at_award_time(self):
        from core.services import award_xp
        programme_a = Programme.objects.create(name='XP A', location='A')
        programme_b = Programme.objects.create(name='XP B', location='B')
        user = User.objects.create_user('xp-integrity', password='YouthQuest123!')
        profile = Profile.objects.create(user=user, role='youth', gamertag='XP', programme=programme_a)
        actor = User.objects.create_user('xp-worker', password='YouthQuest123!')
        Profile.objects.create(user=actor, role='worker', gamertag='Worker', programme=programme_a)
        tx_a, _ = award_xp(target=profile, actor=actor, amount=10, source='test', reason='A')
        profile.programme = programme_b
        profile.save(update_fields=['programme'])
        tx_b, _ = award_xp(target=profile, actor=actor, amount=20, source='test', reason='B')
        self.assertEqual(tx_a.programme_id, programme_a.id)
        self.assertEqual(tx_b.programme_id, programme_b.id)
        self.assertEqual(profile.xp_transactions.filter(programme=programme_a).count(), 1)
        self.assertEqual(profile.xp_transactions.filter(programme=programme_b).count(), 1)

class ScratchCardFulfilmentAndAccountAccessTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='Scratch Programme',location='Test')
        self.worker_user=User.objects.create_user('scratch-worker',password='YouthQuest123!')
        self.worker=Profile.objects.create(user=self.worker_user,role='worker',gamertag='Worker',programme=self.programme)
        self.player_user=User.objects.create_user('scratch-player',password='YouthQuest123!')
        self.player=Profile.objects.create(user=self.player_user,role='youth',gamertag='Player',programme=self.programme)

    def login(self,username):
        response=self.client.post('/api/auth/login/',data=json.dumps({'username':username,'password':'YouthQuest123!'}),content_type='application/json')
        self.assertEqual(response.status_code,200)

    def test_worker_can_revoke_restore_and_soft_delete_player(self):
        self.login('scratch-worker')
        response=self.client.post('/api/staff/accounts/',data=json.dumps({'action':'set_access','userId':self.player_user.id,'active':False}),content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.player_user.refresh_from_db(); self.assertFalse(self.player_user.is_active)
        response=self.client.post('/api/staff/accounts/',data=json.dumps({'action':'set_access','userId':self.player_user.id,'active':True}),content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.player_user.refresh_from_db(); self.assertTrue(self.player_user.is_active)
        response=self.client.post('/api/staff/accounts/',data=json.dumps({'action':'delete','userId':self.player_user.id}),content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.player_user.refresh_from_db(); self.player.refresh_from_db()
        self.assertFalse(self.player_user.is_active); self.assertEqual(self.player.gamertag,'Deleted account')

    def test_xp_scratch_claim_is_auto_awarded_without_fulfilment(self):
        reward=Reward.objects.create(programme=self.programme,name='XP Card',description='',awards=[{'name':'10 XP','type':'xp','value':'10','xp':10,'quantity':1,'remaining':1,'weightage':1,'available':True}],fallback_xp=0)
        RewardAssignment.objects.create(reward=reward,target_profile=self.player,assigned_by=self.worker_user)
        self.login('scratch-player')
        response=self.client.post('/api/scratch/claim/',data=json.dumps({'rewardId':reward.id}),content_type='application/json')
        self.assertEqual(response.status_code,201)
        self.assertEqual(response.json()['fulfillmentStatus'],None)
        self.assertFalse(RewardFulfillment.objects.filter(claim__reward=reward).exists())
        self.player.refresh_from_db(); self.assertEqual(self.player.current_xp,10)
        # A scratch claim is one user-facing reward event: generic XP/milestone/level
        # notifications must not create extra popups for the same scratch action.
        self.assertEqual(Notification.objects.filter(profile=self.player).count(), 1)
        self.assertEqual(Notification.objects.filter(profile=self.player, kind='reward').count(), 1)

    def test_pending_reward_assignment_is_upgraded_to_claim_result(self):
        reward=Reward.objects.create(programme=self.programme,name='Mystery Card',description='',awards=[{'name':'25 XP','type':'xp','xp':25,'quantity':1,'remaining':1,'weightage':1,'available':True}],fallback_xp=0)
        RewardAssignment.objects.create(reward=reward,target_profile=self.player,assigned_by=self.worker_user)
        from core.services import create_notification
        pending=create_notification(profile=self.player,title='New reward available',body='Mystery Card is now available.',kind='reward',url='/rewards')
        self.assertIsNotNone(pending)
        self.login('scratch-player')
        response=self.client.post('/api/scratch/claim/',data=json.dumps({'rewardId':reward.id}),content_type='application/json')
        self.assertEqual(response.status_code,201)
        self.assertEqual(Notification.objects.filter(profile=self.player).count(),1)
        n=Notification.objects.get(profile=self.player)
        self.assertEqual(n.title,'Scratch card reward')
        self.assertIn('25 XP',n.body)
        self.assertIsNone(n.popup_delivered_at)

    def test_delivering_same_popup_twice_only_claims_once(self):
        from core.services import create_notification
        n=create_notification(profile=self.player,title='+5 XP',body='Test',kind='xp',url='/')
        self.login('scratch-player')
        ids=[n.id]
        r=self.client.post('/api/notifications/popup-delivered/',data=json.dumps({'ids':ids}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertEqual(r.json()['updated'],1); self.assertEqual(r.json()['ids'],ids)
        r=self.client.post('/api/notifications/popup-delivered/',data=json.dumps({'ids':ids}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertEqual(r.json()['updated'],0); self.assertEqual(r.json()['ids'],[])

    def test_physical_scratch_claim_creates_pending_fulfilment(self):
        reward=Reward.objects.create(programme=self.programme,name='Pizza Card',description='',awards=[{'name':'Pizza','type':'physical','value':'Large pizza','xp':0,'quantity':1,'remaining':1,'weightage':1,'available':True}],fallback_xp=0)
        RewardAssignment.objects.create(reward=reward,target_profile=self.player,assigned_by=self.worker_user)
        self.login('scratch-player')
        response=self.client.post('/api/scratch/claim/',data=json.dumps({'rewardId':reward.id}),content_type='application/json')
        self.assertEqual(response.status_code,201)
        self.assertEqual(response.json()['fulfillmentStatus'],'pending')
        self.assertTrue(RewardFulfillment.objects.filter(claim__reward=reward,status='pending').exists())


class RungRewardApprovalTests(TestCase):
    """Rung rewards unlock the catalog scratch card, never the hidden prize."""

    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(
            name='Rung Rewards', location='Test',
            login_reward_config={'enabled': False},
        )
        self.worker_user = User.objects.create_user('rung-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)
        self.player_user = User.objects.create_user('rung-player', password='YouthQuest123!')
        self.player = Profile.objects.create(user=self.player_user, role='youth', gamertag='Player', programme=self.programme)

    def login(self, username):
        response = self.client.post(
            '/api/auth/login/',
            data=json.dumps({'username': username, 'password': 'YouthQuest123!'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)

    def make_reward(self, name, awards):
        return Reward.objects.create(
            programme=self.programme,
            name=name,
            description='A surprise scratch-card reward.',
            awards=awards,
            fallback_xp=0,
        )

    def unlock_rung(self, reward, threshold=10):
        rung = LevelRung.objects.create(
            programme=self.programme,
            name='Rung checkpoint',
            xp=threshold,
            reward=reward,
        )
        from core.services import award_xp
        award_xp(
            target=self.player,
            actor=self.worker_user,
            amount=threshold,
            source='staff-award',
            reason='Reach rung',
            programme=self.programme,
        )
        self.assertTrue(LevelRungUnlock.objects.filter(rung=rung, profile=self.player).exists())
        return rung

    def test_rung_unlock_assigns_catalog_card_without_exposing_internal_prize(self):
        reward = self.make_reward('Mystery Box', [{
            'name': 'Secret Pizza', 'type': 'physical', 'value': 'pizza-voucher-code',
            'quantity': 1, 'remaining': 1, 'available': True,
        }])
        reward.description = 'Secret Pizza for your group - Friday'
        reward.save(update_fields=['description'])
        self.unlock_rung(reward)
        self.assertTrue(RewardAssignment.objects.filter(
            reward=reward, target_profile=self.player, active=True,
        ).exists())
        self.assertFalse(LevelAwardGrant.objects.filter(profile=self.player).exists())

        self.login('rung-player')
        dashboard = self.client.get('/api/dashboard/')
        rewards = self.client.get('/api/rewards/')
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(rewards.status_code, 200)
        self.assertEqual([item['id'] for item in rewards.json()['items']], [reward.id])
        payload = json.dumps({'dashboard': dashboard.json(), 'rewards': rewards.json()})
        self.assertIn('Mystery Box', payload)
        self.assertNotIn('Secret Pizza', payload)
        self.assertNotIn('pizza-voucher-code', payload)
        self.assertNotIn('Secret Pizza for your group', payload)
        reward_item = rewards.json()['items'][0]
        self.assertNotIn('description', reward_item)
        self.assertNotIn('awardCount', reward_item)
        self.assertNotIn('description', dashboard.json()['rewardCards'][0])
        self.assertNotIn('awardCount', dashboard.json()['rewardCards'][0])
        self.assertEqual(dashboard.json()['pendingRewardsCount'], 1)
        self.assertEqual(dashboard.json()['pendingGamesCount'], 0)

    def test_rung_non_xp_scratch_prize_waits_for_staff_approval(self):
        reward = self.make_reward('Mystery Box', [{
            'name': 'Secret Pizza', 'type': 'physical', 'value': 'pizza-voucher-code',
            'quantity': 1, 'remaining': 1, 'available': True,
        }])
        self.unlock_rung(reward)
        self.login('rung-player')
        response = self.client.post(
            '/api/scratch/claim/',
            data=json.dumps({'rewardId': reward.id}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(body['fulfillmentStatus'], 'pending')
        self.assertTrue(body['approvalRequired'])
        fulfillment = RewardFulfillment.objects.get(claim_id=body['claimId'])
        self.assertEqual(fulfillment.status, 'pending')
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, 10)  # no non-XP prize auto-awarded

        self.login('rung-worker')
        listing = self.client.get('/api/staff/rewards/')
        self.assertEqual(listing.status_code, 200)
        row = next(item for item in listing.json()['fulfillments'] if item['id'] == fulfillment.id)
        self.assertEqual(row['status'], 'pending')
        self.assertEqual(row['claim__award_name'], 'Secret Pizza')
        fulfilled = self.client.post(
            '/api/staff/rewards/',
            data=json.dumps({'action': 'fulfill', 'fulfillmentId': fulfillment.id}),
            content_type='application/json',
        )
        self.assertEqual(fulfilled.status_code, 200, fulfilled.content)
        self.assertEqual(fulfilled.json()['status'], 'fulfilled')
        fulfillment.refresh_from_db()
        self.assertEqual(fulfillment.status, 'fulfilled')
        self.assertEqual(fulfillment.fulfilled_by_id, self.worker_user.id)
        self.assertTrue(Notification.objects.filter(
            profile=self.player, title='Prize approved', kind='reward',
        ).exists())

        self.client.logout()
        self.login('rung-player')
        rewards = self.client.get('/api/rewards/').json()
        claim_row = next(item for item in rewards['scratchAwards'] if item['id'] == body['claimId'])
        self.assertEqual(claim_row['status'], 'fulfilled')

    def test_staff_fulfillment_tabs_paginate_ten_and_update_approval_badge(self):
        reward = self.make_reward('Pizza Card', [{
            'name': 'Pizza', 'type': 'physical', 'value': 'pizza',
            'quantity': 20, 'remaining': 20, 'available': True,
        }])
        for i in range(12):
            claim = ScratchClaim.objects.create(
                reward=reward, profile=self.player,
                award_name=f'Pizza {i}', award_type='physical',
            )
            RewardFulfillment.objects.create(claim=claim)
        history_claim = ScratchClaim.objects.create(
            reward=reward, profile=self.player,
            award_name='History Pizza', award_type='physical',
        )
        RewardFulfillment.objects.create(
            claim=history_claim, status='fulfilled',
            fulfilled_by=self.worker_user, fulfilled_at=timezone.now(),
        )
        self.login('rung-worker')
        counts = self.client.get('/api/approvals/count/').json()
        self.assertEqual(counts['scratchPrizes'], 12)
        first = self.client.get(
            '/api/staff/rewards/?fulfillmentStatus=pending&fulfillmentPage=1&fulfillmentLimit=10'
        ).json()
        self.assertEqual(len(first['fulfillments']), 10)
        self.assertEqual(first['fulfillmentMeta']['total'], 12)
        self.assertEqual(first['fulfillmentMeta']['totalPages'], 2)
        self.assertTrue(first['fulfillmentMeta']['hasMore'])
        self.assertEqual(first['fulfillmentCounts'], {'pending': 12, 'fulfilled': 1})
        second = self.client.get(
            '/api/staff/rewards/?fulfillmentStatus=pending&fulfillmentPage=2&fulfillmentLimit=10'
        ).json()
        self.assertEqual(len(second['fulfillments']), 2)
        self.assertFalse(second['fulfillmentMeta']['hasMore'])
        history = self.client.get(
            '/api/staff/rewards/?fulfillmentStatus=fulfilled&fulfillmentPage=1&fulfillmentLimit=10'
        ).json()
        self.assertEqual(len(history['fulfillments']), 1)
        self.assertEqual(history['fulfillments'][0]['claim__award_name'], 'History Pizza')
        self.assertEqual(history['fulfillmentMeta']['total'], 1)
        pending_id = first['fulfillments'][0]['id']
        fulfilled = self.client.post(
            '/api/staff/rewards/',
            data=json.dumps({'action': 'fulfill', 'fulfillmentId': pending_id}),
            content_type='application/json',
        )
        self.assertEqual(fulfilled.status_code, 200, fulfilled.content)
        counts = self.client.get('/api/approvals/count/').json()
        self.assertEqual(counts['scratchPrizes'], 11)

    def test_pending_scratch_qr_prize_value_is_hidden_until_staff_fulfil(self):
        reward = self.make_reward('QR Box', [{
            'name': 'Secret QR', 'type': 'qr', 'value': 'super-secret-qr-code',
            'quantity': 1, 'remaining': 1, 'available': True,
        }])
        self.unlock_rung(reward)
        self.login('rung-player')
        response = self.client.post(
            '/api/scratch/claim/',
            data=json.dumps({'rewardId': reward.id}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertEqual(body['fulfillmentStatus'], 'pending')
        self.assertTrue(body['approvalRequired'])

        rewards_payload = self.client.get('/api/rewards/').json()
        pending_row = next(item for item in rewards_payload['scratchAwards'] if item['id'] == body['claimId'])
        self.assertEqual(pending_row['status'], 'pending')
        self.assertNotIn('awardValue', pending_row)
        self.assertNotIn('super-secret-qr-code', json.dumps(rewards_payload))

        fulfillment = RewardFulfillment.objects.get(claim_id=body['claimId'])
        self.client.logout()
        self.login('rung-worker')
        fulfilled = self.client.post(
            '/api/staff/rewards/',
            data=json.dumps({'action': 'fulfill', 'fulfillmentId': fulfillment.id}),
            content_type='application/json',
        )
        self.assertEqual(fulfilled.status_code, 200, fulfilled.content)

        self.client.logout()
        self.login('rung-player')
        after = self.client.get('/api/rewards/').json()
        fulfilled_row = next(item for item in after['scratchAwards'] if item['id'] == body['claimId'])
        self.assertEqual(fulfilled_row['status'], 'fulfilled')
        self.assertEqual(fulfilled_row['awardValue'], 'super-secret-qr-code')

    def test_rung_xp_scratch_prize_is_credited_directly(self):
        reward = self.make_reward('Mystery Box', [{
            'name': '25 XP', 'type': 'xp', 'xp': 25,
            'quantity': 1, 'remaining': 1, 'available': True,
        }])
        self.unlock_rung(reward)
        self.login('rung-player')
        response = self.client.post(
            '/api/scratch/claim/',
            data=json.dumps({'rewardId': reward.id}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertIsNone(body['fulfillmentStatus'])
        self.assertFalse(body['approvalRequired'])
        self.assertFalse(RewardFulfillment.objects.filter(claim_id=body['claimId']).exists())
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, 35)

    def test_pending_level_award_hides_prize_until_staff_approve(self):
        reward = self.make_reward('Catalog Card', [{
            'name': 'Secret Voucher', 'type': 'voucher', 'value': 'voucher-code',
            'quantity': 1, 'remaining': 1, 'available': True,
        }])
        rung = LevelRung.objects.create(
            programme=self.programme, name='Legacy rung', xp=5, reward=reward,
        )
        unlock = LevelRungUnlock.objects.create(rung=rung, profile=self.player)
        grant = LevelAwardGrant.objects.create(
            rung=rung,
            programme=self.programme,
            profile=self.player,
            unlock=unlock,
            reward=reward,
            reward_name=reward.name,
            award_name='Secret Voucher',
            award_type='voucher',
            award_value='voucher-code',
            status='pending',
        )
        self.login('rung-player')
        before = json.dumps(self.client.get('/api/rewards/').json())
        self.assertNotIn('Secret Voucher', before)
        self.assertNotIn('voucher-code', before)

        self.login('rung-worker')
        approved = self.client.post(
            '/api/level-awards/',
            data=json.dumps({'grantId': grant.id, 'decision': 'approve'}),
            content_type='application/json',
        )
        self.assertEqual(approved.status_code, 200, approved.content)
        grant.refresh_from_db()
        self.assertEqual(grant.status, 'approved')

        self.client.logout()
        self.login('rung-player')
        after = self.client.get('/api/rewards/').json()
        row = next(item for item in after['rungAwards'] if item['id'] == grant.id)
        self.assertEqual(row['awardName'], 'Secret Voucher')
        self.assertEqual(row['awardValue'], 'voucher-code')


class BenchmarkGameIntegrityTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='Games',location='London')
        self.wu=User.objects.create_user('game-worker',password='YouthQuest123!'); self.worker=Profile.objects.create(user=self.wu,role='worker',gamertag='Worker',programme=self.programme)
        self.pu=User.objects.create_user('game-player',password='YouthQuest123!'); self.player=Profile.objects.create(user=self.pu,role='youth',gamertag='Player',programme=self.programme)
    def login(self,name):
        r=self.client.post('/api/auth/login/',data=json.dumps({'username':name,'password':'YouthQuest123!'}),content_type='application/json'); self.assertEqual(r.status_code,200)
    def test_reaction_game_scores_on_server_and_awards_configured_xp(self):
        game=Challenge.objects.create(programme=self.programme,kind='reaction',title='Reaction',description='React',xp_reward=100,score_ranges=[{'min':80,'max':100,'xp':90},{'min':0,'max':79,'xp':10}],retries_per_player=1,game_config={})
        GameAssignment.objects.create(game=game,assigned_by=self.wu,target_profile=self.player)
        self.login('game-player')
        start=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':game.assignments.first().id}),content_type='application/json')
        self.assertEqual(start.status_code,201); attempt=start.json()['attemptId']
        result=self.client.post('/api/games/submit/',data=json.dumps({'attemptId':attempt,'result':{'milliseconds':200},'durationMs':1000}),content_type='application/json')
        self.assertEqual(result.status_code,201); self.assertEqual(result.json()['xp'],90)
        self.player.refresh_from_db(); self.assertEqual(self.player.current_xp,90); self.assertEqual(GameAttempt.objects.get(id=attempt).status,'completed')
    def test_invalid_benchmark_result_cannot_award_xp(self):
        game=Challenge.objects.create(programme=self.programme,kind='number_memory',title='Number',description='Remember',score_ranges=[{'min':0,'max':100,'xp':100}],game_config={'digits':6})
        assignment=GameAssignment.objects.create(game=game,assigned_by=self.wu,target_profile=self.player)
        self.login('game-player'); start=self.client.post('/api/games/start/',data=json.dumps({'gameId':game.id,'assignmentId':assignment.id}),content_type='application/json')
        attempt=start.json()['attemptId']; response=self.client.post('/api/games/submit/',data=json.dumps({'attemptId':attempt,'result':{'number':'not-a-number'}}),content_type='application/json')
        self.assertEqual(response.status_code,400); self.player.refresh_from_db(); self.assertEqual(self.player.current_xp,0); self.assertEqual(GameAttempt.objects.get(id=attempt).status,'started')

class EventDateIntegrityTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False); self.programme=Programme.objects.create(name='Events',location='London')
        self.u=User.objects.create_user('event-worker',password='YouthQuest123!'); self.p=Profile.objects.create(user=self.u,role='worker',gamertag='Worker',programme=self.programme)
    def test_local_wall_clock_event_is_not_shifted_on_create(self):
        self.client.post('/api/auth/login/',data=json.dumps({'username':'event-worker','password':'YouthQuest123!'}),content_type='application/json')
        response=self.client.post('/api/map-event/',data=json.dumps({'title':'Quest','description':'D','locationName':'Centre','lat':51.5,'lng':-0.1,'startAt':'2099-06-10T15:30','endAt':'2099-06-10T16:30'}),content_type='application/json')
        self.assertEqual(response.status_code,200); event=MapEvent.objects.get(); self.assertEqual(event.start_at.astimezone(timezone.get_current_timezone()).strftime('%Y-%m-%d %H:%M'),'2099-06-10 15:30')


class SecurityHardeningRegressionTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Hardening', location='London', max_worker_points=50)
        self.worker_user = User.objects.create_user('hard-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)
        self.youth_user = User.objects.create_user('hard-youth', password='YouthQuest123!')
        self.youth = Profile.objects.create(user=self.youth_user, role='youth', gamertag='Youth', programme=self.programme)

    def login(self, username):
        r = self.client.post('/api/auth/login/', data=json.dumps({'username': username, 'password': 'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(r.status_code, 200)

    def test_malformed_json_is_rejected(self):
        self.login('hard-worker')
        r = self.client.post('/api/points/scan/', data='{"amount":', content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('detail', r.json())

    def test_qr_points_have_same_upper_bound_as_manual_awards(self):
        self.login('hard-worker')
        token = self.client.post('/api/points/qr/', data='{}', content_type='application/json')
        # A worker cannot request a youth QR; create it under the youth account.
        self.client.logout()
        self.login('hard-youth')
        token = self.client.post('/api/points/qr/', data='{}', content_type='application/json').json()['token']
        self.client.logout()
        self.login('hard-worker')
        r = self.client.post('/api/points/scan/', data=json.dumps({'token': token, 'amount': 5001}), content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.youth.current_xp, 0)

    def test_worker_skill_progress_updates_young_person(self):
        self.login('hard-worker')
        skill = Skill.objects.create(programme=self.programme, name='Teamwork', description='Teamwork', xp_reward=10, active=True)
        SkillAssignment.objects.create(skill=skill, assigned_by=self.worker_user, target_profile=self.youth, active=True)
        r = self.client.post('/api/skills/progress/', data=json.dumps({'skillId': skill.id, 'profileId': self.youth.id, 'progress': 50}), content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(ProfileSkill.objects.filter(profile=self.youth, skill=skill, progress=50).exists())
        self.assertFalse(ProfileSkill.objects.filter(profile=self.worker, skill=skill).exists())

    def test_cross_programme_worker_cannot_award_points(self):
        other_programme = Programme.objects.create(name='Other', location='Leeds')
        other_user = User.objects.create_user('other-youth', password='YouthQuest123!')
        other = Profile.objects.create(user=other_user, role='youth', gamertag='Other', programme=other_programme)
        self.login('hard-worker')
        r = self.client.post('/api/points/awards/', data=json.dumps({'profileId': other.id, 'amount': 10, 'reason': 'test'}), content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(other.current_xp, 0)

class V57RegressionTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='V57',location='Edinburgh',target_xp=10000,milestones=[{'tier':'bronze','xp':2000,'color':'#9d8cff'}])
        self.admin_user=User.objects.create_user('v57-admin',password='YouthQuest123!')
        self.admin=Profile.objects.create(user=self.admin_user,role='admin',gamertag='Admin',programme=self.programme)
        self.worker_user=User.objects.create_user('v57-worker',password='YouthQuest123!')
        self.worker=Profile.objects.create(user=self.worker_user,role='worker',gamertag='Worker',programme=self.programme)
        self.player_user=User.objects.create_user('v57-player',password='YouthQuest123!')
        self.player=Profile.objects.create(user=self.player_user,role='youth',gamertag='Player',programme=self.programme)

    def login(self, username):
        response=self.client.post('/api/auth/login/',data=json.dumps({'username':username,'password':'YouthQuest123!'}),content_type='application/json')
        self.assertEqual(response.status_code,200)

    def test_youth_dashboard_loads(self):
        self.login('v57-player')
        response=self.client.get('/api/dashboard/')
        self.assertEqual(response.status_code,200)
        self.assertIn('awards',response.json())

    def test_youth_dashboard_exposes_assigned_scratch_card_and_rewards_endpoint_uses_active_programme(self):
        reward=Reward.objects.create(programme=self.programme,name='Dashboard Scratch',description='Reveal it',awards=[{'name':'25 XP','type':'xp','xp':25,'quantity':1,'remaining':1,'weightage':1,'available':True}],fallback_xp=0)
        RewardAssignment.objects.create(reward=reward,target_profile=self.player,assigned_by=self.admin_user,active=True)
        self.login('v57-player')
        dashboard=self.client.get('/api/dashboard/')
        self.assertEqual(dashboard.status_code,200)
        payload=dashboard.json()
        self.assertTrue(payload.get('rewardAvailable'))
        self.assertEqual(payload.get('rewardCards',[{}])[0].get('id'),reward.id)
        rewards=self.client.get('/api/rewards/')
        self.assertEqual(rewards.status_code,200)
        self.assertEqual([item['id'] for item in rewards.json().get('items',[])],[reward.id])

    def test_milestone_reward_is_unlocked_once(self):
        reward=Reward.objects.create(programme=self.programme,name='Milestone Scratch',description='Prize',awards=[{'name':'Pizza','type':'physical','quantity':1,'remaining':1,'weightage':1}],start_at=timezone.now(),end_at=timezone.now()+timedelta(days=7))
        self.programme.milestones=[{'tier':'bronze','xp':2000,'color':'#9d8cff','rewardId':reward.id}]
        self.programme.save(update_fields=['milestones'])
        from core.services import award_xp
        award_xp(target=self.player,actor=self.admin_user,amount=2000,source='staff-award',reason='Milestone test')
        self.assertEqual(RewardAssignment.objects.filter(reward=reward,target_profile=self.player,active=True).count(),1)
        self.assertEqual(Notification.objects.filter(profile=self.player,kind='reward').count(),1)
        award_xp(target=self.player,actor=self.admin_user,amount=100,source='staff-award',reason='Follow up')
        self.assertEqual(RewardAssignment.objects.filter(reward=reward,target_profile=self.player,active=True).count(),1)

    def test_public_map_hides_coordinates_without_token(self):
        MapEvent.objects.create(programme=self.programme,title='Edinburgh Quest',location_name='Centre',lat=55.9533,lng=-3.1883,start_at=timezone.now(),end_at=timezone.now()+timedelta(hours=1))
        response=self.client.get(f'/api/public/?instanceId={self.programme.id}')
        self.assertEqual(response.status_code,200)
        self.assertNotIn('lat',response.json().get('currentEvent') or {})
        self.assertNotIn('lng',response.json().get('currentEvent') or {})

class V58HardeningTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='V58', location='Edinburgh')
        self.youth_user = User.objects.create_user('v58-youth', password='YouthQuest123!')
        self.youth = Profile.objects.create(user=self.youth_user, role='youth', gamertag='Player', programme=self.programme)
        self.worker_user = User.objects.create_user('v58-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)

    def login(self, username):
        response = self.client.post('/api/auth/login/', data=json.dumps({'username': username, 'password': 'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_youth_cannot_manage_staff_rewards(self):
        self.login('v58-youth')
        self.assertEqual(self.client.get('/api/staff/rewards/').status_code, 403)
        self.assertEqual(self.client.post('/api/staff/rewards/', data=json.dumps({'action': 'delete', 'rewardId': 1}), content_type='application/json').status_code, 403)

    def test_youth_cannot_manage_staff_accounts(self):
        self.login('v58-youth')
        self.assertEqual(self.client.get('/api/staff/accounts/').status_code, 403)
        self.assertEqual(self.client.post('/api/staff/accounts/', data=json.dumps({'username': 'intruder', 'password': 'StrongPass123!', 'gamertag': 'Intruder', 'role': 'youth'}), content_type='application/json').status_code, 403)

    def test_reward_claim_creates_single_reward_notification(self):
        reward = Reward.objects.create(programme=self.programme, name='Scratch', description='Prize', fallback_xp=20, awards=[])
        RewardAssignment.objects.create(reward=reward, target_profile=self.youth, assigned_by=self.worker_user, active=True)
        self.login('v58-youth')
        response = self.client.post('/api/scratch/claim/', data=json.dumps({'rewardId': reward.id}), content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Notification.objects.filter(profile=self.youth, kind='reward').count(), 1)

class V61GameScoringAndNotificationTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='V61',location='Edinburgh',max_worker_points=100)
        self.admin_user=User.objects.create_user('v61-admin',password='YouthQuest123!')
        self.admin=Profile.objects.create(user=self.admin_user,role='admin',gamertag='Admin',programme=self.programme)
        self.worker_user=User.objects.create_user('v61-worker',password='YouthQuest123!')
        self.worker=Profile.objects.create(user=self.worker_user,role='worker',gamertag='Worker',programme=self.programme)
        self.player_user=User.objects.create_user('v61-player',password='YouthQuest123!')
        self.player=Profile.objects.create(user=self.player_user,role='youth',gamertag='Player',programme=self.programme)
    def login(self, username):
        r=self.client.post('/api/auth/login/',data=json.dumps({'username':username,'password':'YouthQuest123!'}),content_type='application/json'); self.assertEqual(r.status_code,200)
    def test_game_specific_scoring_uses_raw_units(self):
        from core.game_engine import game_specific_xp
        reaction={'scoring':[{'maxMs':250,'xp':100},{'maxMs':350,'xp':60},{'maxMs':5000,'xp':15}]}
        self.assertEqual(game_specific_xp('reaction',250,reaction,[],100),100)
        self.assertEqual(game_specific_xp('reaction',302,reaction,[],100),60)
        self.assertEqual(game_specific_xp('reaction',377,reaction,[],100),15)
        typing={'scoring':[{'minWpm':80,'xp':100},{'minWpm':50,'xp':60},{'minWpm':20,'xp':20}]}
        self.assertEqual(game_specific_xp('typing',80,typing,[],100),100)
        self.assertEqual(game_specific_xp('typing',55,typing,[],100),60)
        self.assertEqual(game_specific_xp('reaction',200,{'scoring':[{'maxMs':200,'xp':100},{'maxMs':200,'xp':50}]},[],100),0)
    def test_group_award_updates_all_members(self):
        other_user=User.objects.create_user('v61-player2',password='YouthQuest123!')
        other=Profile.objects.create(user=other_user,role='youth',gamertag='Player2',programme=self.programme)
        group=Group.objects.create(name='Quest Group',programme=self.programme); group.members.add(self.player,other)
        self.login('v61-worker')
        r=self.client.post('/api/points/awards/',data=json.dumps({'groupId':group.id,'amount':25,'reason':'Team activity'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.player.refresh_from_db(); other.refresh_from_db()
        self.assertEqual(self.player.current_xp,25); self.assertEqual(other.current_xp,25)
    def test_group_penalty_updates_all_members(self):
        other_user=User.objects.create_user('v61-player3',password='YouthQuest123!')
        other=Profile.objects.create(user=other_user,role='youth',gamertag='Player3',programme=self.programme,current_xp=50,lifetime_xp=50)
        self.player.current_xp=50; self.player.save(update_fields=['current_xp'])
        group=Group.objects.create(name='Penalty Group',programme=self.programme); group.members.add(self.player,other)
        self.login('v61-worker')
        r=self.client.post('/api/points/penalty/',data=json.dumps({'groupId':group.id,'amount':10,'reason':'Correction'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.player.refresh_from_db(); other.refresh_from_db()
        self.assertEqual(self.player.current_xp,40); self.assertEqual(other.current_xp,40)
    def test_admin_approval_notifies_requesting_worker(self):
        req=PointAwardRequest.objects.create(target=self.player,requested_by=self.worker_user,amount=150,reason='Big team award')
        self.login('v61-admin')
        r=self.client.post('/api/points/awards/review/',data=json.dumps({'requestId':req.id,'decision':'approve'}),content_type='application/json')
        self.assertEqual(r.status_code,200)
        self.assertTrue(Notification.objects.filter(profile=self.worker,kind='approval',title='Points request approved').exists())

    def test_admin_rejection_notifies_requesting_worker(self):
        self.worker.notifications_opt_in=True
        self.worker.save(update_fields=['notifications_opt_in'])
        req=PointAwardRequest.objects.create(target=self.player,requested_by=self.worker_user,amount=150,reason='Big team award')
        self.login('v61-admin')
        r=self.client.post('/api/points/awards/review/',data=json.dumps({'requestId':req.id,'decision':'reject','reason':'Please add evidence.'}),content_type='application/json')
        self.assertEqual(r.status_code,200)
        n=Notification.objects.filter(profile=self.worker,kind='approval',title='Points request declined').latest('id')
        self.assertIn('Please add evidence.',n.body)
        self.assertIn('150 XP',n.body)
    def test_deleting_reward_notification_does_not_remove_scratch_assignment(self):
        reward = Reward.objects.create(programme=self.programme, name='Reward remains', description='', awards=[{'name':'Prize','type':'physical','quantity':1,'remaining':1}])
        assignment = RewardAssignment.objects.create(reward=reward, target_profile=self.player, assigned_by=self.worker_user)
        notification = Notification.objects.create(profile=self.player, title='New reward available', body='Reward remains is now available.', kind='reward', url='/rewards')
        self.login('v61-player')
        response = self.client.delete(f'/api/notifications/?id={notification.id}')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Notification.objects.filter(pk=notification.pk).exists())
        self.assertTrue(RewardAssignment.objects.filter(pk=assignment.pk, active=True).exists())
        rewards = self.client.get('/api/rewards/')
        self.assertEqual(rewards.status_code, 200)
        self.assertTrue(any(item['id'] == reward.id for item in rewards.json()['items']))

    def test_notification_clear_deletes_all(self):
        Notification.objects.create(profile=self.worker,title='One',body='One',kind='info')
        Notification.objects.create(profile=self.worker,title='Two',body='Two',kind='help')
        self.login('v61-worker')
        r=self.client.delete('/api/notifications/')
        self.assertEqual(r.status_code,200)
        self.assertEqual(Notification.objects.filter(profile=self.worker).count(),0)

class V65ReliabilityRegressionTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='V65',location='Edinburgh')
        self.worker_user=User.objects.create_user('v65-worker',password='YouthQuest123!')
        self.worker=Profile.objects.create(user=self.worker_user,role='worker',gamertag='Worker',programme=self.programme)
        self.youth_user=User.objects.create_user('v65-youth',password='YouthQuest123!')
        self.youth=Profile.objects.create(user=self.youth_user,role='youth',gamertag='Youth',programme=self.programme)
        self.youth2_user=User.objects.create_user('v65-youth2',password='YouthQuest123!')
        self.youth2=Profile.objects.create(user=self.youth2_user,role='youth',gamertag='Youth2',programme=self.programme)
        self.group=Group.objects.create(name='Quest Group',programme=self.programme);self.group.members.add(self.youth,self.youth2)
    def login(self):
        r=self.client.post('/api/auth/login/',data=json.dumps({'username':'v65-worker','password':'YouthQuest123!'}),content_type='application/json');self.assertEqual(r.status_code,200)
    def test_group_points_returns_exact_updated_count_and_notifications(self):
        self.login();r=self.client.post('/api/points/awards/',data=json.dumps({'groupId':self.group.id,'amount':25,'reason':'Team activity'}),content_type='application/json')
        self.assertEqual(r.status_code,200);data=r.json();self.assertEqual(data['updatedCount'],2);self.youth.refresh_from_db();self.youth2.refresh_from_db();self.assertEqual(self.youth.current_xp,25);self.assertEqual(self.youth2.current_xp,25);self.assertEqual(Notification.objects.filter(profile__in=[self.youth,self.youth2],kind='xp').count(),2)
    def test_group_scratch_assignment_fans_out_to_members(self):
        from core.models import Reward
        self.login();reward=Reward.objects.create(programme=self.programme,name='Pizza',description='Prize',active=True,start_at=timezone.now()-timedelta(minutes=1),end_at=timezone.now()+timedelta(days=1),awards=[{'name':'Pizza','type':'physical','quantity':1}])
        r=self.client.post('/api/staff/rewards/',data=json.dumps({'action':'assign','rewardId':reward.id,'targetType':'group','targetId':self.group.id}),content_type='application/json')
        self.assertEqual(r.status_code,201);self.assertEqual(r.json()['updatedCount'],2);self.assertEqual(RewardAssignment.objects.filter(reward=reward,target_profile__in=[self.youth,self.youth2],active=True).count(),2);self.assertEqual(Notification.objects.filter(profile__in=[self.youth,self.youth2],kind='reward').count(),2)
    def test_group_assigned_game_is_available_and_startable_by_every_member(self):
        game = Challenge.objects.create(
            programme=self.programme, kind='sequence', title='Memory trail', description='Remember the sequence',
            start_at=timezone.now()-timedelta(minutes=1), end_at=timezone.now()+timedelta(hours=1),
            retries_per_player=2, game_config={'difficulty': 4},
        )
        assignment = GameAssignment.objects.create(game=game, assigned_by=self.worker_user, target_group=self.group)
        self.client.post('/api/auth/login/', data=json.dumps({'username':'v65-youth2','password':'YouthQuest123!'}), content_type='application/json')
        listing = self.client.get('/api/challenges/')
        self.assertEqual(listing.status_code, 200)
        item = next(row for row in listing.json()['items'] if row['id'] == game.id)
        self.assertEqual(item['assignmentId'], assignment.id)
        started = self.client.post('/api/games/start/', data=json.dumps({'gameId':game.id, 'assignmentId':assignment.id}), content_type='application/json')
        self.assertEqual(started.status_code, 201)

    def test_renamed_scratch_card_can_be_reissued_after_a_previous_claim(self):
        reward = Reward.objects.create(
            programme=self.programme, name='Original card', description='Prize', active=True,
            start_at=timezone.now()-timedelta(minutes=1), end_at=timezone.now()+timedelta(days=1),
            awards=[{'name':'Prize','type':'physical','quantity':1,'remaining':1,'available':True,'weightage':1}],
        )
        self.login()
        first_assignment = self.client.post('/api/staff/rewards/', data=json.dumps({
            'action':'assign','rewardId':reward.id,'targetType':'youth','targetId':self.youth.id,
        }), content_type='application/json')
        self.assertEqual(first_assignment.status_code, 201)
        self.client.logout()
        self.client.post('/api/auth/login/', data=json.dumps({'username':'v65-youth','password':'YouthQuest123!'}), content_type='application/json')
        first_claim = self.client.post('/api/scratch/claim/', data=json.dumps({'rewardId':reward.id}), content_type='application/json')
        self.assertEqual(first_claim.status_code, 201)
        self.client.logout()
        self.login()
        updated = self.client.post('/api/staff/rewards/', data=json.dumps({
            'action':'update','rewardId':reward.id,'name':'Renamed card','description':'Updated prize',
            'awards':[{'name':'Prize','type':'physical','quantity':1,'remaining':1,'available':True,'weightage':1}],
        }), content_type='application/json')
        self.assertEqual(updated.status_code, 200)
        reassigned = self.client.post('/api/staff/rewards/', data=json.dumps({
            'action':'assign','rewardId':reward.id,'targetType':'youth','targetId':self.youth.id,
        }), content_type='application/json')
        self.assertEqual(reassigned.status_code, 201)
        self.client.logout()
        self.client.post('/api/auth/login/', data=json.dumps({'username':'v65-youth','password':'YouthQuest123!'}), content_type='application/json')
        available = self.client.get('/api/rewards/').json()['items']
        self.assertTrue(any(item['id'] == reward.id and item['name'] == 'Renamed card' for item in available))
        second_claim = self.client.post('/api/scratch/claim/', data=json.dumps({'rewardId':reward.id}), content_type='application/json')
        self.assertEqual(second_claim.status_code, 201)
        self.assertEqual(ScratchClaim.objects.filter(reward=reward, profile=self.youth).count(), 2)

    def test_legacy_group_reward_stock_is_restored_per_member(self):
        reward = Reward.objects.create(
            programme=self.programme, name='Legacy group card', description='', active=True,
            awards=[{'name':'Prize','type':'physical','quantity':1,'remaining':0,'available':True,'weightage':1}],
        )
        RewardAssignment.objects.create(reward=reward, target_group=self.group, assigned_by=self.worker_user)
        self.client.post('/api/auth/login/', data=json.dumps({'username':'v65-youth','password':'YouthQuest123!'}), content_type='application/json')
        first_available = self.client.get('/api/rewards/').json()['items']
        self.assertTrue(any(item['id'] == reward.id for item in first_available))
        self.assertEqual(self.client.post('/api/scratch/claim/', data=json.dumps({'rewardId':reward.id}), content_type='application/json').status_code, 201)
        self.client.logout()
        self.client.post('/api/auth/login/', data=json.dumps({'username':'v65-youth2','password':'YouthQuest123!'}), content_type='application/json')
        second_available = self.client.get('/api/rewards/').json()['items']
        self.assertTrue(any(item['id'] == reward.id for item in second_available))
        self.assertEqual(self.client.post('/api/scratch/claim/', data=json.dumps({'rewardId':reward.id}), content_type='application/json').status_code, 201)

    def test_group_scratch_card_stock_is_independent_for_each_player(self):
        reward = Reward.objects.create(
            programme=self.programme, name='One-per-player card', description='', active=True,
            start_at=timezone.now()-timedelta(minutes=1), end_at=timezone.now()+timedelta(days=1),
            awards=[{'name':'Prize','type':'physical','quantity':1,'remaining':1,'available':True,'weightage':1}],
        )
        self.login()
        assigned = self.client.post('/api/staff/rewards/', data=json.dumps({
            'action':'assign','rewardId':reward.id,'targetType':'group','targetId':self.group.id,
        }), content_type='application/json')
        self.assertEqual(assigned.status_code, 201)
        self.client.logout()
        self.client.post('/api/auth/login/', data=json.dumps({'username':'v65-youth','password':'YouthQuest123!'}), content_type='application/json')
        first = self.client.post('/api/scratch/claim/', data=json.dumps({'rewardId':reward.id}), content_type='application/json')
        self.assertEqual(first.status_code, 201)
        self.client.logout()
        self.client.post('/api/auth/login/', data=json.dumps({'username':'v65-youth2','password':'YouthQuest123!'}), content_type='application/json')
        available = self.client.get('/api/rewards/')
        self.assertEqual(available.status_code, 200)
        self.assertTrue(any(item['id'] == reward.id for item in available.json()['items']))
        second = self.client.post('/api/scratch/claim/', data=json.dumps({'rewardId':reward.id}), content_type='application/json')
        self.assertEqual(second.status_code, 201)
        self.assertEqual(ScratchClaim.objects.filter(reward=reward).count(), 2)

    def test_manual_map_access_code_grants_public_map(self):
        self.login();start=(timezone.now()+timedelta(minutes=15)).astimezone(timezone.get_current_timezone()).replace(second=0,microsecond=0).strftime('%Y-%m-%dT%H:%M');end=(timezone.now()+timedelta(hours=2)).astimezone(timezone.get_current_timezone()).replace(second=0,microsecond=0).strftime('%Y-%m-%dT%H:%M')
        r=self.client.post('/api/map-event/',data=json.dumps({'action':'private-link','accessCode':'QUEST26','hours':24}),content_type='application/json');self.assertEqual(r.status_code,200);self.assertEqual(r.json()['token'],'QUEST26')
        r=self.client.post('/api/map-event/',data=json.dumps({'title':'Quest','description':'D','locationName':'Centre','postcode':'EH1 1YZ','address':'Test address','lat':55.9533,'lng':-3.1883,'startAt':start,'endAt':end}),content_type='application/json');self.assertEqual(r.status_code,200)
        self.client.logout();r=self.client.get(f'/api/public/?instanceId={self.programme.id}&mapAccess=QUEST26');self.assertEqual(r.status_code,200);self.assertTrue(r.json()['mapAccessGranted']);self.assertIn('lat',r.json()['currentEvent'])

class V66AuthenticationAuthorisationTests(TestCase):
    """Regression tests for the public/private API boundary and role isolation."""
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='V66 Security', location='Edinburgh')
        self.admin_user = User.objects.create_user('v66-admin', password='YouthQuest123!')
        self.admin = Profile.objects.create(user=self.admin_user, role='admin', gamertag='Admin', programme=self.programme)
        self.worker_user = User.objects.create_user('v66-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)
        self.youth_user = User.objects.create_user('v66-youth', password='YouthQuest123!')
        self.youth = Profile.objects.create(user=self.youth_user, role='youth', gamertag='Youth', programme=self.programme)

    def login(self, username):
        response = self.client.post('/api/auth/login/', data=json.dumps({'username': username, 'password': 'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_privileged_mutations_reject_anonymous_users(self):
        cases = [
            ('/api/points/awards/', {'profileId': self.youth.id, 'amount': 10, 'reason': 'x'}),
            ('/api/points/penalty/', {'profileId': self.youth.id, 'amount': 1, 'reason': 'x'}),
            ('/api/attendance/session/', {}),
            ('/api/map-event/', {'title': 'x', 'lat': 55.95, 'lng': -3.18, 'startAt': 'NOW'}),
            ('/api/staff/accounts/', {'username': 'intruder'}),
            ('/api/staff/groups/members/', {'groupId': 1, 'memberIds': [self.youth.id]}),
            ('/api/staff/rewards/', {'action': 'delete', 'rewardId': 1}),
            ('/api/admin/config/', {'theme': 'neon'}),
        ]
        for path, payload in cases:
            response = self.client.post(path, data=json.dumps(payload), content_type='application/json')
            self.assertIn(response.status_code, (401, 403), path)

    def test_youth_cannot_use_staff_or_admin_mutations(self):
        self.login('v66-youth')
        cases = [
            ('/api/points/awards/', {'profileId': self.youth.id, 'amount': 10, 'reason': 'x'}),
            ('/api/points/penalty/', {'profileId': self.youth.id, 'amount': 1, 'reason': 'x'}),
            ('/api/attendance/session/', {}),
            ('/api/staff/accounts/', {'username': 'intruder'}),
            ('/api/staff/rewards/', {'action': 'delete', 'rewardId': 1}),
            ('/api/admin/config/', {'theme': 'neon'}),
        ]
        for path, payload in cases:
            response = self.client.post(path, data=json.dumps(payload), content_type='application/json')
            self.assertEqual(response.status_code, 403, path)

    def test_public_reaction_is_rate_limited_but_does_not_expose_private_data(self):
        for _ in range(30):
            self.assertEqual(self.client.post('/api/public/award/', data=json.dumps({'reaction': 'cheer'}), content_type='application/json').status_code, 200)
        self.assertEqual(self.client.post('/api/public/award/', data=json.dumps({'reaction': 'cheer'}), content_type='application/json').status_code, 429)

    def test_worker_cannot_delete_notification_sounds(self):
        self.login('v66-worker')
        response = self.client.delete('/api/notifications/sounds/', data=json.dumps({'id': 1}), content_type='application/json')
        self.assertEqual(response.status_code, 403)

class V67PointsAndAttendanceNotificationTests(TestCase):
    def setUp(self):
        self.client=Client(enforce_csrf_checks=False)
        self.programme=Programme.objects.create(name='V67 Notifications',location='Edinburgh',attendance_points=25,max_worker_points=100)
        self.wu=User.objects.create_user('v67-worker',password='YouthQuest123!')
        self.worker=Profile.objects.create(user=self.wu,role='worker',gamertag='Worker',programme=self.programme)
        self.yu=User.objects.create_user('v67-youth',password='YouthQuest123!')
        self.youth=Profile.objects.create(user=self.yu,role='youth',gamertag='Player',programme=self.programme)
        self.yu2=User.objects.create_user('v67-youth2',password='YouthQuest123!')
        self.youth2=Profile.objects.create(user=self.yu2,role='youth',gamertag='Player2',programme=self.programme)
        self.group=Group.objects.create(name='Team',programme=self.programme); self.group.members.add(self.youth,self.youth2)
    def login(self,username='v67-worker'):
        r=self.client.post('/api/auth/login/',data=json.dumps({'username':username,'password':'YouthQuest123!'}),content_type='application/json'); self.assertEqual(r.status_code,200)
    def test_group_award_and_removal_return_exact_member_count(self):
        self.login('v67-worker')
        r=self.client.post('/api/points/awards/',data=json.dumps({'groupId':self.group.id,'amount':10,'reason':'Team work'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertEqual(r.json()['updatedCount'],2)
        r=self.client.post('/api/points/penalty/',data=json.dumps({'groupId':self.group.id,'amount':5,'reason':'Correction'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertEqual(r.json()['updatedCount'],2)
        self.assertEqual(Notification.objects.filter(profile=self.youth,kind='xp').count(),1)
        self.assertEqual(Notification.objects.filter(profile=self.youth,kind='penalty').count(),1)
        self.assertEqual(Notification.objects.filter(profile=self.youth2,kind='xp').count(),1)
        self.assertEqual(Notification.objects.filter(profile=self.youth2,kind='penalty').count(),1)
    def test_attendance_creates_single_points_notification(self):
        self.login('v67-worker')
        token=self.client.post('/api/attendance/session/',data='{}',content_type='application/json').json()['token']
        self.client.logout(); self.login('v67-youth')
        r=self.client.post('/api/attendance/scan/',data=json.dumps({'token':token}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertEqual(r.json()['awarded'],25)
        notifications=list(Notification.objects.filter(profile=self.youth).order_by('id').values('kind','title','body'))
        self.assertEqual(len(notifications),1)
        self.assertEqual(notifications[0]['kind'],'attendance')
        self.assertEqual(notifications[0]['title'],'Attendance +25 XP')

    def test_group_actions_always_return_affected_count(self):
        self.login('v67-worker')
        r=self.client.post('/api/points/awards/',data=json.dumps({'groupId':self.group.id,'amount':5,'reason':'Group'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertEqual(r.json().get('status'),'bulk'); self.assertEqual(r.json().get('updatedCount'),2)
        r=self.client.post('/api/points/penalty/',data=json.dumps({'groupId':self.group.id,'amount':2,'reason':'Correction'}),content_type='application/json')
        self.assertEqual(r.status_code,200); self.assertEqual(r.json().get('status'),'bulk'); self.assertEqual(r.json().get('updatedCount'),2)

    def test_pending_popup_survives_logout_until_next_login(self):
        self.login();
        from core.services import create_notification
        create_notification(profile=self.youth,title='+10 XP',body='Offline award',kind='xp',url='/')
        self.client.post('/api/auth/logout/')
        r=self.client.get('/api/notifications/pending-popups/'); self.assertEqual(r.status_code,401)
        self.login()
        r=self.client.get('/api/notifications/pending-popups/'); self.assertEqual(r.status_code,200); ids=[x['id'] for x in r.json()['items']]; self.assertTrue(ids)
        r=self.client.post('/api/notifications/popup-delivered/',data=json.dumps({'ids':ids}),content_type='application/json'); self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['updated'],len(ids))
        self.assertEqual(self.client.get('/api/notifications/pending-popups/').json()['items'],[])
        self.assertEqual(self.client.get('/api/notifications/pending-popups/').json()['items'],[])


class PublicPointsQrTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Public Feedback', location='London', max_worker_points=50, public_enabled=True, active=True, status='active')
        youth_user = User.objects.create_user('public-youth', password='YouthQuest123!')
        self.youth = Profile.objects.create(user=youth_user, role='youth', gamertag='Nova', programme=self.programme)
        worker_user = User.objects.create_user('public-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=worker_user, role='worker', gamertag='Worker', programme=self.programme)
        self.raw_token = 'public-test-token-abcdefghijklmnopqrstuvwxyz-123456'
        PointsQrToken.objects.create(profile=self.youth, token_hash=__import__('hashlib').sha256(self.raw_token.encode()).hexdigest(), active=True)

    def login_worker(self):
        return self.client.post('/api/auth/login/', data=json.dumps({'username':'public-worker','password':'YouthQuest123!'}), content_type='application/json')

    def test_public_submission_requires_no_login_and_is_pending(self):
        r = self.client.post('/api/public/points-request/', data=json.dumps({'token':self.raw_token,'name':'Jo','organisation':'Org','comment':'Great work','rating':5}), content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(PublicPointRequest.objects.count(), 0)
        r = self.client.post('/api/public/points-request/', data=json.dumps({'token':self.raw_token,'name':'Jordan','email':'jordan@example.org','organisation':'A small organisation','comment':'Great work','rating':5}), content_type='application/json')
        self.assertEqual(r.status_code, 201)
        req = PublicPointRequest.objects.get()
        self.assertEqual(req.status, 'pending')
        self.assertEqual(req.email, 'jordan@example.org')
        self.assertEqual(self.youth.current_xp, 0)

    def test_public_rating_and_organisation_are_strictly_validated(self):
        too_many_words = ' '.join(['word'] * 51)
        r = self.client.post('/api/public/points-request/', data=json.dumps({'token':self.raw_token,'name':'Jordan','email':'jordan@example.org','organisation':too_many_words,'comment':'ok','rating':5}), content_type='application/json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/public/points-request/', data=json.dumps({'token':self.raw_token,'name':'Jordan','email':'jordan@example.org','organisation':'Org','comment':'ok','rating':'5 stars'}), content_type='application/json')
        self.assertEqual(r.status_code, 400)

    def test_public_submission_requires_a_valid_email_address(self):
        base = {'token': self.raw_token, 'name': 'Jordan', 'organisation': 'Org', 'comment': 'Good', 'rating': 5}
        missing = self.client.post('/api/public/points-request/', data=json.dumps(base), content_type='application/json')
        self.assertEqual(missing.status_code, 400)
        invalid = self.client.post('/api/public/points-request/', data=json.dumps({**base, 'email': 'not-an-email'}), content_type='application/json')
        self.assertEqual(invalid.status_code, 400)
        valid = self.client.post('/api/public/points-request/', data=json.dumps({**base, 'email': 'person@example.org'}), content_type='application/json')
        self.assertEqual(valid.status_code, 201)
        self.assertEqual(PublicPointRequest.objects.get().email, 'person@example.org')

    def test_worker_reviews_public_request_and_awards_public_points(self):
        self.client.post('/api/public/points-request/', data=json.dumps({'token':self.raw_token,'name':'Jordan','email':'jordan@example.org','organisation':'Org','comment':'Helpful and welcoming','rating':4}), content_type='application/json')
        submission_note = Notification.objects.filter(profile=self.worker, title='New public points feedback').latest('id')
        self.assertNotIn('jordan@example.org', submission_note.body)
        legacy_note = Notification.objects.create(
            profile=self.worker, title='New public points feedback',
            body='Jordan (jordan@example.org) rated Nova 4/5.',
            kind='approval', url='/worker/points',
        )
        self.assertEqual(self.login_worker().status_code, 200)
        listing = self.client.get('/api/points/public-requests/')
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()['items'][0]['email'], 'jordan@example.org')
        request_id = listing.json()['items'][0]['id']
        review = self.client.post('/api/points/public-requests/review/', data=json.dumps({'requestId':request_id,'decision':'approve','amount':25}), content_type='application/json')
        self.assertEqual(review.status_code, 200)
        self.youth.refresh_from_db()
        self.assertEqual(self.youth.current_xp, 25)
        self.assertTrue(XPTransaction.objects.filter(target=self.youth, source='public-points', amount=25).exists())
        reviewed_request = PublicPointRequest.objects.get(id=request_id)
        self.assertEqual(reviewed_request.status, 'approved')
        self.assertEqual(reviewed_request.email, '')
        legacy_note.refresh_from_db()
        self.assertEqual(legacy_note.body, 'Jordan rated Nova 4/5.')
        listing = self.client.get('/api/points/public-requests/')
        self.assertEqual(listing.json()['items'][0]['email'], '')

    def test_rejecting_public_request_clears_email(self):
        self.client.post('/api/public/points-request/', data=json.dumps({'token':self.raw_token,'name':'Jordan','email':'jordan@example.org','organisation':'Org','comment':'Spam','rating':1}), content_type='application/json')
        self.assertEqual(self.login_worker().status_code, 200)
        request_id = self.client.get('/api/points/public-requests/').json()['items'][0]['id']
        review = self.client.post('/api/points/public-requests/review/', data=json.dumps({'requestId':request_id,'decision':'reject'}), content_type='application/json')
        self.assertEqual(review.status_code, 200)
        rejected = PublicPointRequest.objects.get(id=request_id)
        self.assertEqual(rejected.status, 'rejected')
        self.assertEqual(rejected.email, '')
        self.youth.refresh_from_db()
        self.assertEqual(self.youth.current_xp, 0)

    def test_worker_cannot_exceed_worker_public_point_limit(self):
        self.client.post('/api/public/points-request/', data=json.dumps({'token':self.raw_token,'name':'Jordan','email':'jordan@example.org','organisation':'Org','comment':'Good','rating':3}), content_type='application/json')
        self.assertEqual(self.login_worker().status_code, 200)
        request_id = self.client.get('/api/points/public-requests/').json()['items'][0]['id']
        review = self.client.post('/api/points/public-requests/review/', data=json.dumps({'requestId':request_id,'decision':'approve','amount':51}), content_type='application/json')
        self.assertEqual(review.status_code, 400)
        self.youth.refresh_from_db()
        self.assertEqual(self.youth.current_xp, 0)

class PushNotificationHardeningTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Push Programme', location='L')
        self.a_user = User.objects.create_user('push-a', password='YouthQuest123!')
        self.a = Profile.objects.create(user=self.a_user, role='youth', gamertag='A', programme=self.programme)
        self.b_user = User.objects.create_user('push-b', password='YouthQuest123!')
        self.b = Profile.objects.create(user=self.b_user, role='youth', gamertag='B', programme=self.programme)

    def login(self, username):
        response = self.client.post('/api/auth/login/', data=json.dumps({'username':username,'password':'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_push_subscription_cannot_be_reassigned_between_accounts(self):
        self.login('push-a')
        payload={'subscription':{'endpoint':'https://push.example/subscription-a','keys':{'p256dh':'p256dh','auth':'auth'}}}
        self.assertEqual(self.client.post('/api/notifications/push/', data=json.dumps(payload), content_type='application/json').status_code, 200)
        self.client.post('/api/auth/logout/', data='{}', content_type='application/json')
        self.login('push-b')
        self.assertEqual(self.client.post('/api/notifications/push/', data=json.dumps(payload), content_type='application/json').status_code, 409)
        self.assertEqual(PushSubscription.objects.get(endpoint=payload['subscription']['endpoint']).profile_id, self.a.id)

    def test_push_subscription_enables_notification_master_preference(self):
        self.login('push-a')
        self.a.notifications_opt_in=False
        self.a.save(update_fields=['notifications_opt_in'])
        payload={'subscription':{'endpoint':'https://push.example/subscription-b','keys':{'p256dh':'p256dh','auth':'auth'}}}
        response=self.client.post('/api/notifications/push/',data=json.dumps(payload),content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.a.refresh_from_db()
        self.assertTrue(self.a.notifications_opt_in)
        self.assertTrue(self.a.push_notifications_opt_in)


class LoginAndQrRewardTests(TestCase):
    def setUp(self):
        self.programme = Programme.objects.create(
            name='Rewards', location='Glasgow', attendance_points=100,
            streak_rules=[{'days': 2, 'multiplier': 1.2}, {'days': 3, 'multiplier': 1.5}],
            login_reward_config={
                'enabled': True, 'daily_xp': 10, 'timezone': 'Europe/London',
                'milestones': [{'days': 2, 'bonus_xp': 20}, {'days': 3, 'bonus_xp': 30}],
            },
        )
        self.youth_user = User.objects.create_user('reward-youth', password='YouthQuest123!')
        self.youth = Profile.objects.create(user=self.youth_user, role='youth', gamertag='Comet', programme=self.programme)
        self.worker_user = User.objects.create_user('reward-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)
        self.client = Client(enforce_csrf_checks=False)

    def _login(self, username):
        response = self.client.post('/api/auth/login/', data=json.dumps({
            'username': username, 'password': 'YouthQuest123!',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_successful_login_awards_once_and_refresh_does_not_award(self):
        login_payload = json.dumps({'username': 'reward-youth', 'password': 'YouthQuest123!'})
        first = self.client.post('/api/auth/login/', data=login_payload, content_type='application/json')
        self.assertEqual(first.status_code, 200)
        self.youth.refresh_from_db()
        self.assertEqual(self.youth.current_xp, 10)
        self.client.post('/api/auth/refresh/', data=json.dumps({}), content_type='application/json')
        self.client.post('/api/auth/login/', data=login_payload, content_type='application/json')
        self.youth.refresh_from_db()
        self.assertEqual(self.youth.current_xp, 10)
        self.assertEqual(DailyLogin.objects.filter(profile=self.youth).count(), 1)
        self.assertEqual(XPTransaction.objects.filter(target=self.youth, source='daily_login').count(), 1)

    def test_login_rewards_are_idempotent_and_milestones_award_once(self):
        from unittest.mock import patch
        from datetime import datetime
        from django.utils.timezone import make_aware
        from core.services import process_daily_login_reward

        for day in (17, 18, 19):
            moment = make_aware(datetime(2026, 11, day, 12, 0))
            with patch('core.services.timezone.now', return_value=moment):
                result = process_daily_login_reward(self.youth)
                if day == 19:
                    duplicate = process_daily_login_reward(self.youth)
        self.youth.refresh_from_db()
        self.assertEqual(self.youth.current_xp, 80)
        self.assertEqual(XPTransaction.objects.filter(target=self.youth, source='daily_login').count(), 3)
        self.assertEqual(XPTransaction.objects.filter(target=self.youth, source='login_streak').count(), 2)
        self.assertFalse(duplicate['awarded'])
        self.assertEqual(result['streak'], 3)

    def test_qr_checkins_apply_onsite_multipliers_once_per_local_day(self):
        from unittest.mock import patch
        from datetime import datetime
        from zoneinfo import ZoneInfo

        attendance_results = []
        first_moment = datetime(2026, 11, 17, 12, 0, tzinfo=ZoneInfo('Europe/London'))
        with patch('core.services.timezone.now', return_value=first_moment):
            self._login('reward-youth')
        for day in (17, 18, 19):
            moment = datetime(2026, 11, day, 12, 0, tzinfo=ZoneInfo('Europe/London'))
            token = f'reward-qr-{day}'
            AttendanceSession.objects.create(
                programme=self.programme, created_by=self.worker_user, token=token,
                expires_at=moment + timedelta(minutes=5),
            )
            with patch('api.attendance.timezone.now', return_value=moment), patch('core.services.timezone.now', return_value=moment):
                scan = self.client.post('/api/attendance/scan/', data=json.dumps({'token': token}), content_type='application/json')
                self.assertEqual(scan.status_code, 200)
                attendance_results.append(scan.json())

        self.assertEqual([row['awarded'] for row in attendance_results], [100, 120, 150])
        self.assertEqual([row['streak'] for row in attendance_results], [1, 2, 3])
        self.assertEqual([row['multiplier'] for row in attendance_results], [1.0, 1.2, 1.5])
        self.assertEqual(XPTransaction.objects.filter(target=self.youth, source='attendance').count(), 3)

    def test_second_qr_scan_same_day_does_not_award_again(self):
        self._login('reward-youth')
        first_session = AttendanceSession.objects.create(
            programme=self.programme, created_by=self.worker_user, token='same-day-first',
            expires_at=timezone.now()+timedelta(minutes=5),
        )
        second_session = AttendanceSession.objects.create(
            programme=self.programme, created_by=self.worker_user, token='same-day-second',
            expires_at=timezone.now()+timedelta(minutes=5),
        )
        first = self.client.post('/api/attendance/scan/', data=json.dumps({'token': first_session.token}), content_type='application/json')
        self.assertEqual(first.status_code, 200)
        second = self.client.post('/api/attendance/scan/', data=json.dumps({'token': second_session.token}), content_type='application/json')
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()['alreadyRewardedToday'])
        self.assertEqual(second.json()['awarded'], 0)
        self.assertEqual(XPTransaction.objects.filter(target=self.youth, source='attendance').count(), 1)

    def test_inactive_account_membership_is_retained_and_can_be_counted(self):
        group = Group.objects.create(name='Inactive-aware group', programme=self.programme)
        group.members.add(self.youth)
        self._login('reward-worker')
        disabled = self.client.post('/api/staff/accounts/', data=json.dumps({
            'action': 'set_access', 'userId': self.youth_user.id, 'active': False,
        }), content_type='application/json')
        self.assertEqual(disabled.status_code, 200)
        membership = GroupMembership.objects.get(group=group, profile=self.youth)
        self.assertEqual(membership.status, 'inactive')
        updated = self.client.post('/api/staff/groups/members/', data=json.dumps({
            'groupId': group.id, 'memberIds': [self.youth.id], 'includeInactiveMembers': True,
        }), content_type='application/json')
        self.assertEqual(updated.status_code, 200)
        group.refresh_from_db()
        self.assertTrue(group.include_inactive_members)
        self.assertEqual(group.members.filter(pk=self.youth.id).count(), 1)
        enabled = self.client.post('/api/staff/accounts/', data=json.dumps({
            'action': 'set_access', 'userId': self.youth_user.id, 'active': True,
        }), content_type='application/json')
        self.assertEqual(enabled.status_code, 200)
        membership.refresh_from_db()
        self.assertEqual(membership.status, 'active')

    def test_map_event_has_no_separate_attendance_reward_configuration(self):
        event = MapEvent.objects.create(
            programme=self.programme, title='Scheduled activity',
            start_at=timezone.now()+timedelta(days=2),
            end_at=timezone.now()+timedelta(days=2, hours=2),
        )
        self.assertFalse(hasattr(event, 'attendance_enabled'))
        self.assertFalse(hasattr(event, 'attendance_base_xp'))
        self.assertEqual(EventCheckIn.objects.filter(event=event).count(), 0)

    def test_group_xp_stays_with_group_when_member_leaves(self):
        from core.services import award_xp
        first = Group.objects.create(name='First group', programme=self.programme)
        second = Group.objects.create(name='Second group', programme=self.programme)
        first.members.add(self.youth)
        award_xp(target=self.youth, actor=self.worker_user, amount=100, source='test', reason='Before transfer')
        first.members.remove(self.youth)
        second.members.add(self.youth)
        award_xp(target=self.youth, actor=self.worker_user, amount=50, source='test', reason='After transfer')
        first.refresh_from_db(); second.refresh_from_db()
        self.assertEqual(first.xp, 100)
        self.assertEqual(second.xp, 50)
        self.assertEqual(sum(GroupXPContribution.objects.filter(group=first).values_list('amount', flat=True)), 100)
        self.assertEqual(sum(GroupXPContribution.objects.filter(group=second).values_list('amount', flat=True)), 50)
        self.assertEqual(GroupMembership.objects.get(group=first, profile=self.youth).status, 'transferred')
        self.assertEqual(GroupMembership.objects.get(group=second, profile=self.youth).status, 'active')

    def test_group_leaderboards_expose_weekly_monthly_and_overall_periods(self):
        from core.services import award_xp
        self.programme.group_scoring_config = {'minimum_group_size': 1, 'ranking_periods': ['weekly', 'monthly', 'overall']}
        self.programme.save(update_fields=['group_scoring_config'])
        group = Group.objects.create(name='Comets', programme=self.programme)
        group.members.add(self.youth)
        award_xp(target=self.youth, actor=self.worker_user, amount=75, source='test', reason='Leaderboard XP')
        response = self.client.get('/api/public/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()['groupLeaderboards'].keys()), {'weekly', 'monthly', 'overall'})
        overall = response.json()['groupLeaderboards']['overall'][0]
        self.assertEqual(overall['name'], 'Comets')
        self.assertEqual(overall['xp'], 75)
        self.assertEqual(overall['rank'], 1)



class AttendanceConcurrentSessionTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Concurrent attendance', location='L')
        self.worker_one_user = User.objects.create_user('qr-worker-one', password='YouthQuest123!')
        self.worker_one = Profile.objects.create(user=self.worker_one_user, role='worker', gamertag='Worker One', programme=self.programme)
        self.worker_two_user = User.objects.create_user('qr-worker-two', password='YouthQuest123!')
        self.worker_two = Profile.objects.create(user=self.worker_two_user, role='worker', gamertag='Worker Two', programme=self.programme)
        self.youth_user = User.objects.create_user('qr-youth', password='YouthQuest123!')
        self.youth = Profile.objects.create(user=self.youth_user, role='youth', gamertag='Player', programme=self.programme)

    def login(self, username):
        response = self.client.post('/api/auth/login/', data=json.dumps({'username': username, 'password': 'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_separate_tabs_do_not_invalidate_each_others_qr(self):
        self.login('qr-worker-one')
        first = self.client.post('/api/attendance/session/', data='{}', content_type='application/json').json()['token']
        second = self.client.post('/api/attendance/session/', data='{}', content_type='application/json').json()['token']
        self.assertTrue(AttendanceSession.objects.get(token=first).active)
        self.assertTrue(AttendanceSession.objects.get(token=second).active)

    def test_qr_from_another_programme_reports_assignment_problem_not_expiry(self):
        self.login('qr-worker-one')
        token = self.client.post('/api/attendance/session/', data='{}', content_type='application/json').json()['token']
        other = Programme.objects.create(name='Other programme', location='Elsewhere')
        other_user = User.objects.create_user('qr-other-youth', password='YouthQuest123!')
        Profile.objects.create(user=other_user, role='youth', gamertag='Other Player', programme=other)
        self.client.logout()
        self.login('qr-other-youth')
        response = self.client.post('/api/attendance/scan/', data=json.dumps({'token': token}), content_type='application/json')
        self.assertEqual(response.status_code, 403)
        self.assertIn('different programme', response.json()['detail'])

    def test_two_workers_can_run_independent_attendance_qrs(self):
        self.login('qr-worker-one')
        first = self.client.post('/api/attendance/session/', data='{}', content_type='application/json').json()['token']
        first_session = AttendanceSession.objects.get(token=first)
        self.client.logout()
        self.login('qr-worker-two')
        second = self.client.post('/api/attendance/session/', data='{}', content_type='application/json').json()['token']
        second_session = AttendanceSession.objects.get(token=second)
        self.assertNotEqual(first, second)
        self.assertTrue(first_session.__class__.objects.get(pk=first_session.pk).active)
        self.assertTrue(second_session.active)
        self.assertGreater((second_session.expires_at - timezone.now()).total_seconds(), 55 * 60)

        self.client.logout()
        self.login('qr-youth')
        first_scan = self.client.post('/api/attendance/scan/', data=json.dumps({'token': first}), content_type='application/json')
        second_scan = self.client.post('/api/attendance/scan/', data=json.dumps({'token': second}), content_type='application/json')
        self.assertEqual(first_scan.status_code, 200)
        self.assertEqual(second_scan.status_code, 200)
        self.assertTrue(second_scan.json()['alreadyRewardedToday'])


class ScratchCardConfigurationTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Scratch cards', location='L')
        self.worker_user = User.objects.create_user('scratch-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)

    def test_xp_only_award_needs_no_prize_label_and_can_never_expire(self):
        login = self.client.post('/api/auth/login/', data=json.dumps({'username': 'scratch-worker', 'password': 'YouthQuest123!'}), content_type='application/json')
        self.assertEqual(login.status_code, 200)
        response = self.client.post('/api/staff/rewards/', data=json.dumps({
            'name': 'Always available XP',
            'description': 'A simple XP scratch card',
            'startAt': 'NOW',
            'noExpiry': True,
            'endAt': None,
            'awards': [{'name': '', 'type': 'xp', 'value': '25', 'quantity': 5, 'weightage': 1}],
        }), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.json())
        reward = Reward.objects.get(pk=response.json()['id'])
        self.assertIsNone(reward.end_at)
        self.assertEqual(reward.awards[0]['name'], 'XP points')
        self.assertEqual(reward.awards[0]['xp'], 25)


class ProgrammeScopedFoundationTests(TestCase):
    def setUp(self):
        self.programme_a = Programme.objects.create(name='Scope A', location='A')
        self.programme_b = Programme.objects.create(name='Scope B', location='B')
        self.user = User.objects.create_user('scope-youth', password='YouthQuest123!')
        self.profile = Profile.objects.create(
            user=self.user, role='youth', gamertag='Scope Youth', programme=self.programme_a,
            current_xp=120, lifetime_xp=150, level=1, streak=3,
        )
        ProgrammeMembership.objects.create(user=self.user, programme=self.programme_a)
        ProgrammeMembership.objects.create(user=self.user, programme=self.programme_b)

    def test_archived_membership_is_not_authorised_by_legacy_profile_programme(self):
        from api.common import user_can_access_programme, active_programme_for
        membership = ProgrammeMembership.objects.get(user=self.user, programme=self.programme_a)
        membership.status = 'archived'
        membership.archived_at = timezone.now()
        membership.save(update_fields=['status', 'archived_at', 'updated_at'])
        self.assertFalse(user_can_access_programme(self.user, self.programme_a))
        self.assertEqual(active_programme_for(self.profile).id, self.programme_b.id)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.programme_id, self.programme_b.id)

    def test_programme_progress_is_unique_and_isolated(self):
        from core.services import programme_progress_for
        progress_a = programme_progress_for(self.profile, self.programme_a)
        progress_b = programme_progress_for(self.profile, self.programme_b)
        self.assertEqual(progress_a.current_xp, 120)
        self.assertEqual(progress_a.lifetime_xp, 150)
        self.assertEqual(progress_a.streak, 3)
        self.assertEqual(progress_b.current_xp, 0)
        self.assertEqual(progress_b.lifetime_xp, 0)
        self.assertEqual(progress_b.streak, 0)
        self.assertNotEqual(progress_a.current_xp, progress_b.current_xp)
        self.assertEqual(ProgrammeMemberProgress.objects.filter(profile=self.profile).count(), 2)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ProgrammeMemberProgress.objects.create(profile=self.profile, programme=self.programme_a)

    def test_attendance_and_daily_login_uniqueness_are_programme_scoped(self):
        session_a = AttendanceSession.objects.create(
            programme=self.programme_a, created_by=self.user,
            token='scope-attendance-a', expires_at=timezone.now() + timedelta(minutes=10),
        )
        session_b = AttendanceSession.objects.create(
            programme=self.programme_b, created_by=self.user,
            token='scope-attendance-b', expires_at=timezone.now() + timedelta(minutes=10),
        )
        today = timezone.localdate()
        Attendance.objects.create(session=session_a, participant=self.profile, programme=self.programme_a, attendance_date=today)
        Attendance.objects.create(session=session_b, participant=self.profile, programme=self.programme_b, attendance_date=today)
        DailyLogin.objects.create(profile=self.profile, programme=self.programme_a, local_date=today)
        DailyLogin.objects.create(profile=self.profile, programme=self.programme_b, local_date=today)
        self.assertEqual(Attendance.objects.filter(participant=self.profile, attendance_date=today).count(), 2)
        self.assertEqual(DailyLogin.objects.filter(profile=self.profile, local_date=today).count(), 2)

    def test_award_xp_isolated_per_programme(self):
        from core.services import award_xp, programme_progress_for
        award_xp(target=self.profile, actor=self.user, amount=40, source='test-a', reason='Programme A', programme=self.programme_a, notify=False)
        award_xp(target=self.profile, actor=self.user, amount=25, source='test-b', reason='Programme B', programme=self.programme_b, notify=False)
        progress_a = programme_progress_for(self.profile, self.programme_a)
        progress_b = programme_progress_for(self.profile, self.programme_b)
        self.assertEqual(progress_a.current_xp, 160)
        self.assertEqual(progress_a.lifetime_xp, 190)
        self.assertEqual(progress_b.current_xp, 25)
        self.assertEqual(progress_b.lifetime_xp, 25)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.current_xp, 160)
        self.assertEqual(list(XPTransaction.objects.filter(target=self.profile).order_by('programme_id').values_list('programme_id', 'amount')), [(self.programme_a.id, 40), (self.programme_b.id, 25)])

    def test_milestone_badges_are_scoped_to_the_programme_that_awarded_them(self):
        from core.services import award_xp
        self.programme_a.milestones = [{'tier': 'Bronze', 'xp': 100}]
        self.programme_a.save(update_fields=['milestones'])
        self.programme_b.milestones = [{'tier': 'Silver', 'xp': 100}]
        self.programme_b.save(update_fields=['milestones'])
        award_xp(target=self.profile, actor=self.user, amount=100, source='test-a', reason='Programme A milestone', programme=self.programme_a, notify=False)
        badge_a = Badge.objects.get(name=f'{self.programme_a.id}:Bronze')
        self.assertEqual(badge_a.programme_id, self.programme_a.id)
        self.assertFalse(ProfileBadge.objects.filter(profile=self.profile, badge__programme=self.programme_b).exists())
        award_xp(target=self.profile, actor=self.user, amount=100, source='test-b', reason='Programme B milestone', programme=self.programme_b, notify=False)
        badge_b = Badge.objects.get(name=f'{self.programme_b.id}:Silver')
        self.assertEqual(badge_b.programme_id, self.programme_b.id)
        self.assertEqual(set(ProfileBadge.objects.filter(profile=self.profile).values_list('badge__programme_id', flat=True)), {self.programme_a.id, self.programme_b.id})

    def test_worker_can_switch_only_between_assigned_programmes(self):
        from django.test import Client
        worker_user = User.objects.create_user('scope-worker', password='YouthQuest123!')
        worker = Profile.objects.create(user=worker_user, role='worker', gamertag='Worker', programme=self.programme_a)
        ProgrammeMembership.objects.create(user=worker_user, programme=self.programme_a)
        ProgrammeMembership.objects.create(user=worker_user, programme=self.programme_b)
        self.client.force_login(worker_user)
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'switch','programmeId':self.programme_b.id}), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.json())
        worker.refresh_from_db()
        self.assertEqual(worker.programme_id, self.programme_b.id)
        unassigned = Programme.objects.create(name='Scope C', location='C')
        response = self.client.post('/api/admin/instances/', data=json.dumps({'action':'switch','programmeId':unassigned.id}), content_type='application/json')
        self.assertEqual(response.status_code, 403)

    def test_reassignment_requires_confirmation_and_deletes_all_points(self):
        from core.services import award_xp
        admin_user = User.objects.create_user('scope-admin', password='YouthQuest123!')
        admin_profile = Profile.objects.create(user=admin_user, role='admin', gamertag='Admin', programme=self.programme_b)
        ProgrammeMembership.objects.create(user=admin_user, programme=self.programme_b)
        award_xp(target=self.profile, actor=admin_user, amount=60, source='test-a', reason='Source points', programme=self.programme_a, notify=False)
        award_xp(target=self.profile, actor=admin_user, amount=30, source='test-b', reason='Other programme points', programme=self.programme_b, notify=False)
        session = AttendanceSession.objects.create(programme=self.programme_a, created_by=admin_user, token='scope-retained-attendance', expires_at=timezone.now())
        Attendance.objects.create(session=session, participant=self.profile, programme=self.programme_a, attendance_date=timezone.localdate())
        self.client.force_login(admin_user)
        url='/api/staff/accounts/'
        response=self.client.post(url,data=json.dumps({'action':'reassign_programme','userId':self.user.id,'programmeId':self.programme_b.id}),content_type='application/json')
        self.assertEqual(response.status_code,400)
        response=self.client.post(url,data=json.dumps({'action':'reassign_programme','userId':self.user.id,'programmeId':self.programme_b.id,'confirmResetPoints':True}),content_type='application/json')
        self.assertEqual(response.status_code,200,response.json())
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.programme_id,self.programme_b.id)
        self.assertEqual(self.profile.current_xp,0)
        self.assertFalse(XPTransaction.objects.filter(target=self.profile).exists())
        self.assertEqual(ProgrammeMemberProgress.objects.get(profile=self.profile,programme=self.programme_b).current_xp,0)
        self.assertTrue(Attendance.objects.filter(participant=self.profile,programme=self.programme_a).exists())
        old_membership=ProgrammeMembership.objects.get(user=self.user,programme=self.programme_a)
        self.assertEqual(old_membership.status,'archived')
        self.assertEqual(ProgrammeMembership.objects.get(user=self.user,programme=self.programme_b).status,'active')

    def test_worker_history_returns_all_programme_records_read_only(self):
        from core.services import award_xp
        worker_user=User.objects.create_user('history-worker',password='YouthQuest123!')
        Profile.objects.create(user=worker_user,role='worker',gamertag='History Worker',programme=self.programme_a)
        ProgrammeMembership.objects.create(user=worker_user,programme=self.programme_a)
        ProgrammeMembership.objects.create(user=worker_user,programme=self.programme_b)
        for programme, token in ((self.programme_a,'history-a'),(self.programme_b,'history-b')):
            session=AttendanceSession.objects.create(programme=programme,created_by=worker_user,token=token,expires_at=timezone.now())
            Attendance.objects.create(session=session,participant=self.profile,programme=programme,attendance_date=timezone.localdate())
            award_xp(target=self.profile,actor=worker_user,amount=10,source='history-test',reason=programme.name,programme=programme,notify=False)
        self.client.force_login(worker_user)
        response=self.client.get(f'/api/worker/participant-history/?profileId={self.profile.id}')
        self.assertEqual(response.status_code,200,response.json())
        rows={item['programmeId']:item for item in response.json()['programmes']}
        self.assertEqual(set(rows),{self.programme_a.id,self.programme_b.id})
        self.assertEqual(len(rows[self.programme_a.id]['attendance']),1)
        self.assertEqual(len(rows[self.programme_b.id]['attendance']),1)
        self.assertEqual(len(rows[self.programme_a.id]['points']),1)
        self.assertEqual(len(rows[self.programme_b.id]['points']),1)

    def test_admin_can_create_multi_programme_youth_account(self):
        admin_user = User.objects.create_user('multi-admin', password='YouthQuest123!')
        Profile.objects.create(user=admin_user, role='admin', gamertag='Admin', programme=self.programme_a)
        ProgrammeMembership.objects.create(user=admin_user, programme=self.programme_a)
        self.client.force_login(admin_user)
        response = self.client.post('/api/staff/accounts/', data=json.dumps({
            'username':'multi-player','password':'YouthQuest123!','gamertag':'Multi Player',
            'role':'youth','avatar':'orbit','programmeIds':[self.programme_a.id,self.programme_b.id],
        }), content_type='application/json')
        self.assertEqual(response.status_code,201,response.json())
        created = User.objects.get(username='multi-player')
        self.assertEqual(set(ProgrammeMembership.objects.filter(user=created,status='active').values_list('programme_id',flat=True)),{self.programme_a.id,self.programme_b.id})

    def test_admin_can_archive_and_restore_programme_membership(self):
        admin_user = User.objects.create_user('membership-admin', password='YouthQuest123!')
        Profile.objects.create(user=admin_user, role='admin', gamertag='Membership Admin', programme=self.programme_b)
        ProgrammeMembership.objects.create(user=admin_user, programme=self.programme_b)
        self.client.force_login(admin_user)
        response = self.client.post('/api/staff/accounts/', data=json.dumps({
            'action':'set_memberships','userId':self.user.id,'programmeIds':[self.programme_b.id],
        }), content_type='application/json')
        self.assertEqual(response.status_code,200,response.json())
        self.assertEqual(ProgrammeMembership.objects.get(user=self.user,programme=self.programme_a).status,'archived')
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.programme_id,self.programme_b.id)
        response = self.client.post('/api/staff/accounts/', data=json.dumps({
            'action':'restore_membership','userId':self.user.id,'programmeId':self.programme_a.id,
        }), content_type='application/json')
        self.assertEqual(response.status_code,200,response.json())
        self.assertEqual(ProgrammeMembership.objects.get(user=self.user,programme=self.programme_a).status,'active')


class ReliabilityReleaseOneTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Reliability programme', location='L')
        self.other_programme = Programme.objects.create(name='Other reliability programme', location='L')
        self.worker_user = User.objects.create_user('release-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme)
        self.admin_user = User.objects.create_user('release-admin', password='YouthQuest123!', is_staff=True)
        self.admin = Profile.objects.create(user=self.admin_user, role='admin', gamertag='Admin', programme=self.programme)

    def login(self, username='release-worker'):
        response = self.client.post('/api/auth/login/', data=json.dumps({
            'username': username, 'password': 'YouthQuest123!',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)

    def test_worker_group_list_is_scoped_to_selected_programme(self):
        local_group = Group.objects.create(name='Local group', programme=self.programme)
        foreign_group = Group.objects.create(name='Private other group', programme=self.other_programme)
        self.login()
        response = self.client.get('/api/staff/groups/')
        self.assertEqual(response.status_code, 200)
        returned_ids = {item['id'] for item in response.json()['items']}
        self.assertIn(local_group.id, returned_ids)
        self.assertNotIn(foreign_group.id, returned_ids)
        participants = self.client.get('/api/worker/participants/')
        self.assertEqual(participants.status_code, 200, participants.content)
        participant_group_ids = {item['id'] for item in participants.json()['groups']}
        self.assertIn(local_group.id, participant_group_ids)
        self.assertNotIn(foreign_group.id, participant_group_ids)

    def test_worker_can_rename_group_only_in_selected_programme(self):
        local_group = Group.objects.create(name='Before', programme=self.programme)
        foreign_group = Group.objects.create(name='Foreign before', programme=self.other_programme)
        self.login()
        allowed = self.client.post('/api/staff/groups/', data=json.dumps({
            'action': 'rename', 'groupId': local_group.id, 'name': 'After',
        }), content_type='application/json')
        self.assertEqual(allowed.status_code, 200, allowed.content)
        local_group.refresh_from_db()
        self.assertEqual(local_group.name, 'After')
        self.assertTrue(AuditLog.objects.filter(action='group_renamed', target=str(local_group.id)).exists())
        denied = self.client.post('/api/staff/groups/', data=json.dumps({
            'action': 'rename', 'groupId': foreign_group.id, 'name': 'Should not change',
        }), content_type='application/json')
        self.assertEqual(denied.status_code, 404)
        foreign_group.refresh_from_db()
        self.assertEqual(foreign_group.name, 'Foreign before')
        self.client.logout()
        self.login('release-admin')
        admin_allowed = self.client.post('/api/staff/groups/', data=json.dumps({
            'action': 'rename', 'groupId': foreign_group.id, 'name': 'Admin renamed this',
        }), content_type='application/json')
        self.assertEqual(admin_allowed.status_code, 200, admin_allowed.content)
        foreign_group.refresh_from_db()
        self.assertEqual(foreign_group.name, 'Admin renamed this')

    def test_account_creation_writes_profile_membership_and_audit_atomically(self):
        self.login()
        response = self.client.post('/api/staff/accounts/', data=json.dumps({
            'username': 'new-youth-release', 'password': 'StrongYouthPass123!',
            'gamertag': 'New Explorer', 'role': 'youth',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        created = User.objects.get(username='new-youth-release')
        self.assertEqual(created.profile.gamertag, 'New Explorer')
        self.assertTrue(ProgrammeMembership.objects.filter(user=created, programme=self.programme, status='active').exists())
        self.assertTrue(AuditLog.objects.filter(action='account_created', target=str(created.id)).exists())

    def test_account_creation_rejects_username_longer_than_database_limit(self):
        self.login()
        response = self.client.post('/api/staff/accounts/', data=json.dumps({
            'username': 'u' * 151, 'password': 'StrongYouthPass123!',
            'gamertag': 'Too Long', 'role': 'youth',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 400)


class AttendanceAndScoringReleaseRegressionTests(TestCase):
    def setUp(self):
        self.programme = Programme.objects.create(
            name='Release checks', location='London',
            attendance_config={'default_days': [0, 2, 4]},
        )
        self.worker_user = User.objects.create_user('release-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(user=self.worker_user, role='worker', gamertag='Coach', programme=self.programme)
        self.player_user = User.objects.create_user('release-player', password='YouthQuest123!')
        self.player = Profile.objects.create(user=self.player_user, role='youth', gamertag='Player', programme=self.programme)
        self.client = Client(enforce_csrf_checks=False)

    def login(self, username='release-player'):
        response = self.client.post('/api/auth/login/', data=json.dumps({
            'username': username, 'password': 'YouthQuest123!',
        }), content_type='application/json')
        self.assertEqual(response.status_code, 200)

    def test_attendance_streak_handles_legacy_group_membership_without_joined_at(self):
        from core.services import scheduled_attendance_streak
        from datetime import date, datetime, time
        from django.utils.timezone import make_aware
        group = Group.objects.create(name='Legacy group', programme=self.programme, attendance_days=[0, 2, 4])
        group.members.add(self.player)
        # Simulate a legacy M2M-only membership with no history row.
        GroupMembership.objects.filter(group=group, profile=self.player).delete()
        friday = date(2026, 12, 11)
        for day in (date(2026, 12, 7), date(2026, 12, 9), friday):
            session = AttendanceSession.objects.create(
                programme=self.programme, created_by=self.worker_user,
                token=f'attendance-{day.isoformat()}',
                expires_at=make_aware(datetime.combine(day, time(23, 59))),
            )
            Attendance.objects.create(
                session=session, participant=self.player, programme=self.programme,
                attendance_date=day,
            )
        moment = make_aware(datetime.combine(date(2026, 12, 12), time(12, 0)))
        self.assertEqual(scheduled_attendance_streak(self.player, self.programme, moment), 3)

    def _start_reaction(self, game, assignment):
        start = self.client.post('/api/games/start/', data=json.dumps({
            'gameId': game.id, 'assignmentId': assignment.id,
        }), content_type='application/json')
        self.assertEqual(start.status_code, 201, start.content)
        return start.json()['attemptId']

    def test_started_attempt_resumes_even_after_thirty_minutes_and_on_last_slot(self):
        from datetime import timedelta
        game = Challenge.objects.create(
            programme=self.programme, kind='reaction', title='Resume reaction',
            description='One round', retries_per_player=1,
            game_config={'scoring': [{'maxMs': 5000, 'xp': 10}]},
        )
        assignment = GameAssignment.objects.create(
            game=game, assigned_by=self.worker_user, target_profile=self.player,
        )
        self.login()
        first = self.client.post('/api/games/start/', data=json.dumps({
            'gameId': game.id, 'assignmentId': assignment.id,
        }), content_type='application/json')
        self.assertEqual(first.status_code, 201, first.content)
        attempt_id = first.json()['attemptId']
        GameAttempt.objects.filter(pk=attempt_id).update(
            started_at=timezone.now() - timedelta(hours=2),
        )
        resumed = self.client.post('/api/games/start/', data=json.dumps({
            'gameId': game.id, 'assignmentId': assignment.id,
        }), content_type='application/json')
        self.assertEqual(resumed.status_code, 200, resumed.content)
        self.assertTrue(resumed.json()['resumed'])
        self.assertEqual(resumed.json()['attemptId'], attempt_id)
        self.assertEqual(GameAttempt.objects.filter(assignment=assignment).count(), 1)

    def _submit_reaction(self, attempt_id, milliseconds):
        import time
        time.sleep(0.06)
        return self.client.post('/api/games/submit/', data=json.dumps({
            'attemptId': attempt_id,
            'result': {'milliseconds': milliseconds},
            'durationMs': 50,
        }), content_type='application/json')

    def test_best_of_three_reaction_game_awards_only_best_attempt_once(self):
        game = Challenge.objects.create(
            programme=self.programme, kind='reaction', title='Reaction challenge',
            description='Three rounds', retries_per_player=3, scoring_policy='best',
            game_config={'scoring': [
                {'maxMs': 250, 'xp': 100},
                {'maxMs': 350, 'xp': 70},
                {'maxMs': 5000, 'xp': 10},
            ]},
        )
        assignment = GameAssignment.objects.create(game=game, assigned_by=self.worker_user, target_profile=self.player)
        self.login()
        attempt_ids = []
        for score in (400, 200, 300):
            attempt_id = self._start_reaction(game, assignment)
            attempt_ids.append(attempt_id)
            result = self._submit_reaction(attempt_id, score)
            self.assertEqual(result.status_code, 201, result.content)
            if score != 300:
                self.assertEqual(result.json()['xp'], 0)
        final = result.json()
        self.assertTrue(final['finalAttempt'])
        self.assertEqual(final['xp'], 100)
        self.assertEqual(final['selectedPerformance'], GameAttempt.objects.get(pk=attempt_ids[1]).performance)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, 100)
        self.assertEqual(GameAttempt.objects.get(pk=attempt_ids[1]).xp_awarded, 100)
        self.assertEqual(GameAttempt.objects.get(pk=attempt_ids[0]).xp_awarded, 0)
        self.assertEqual(GameAttempt.objects.get(pk=attempt_ids[2]).xp_awarded, 0)
        replay = self.client.post('/api/games/submit/', data=json.dumps({
            'attemptId': attempt_ids[2], 'result': {'milliseconds': 300}, 'durationMs': 50,
        }), content_type='application/json')
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()['xp'], 100)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, 100)
        self.assertEqual(XPTransaction.objects.filter(target=self.player, source='benchmark-game').count(), 1)

    def test_attempt_breakdown_shows_each_attempt_score_and_best_xp(self):
        game = Challenge.objects.create(
            programme=self.programme, kind='reaction', title='Scored reaction',
            description='Three rounds', retries_per_player=2,
            game_config={'scoring':[{'maxMs':250,'xp':100},{'maxMs':5000,'xp':20}]},
        )
        assignment = GameAssignment.objects.create(game=game, assigned_by=self.worker_user, target_profile=self.player)
        self.login()
        first_id = self._start_reaction(game, assignment)
        first = self._submit_reaction(first_id, 400)
        self.assertEqual(first.status_code, 201, first.content)
        first_body = first.json()
        self.assertFalse(first_body['finalAttempt'])
        self.assertEqual(first_body['attemptXp'], 20)
        self.assertEqual(first_body['bestXp'], 20)
        self.assertEqual(len(first_body['attempts']), 1)
        self.assertEqual(first_body['attempts'][0]['attemptXp'], 20)
        self.assertTrue(first_body['attempts'][0]['isBest'])
        self.assertFalse(first_body['attempts'][0]['isSelected'])
        activity = self.client.get('/api/dashboard/').json()['activityTabs']['games']
        row = next(item for item in activity if item['attemptId'] == first_id)
        self.assertEqual(row['attempt_xp'], 20)
        second_id = self._start_reaction(game, assignment)
        second = self._submit_reaction(second_id, 200)
        self.assertEqual(second.status_code, 201, second.content)
        second_body = second.json()
        self.assertTrue(second_body['finalAttempt'])
        self.assertEqual(second_body['attemptXp'], 100)
        self.assertEqual(second_body['bestXp'], 100)
        self.assertEqual(second_body['xp'], 100)
        self.assertEqual([row['attemptXp'] for row in second_body['attempts']], [20, 100])
        self.assertTrue(second_body['attempts'][1]['isBest'])
        self.assertTrue(second_body['attempts'][1]['isSelected'])
        self.assertFalse(second_body['attempts'][0]['isSelected'])

    def test_legacy_paid_benchmark_assignment_requires_reassignment_before_more_rounds(self):
        game = Challenge.objects.create(
            programme=self.programme, kind='reaction', title='Legacy reaction',
            description='Previously paid round', retries_per_player=3,
            game_config={'scoring':[{'maxMs':250,'xp':100}]},
        )
        assignment = GameAssignment.objects.create(game=game, assigned_by=self.worker_user, target_profile=self.player)
        GameAttempt.objects.create(
            assignment=assignment, profile=self.player, game=game,
            challenge_data={'gameType':'reaction'}, status='completed',
            raw_score=300, score_unit='ms', performance=83, xp_awarded=25,
            completed_at=timezone.now(),
        )
        self.login()
        response = self.client.post('/api/games/start/', data=json.dumps({
            'gameId':game.id, 'assignmentId':assignment.id,
        }), content_type='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(GameAttempt.objects.filter(assignment=assignment).count(), 1)
        # The unpublished legacy lifecycle must not be visible to the player,
        # but a staff reassignment should create a fresh visible lifecycle.
        listing = self.client.get('/api/challenges/').json()['items']
        self.assertFalse(any(item['assignmentId'] == assignment.id for item in listing))
        dashboard = self.client.get('/api/dashboard/').json()
        self.assertFalse(any(item['assignmentId'] == assignment.id for item in dashboard['challenges']))
        self.login('release-worker')
        reassigned = self.client.post('/api/staff/games/', data=json.dumps({
            'action':'reassign_assignment','assignmentId':assignment.id,'profileId':self.player.id,
        }), content_type='application/json')
        self.assertEqual(reassigned.status_code, 200, reassigned.content)
        new_assignment_id = reassigned.json()['id']
        self.login()
        listing = self.client.get('/api/challenges/').json()['items']
        self.assertTrue(any(item['assignmentId'] == new_assignment_id for item in listing))
        dashboard = self.client.get('/api/dashboard/').json()
        self.assertTrue(any(item['assignmentId'] == new_assignment_id for item in dashboard['challenges']))

    def _drawing_payload(self, game, assignment, client_id, good):
        import math
        if good:
            stroke = [[
                [500 + 150 * math.cos(2 * math.pi * i / 40),
                 400 + 150 * math.sin(2 * math.pi * i / 40)]
                for i in range(40)
            ]]
        else:
            stroke = [[[100, 100], [900, 100], [100, 700], [900, 700],
                       [100, 100], [900, 100], [100, 700], [900, 700]]]
        return {
            'gameId': game.id, 'assignmentId': assignment.id,
            'clientRequestId': client_id, 'strokes': stroke, 'preview': False,
        }

    def _run_drawing_policy(self, policy):
        game = Challenge.objects.create(
            programme=self.programme, kind='drawing', title=f'{policy} drawing',
            description='Two rounds', shape='circle', retries_per_player=2,
            scoring_policy=policy,
            score_ranges=[{'min': 50, 'max': 100, 'xp': 100}, {'min': 0, 'max': 49, 'xp': 5}],
        )
        assignment = GameAssignment.objects.create(game=game, assigned_by=self.worker_user, target_profile=self.player)
        self.login()
        first = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, f'{policy}-first', True)
        ), content_type='application/json')
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(first.json()['xp'], 0)
        second = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, f'{policy}-second', False)
        ), content_type='application/json')
        self.assertEqual(second.status_code, 201, second.content)
        self.assertTrue(second.json()['finalAttempt'])
        self.assertGreater(first.json()['accuracy'], second.json()['accuracy'])
        return game, assignment, first.json(), second.json()

    def test_drawing_attempt_breakdown_shows_each_attempt_score(self):
        game = Challenge.objects.create(
            programme=self.programme, kind='drawing', title='Scored drawing',
            description='Two rounds', shape='circle', retries_per_player=2,
            scoring_policy='best',
            score_ranges=[{'min': 50, 'max': 100, 'xp': 100}, {'min': 0, 'max': 49, 'xp': 5}],
        )
        assignment = GameAssignment.objects.create(game=game, assigned_by=self.worker_user, target_profile=self.player)
        self.login()
        first = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, 'breakdown-first', True)
        ), content_type='application/json')
        self.assertEqual(first.status_code, 201, first.content)
        first_body = first.json()
        self.assertFalse(first_body['finalAttempt'])
        first_xp = first_body['attemptXp']
        self.assertEqual(first_body['bestXp'], first_xp)
        self.assertEqual(len(first_body['attempts']), 1)
        self.assertEqual(first_body['attempts'][0]['attemptXp'], first_xp)
        self.assertTrue(first_body['attempts'][0]['isBest'])
        second = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, 'breakdown-second', False)
        ), content_type='application/json')
        self.assertEqual(second.status_code, 201, second.content)
        second_body = second.json()
        self.assertTrue(second_body['finalAttempt'])
        self.assertEqual(len(second_body['attempts']), 2)
        self.assertEqual(second_body['bestXp'], first_xp)
        self.assertEqual(second_body['awardedXp'], first_xp)
        self.assertEqual(second_body['attempts'][0]['attemptXp'], first_xp)
        self.assertTrue(second_body['attempts'][0]['isBest'])
        self.assertTrue(second_body['attempts'][0]['isSelected'])
        self.assertEqual(second_body['attempts'][1]['attemptXp'], second_body['attemptXp'])

    def test_legacy_paid_drawing_assignment_requires_reassignment_before_more_attempts(self):
        game = Challenge.objects.create(
            programme=self.programme, kind='drawing', title='Legacy drawing',
            description='Previously paid drawing', retries_per_player=3,
            score_ranges=[{'min':0,'max':100,'xp':10}],
        )
        assignment = GameAssignment.objects.create(game=game, assigned_by=self.worker_user, target_profile=self.player)
        DrawingSubmission.objects.create(
            profile=self.player, game=game, assignment=assignment, title='Old drawing',
            stroke_data=[], score=60, accuracy=60, xp_awarded=10, status='approved',
        )
        self.login()
        response = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, 'legacy-draw', True)
        ), content_type='application/json')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(DrawingSubmission.objects.filter(assignment=assignment).count(), 1)
        listing = self.client.get('/api/challenges/').json()['items']
        self.assertFalse(any(item['assignmentId'] == assignment.id for item in listing))
        dashboard = self.client.get('/api/dashboard/').json()
        self.assertFalse(any(item['assignmentId'] == assignment.id for item in dashboard['challenges']))
        self.login('release-worker')
        reassigned = self.client.post('/api/staff/games/', data=json.dumps({
            'action':'reassign_assignment','assignmentId':assignment.id,'profileId':self.player.id,
        }), content_type='application/json')
        self.assertEqual(reassigned.status_code, 200, reassigned.content)
        new_assignment_id = reassigned.json()['id']
        self.login()
        listing = self.client.get('/api/challenges/').json()['items']
        self.assertTrue(any(item['assignmentId'] == new_assignment_id for item in listing))
        dashboard = self.client.get('/api/dashboard/').json()
        self.assertTrue(any(item['assignmentId'] == new_assignment_id for item in dashboard['challenges']))

    def test_drawing_best_policy_uses_highest_accuracy_and_awards_once(self):
        game, assignment, first, second = self._run_drawing_policy('best')
        self.assertEqual(second['awardedXp'], 100)
        self.assertEqual(DrawingSubmission.objects.get(client_request_id='best-first').xp_awarded, 100)
        self.assertEqual(DrawingSubmission.objects.get(client_request_id='best-second').xp_awarded, 0)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, 100)

    def test_drawing_last_policy_uses_final_accuracy(self):
        game, assignment, first, second = self._run_drawing_policy('last')
        self.assertEqual(second['awardedXp'], 5)
        self.assertEqual(DrawingSubmission.objects.get(client_request_id='last-first').xp_awarded, 0)
        self.assertEqual(DrawingSubmission.objects.get(client_request_id='last-second').xp_awarded, 5)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, 5)

    def test_game_scoring_validation_rejects_invalid_create_and_edit(self):
        self.login('release-worker')
        invalid = {
            'title': 'Invalid game', 'kind': 'reaction',
            'gameConfig': {'scoring': [{'maxMs': 200, 'xp': 50}, {'maxMs': 200, 'xp': 40}]},
        }
        create = self.client.post('/api/staff/games/', data=json.dumps(invalid), content_type='application/json')
        self.assertEqual(create.status_code, 400)
        valid = {
            'title': 'Valid game', 'kind': 'reaction',
            'gameConfig': {'scoring': [{'maxMs': 200, 'xp': 50}, {'maxMs': 500, 'xp': 10}]},
        }
        created = self.client.post('/api/staff/games/', data=json.dumps(valid), content_type='application/json')
        self.assertEqual(created.status_code, 201, created.content)
        game_id = created.json()['id']
        edited = self.client.post('/api/staff/games/', data=json.dumps({
            'gameId': game_id,
            'gameConfig': {'scoring': [{'maxMs': 200, 'xp': 50}] * 21},
        }), content_type='application/json')
        self.assertEqual(edited.status_code, 400)
        self.assertEqual(Challenge.objects.get(pk=game_id).game_config['scoring'], valid['gameConfig']['scoring'])

        invalid_drawing = self.client.post('/api/staff/games/', data=json.dumps({
            'title':'Invalid drawing', 'kind':'drawing',
            'scoreRanges':[{'min':50,'max':100,'xp':100},{'min':0,'max':40,'xp':5}],
        }), content_type='application/json')
        self.assertEqual(invalid_drawing.status_code, 400)
        drawing = self.client.post('/api/staff/games/', data=json.dumps({
            'title':'Valid drawing', 'kind':'drawing',
            'scoreRanges':[{'min':50,'max':100,'xp':100},{'min':0,'max':49,'xp':5}],
        }), content_type='application/json')
        self.assertEqual(drawing.status_code, 201, drawing.content)
        drawing_id = drawing.json()['id']
        invalid_edit = self.client.post('/api/staff/games/', data=json.dumps({
            'gameId':drawing_id,
            'scoreRanges':[{'min':50,'max':100,'xp':100},{'min':0,'max':50,'xp':5}],
        }), content_type='application/json')
        self.assertEqual(invalid_edit.status_code, 400)
        self.assertEqual(
            Challenge.objects.get(pk=drawing_id).score_ranges,
            [{'min':50,'max':100,'xp':100},{'min':0,'max':49,'xp':5}],
        )

    def test_scratch_group_unassign_revokes_derived_entitlements_after_member_leaves(self):
        self.login('release-worker')
        second_user = User.objects.create_user('release-second', password='YouthQuest123!')
        second = Profile.objects.create(user=second_user, role='youth', gamertag='Second', programme=self.programme)
        group = Group.objects.create(name='Scratch group', programme=self.programme)
        group.members.add(self.player, second)
        reward = Reward.objects.create(
            programme=self.programme, name='Group card', description='Prize',
            awards=[{'name':'Prize','type':'physical','quantity':2,'remaining':2}],
        )
        assigned = self.client.post('/api/staff/rewards/', data=json.dumps({
            'action':'assign','rewardId':reward.id,'targetType':'group','targetId':group.id,
        }), content_type='application/json')
        self.assertEqual(assigned.status_code, 201, assigned.content)
        parent = RewardAssignment.objects.get(reward=reward, target_group=group, active=True)
        children = list(RewardAssignment.objects.filter(parent_assignment=parent, active=True))
        self.assertEqual(len(children), 2)
        # An unrelated direct assignment for a current group member must not be
        # inferred to be a child of the group assignment during unassignment.
        unrelated_personal = RewardAssignment.objects.create(
            reward=reward, target_profile=self.player, assigned_by=self.worker_user,
            awards_remaining=[{'name':'Personal prize','type':'physical','quantity':1,'remaining':1}],
            active=True,
        )
        group.members.remove(second)
        self.client.logout()
        self.client.post('/api/auth/login/', data=json.dumps({
            'username':'release-second','password':'YouthQuest123!',
        }), content_type='application/json')
        reward_list = self.client.get('/api/rewards/')
        self.assertEqual(reward_list.status_code, 200)
        self.assertNotIn(reward.id, [item['id'] for item in reward_list.json()['items']])
        denied_claim = self.client.post('/api/scratch/claim/', data=json.dumps({
            'rewardId':reward.id,
        }), content_type='application/json')
        self.assertEqual(denied_claim.status_code, 403)
        self.client.logout()
        self.login('release-worker')
        revoked = self.client.post('/api/staff/rewards/', data=json.dumps({
            'action':'unassign','assignmentId':parent.id,
        }), content_type='application/json')
        self.assertEqual(revoked.status_code, 200, revoked.content)
        self.assertFalse(RewardAssignment.objects.filter(pk=parent.pk, active=True).exists())
        self.assertFalse(RewardAssignment.objects.filter(parent_assignment=parent, active=True).exists())
        unrelated_personal.refresh_from_db()
        self.assertTrue(unrelated_personal.active)

class V66PerPositionGameScoringTests(TestCase):
    def test_sequence_counts_correct_positions_after_a_wrong_tile(self):
        from core.game_engine import score_attempt
        challenge = {'sequence': [1, 2, 3, 4, 5], 'gridSize': 4}
        raw_score, unit, performance = score_attempt(
            'sequence', challenge, {'sequence': [1, 2, 8, 4, 5]}
        )
        self.assertEqual((raw_score, unit), (4.0, 'level'))
        self.assertEqual(performance, 80.0)

    def test_number_memory_counts_correct_digits_after_a_wrong_digit(self):
        from core.game_engine import score_attempt
        raw_score, unit, performance = score_attempt(
            'number_memory', {'number': '123456'}, {'number': '128456'}
        )
        self.assertEqual((raw_score, unit), (5.0, 'digits'))
        self.assertAlmostEqual(performance, 12.5)

    def test_visual_memory_penalizes_wrong_tiles_in_performance(self):
        from core.game_engine import score_attempt
        raw_score, unit, performance = score_attempt(
            'visual_memory', {'targets': [1, 2, 3], 'gridSize': 4},
            {'selected': [1, 2, 4]},
        )
        self.assertEqual((raw_score, unit), (1.0, 'squares'))
        self.assertAlmostEqual(performance, 33.3333333333)

    def test_typing_best_attempt_selection_uses_wpm_threshold_metric(self):
        from core.game_engine import attempt_selection_metric
        # Higher display performance cannot override the WPM-based XP policy.
        first_metric = attempt_selection_metric('typing', 72.0, 78.0)
        second_metric = attempt_selection_metric('typing', 65.0, 84.0)
        self.assertGreater(first_metric, second_metric)
        self.assertEqual(attempt_selection_metric('reaction', 250.0, 90.0), 90.0)

    def test_typing_counts_later_correct_character_positions(self):
        from core.game_engine import score_attempt
        raw_score, unit, performance = score_attempt(
            'typing', {'text': 'abcde'}, {'text': 'abXde', 'durationMs': 60000}
        )
        self.assertEqual((raw_score, unit), (0.8, 'WPM'))
        self.assertEqual(performance, 0.0)

    def test_reaction_scoring_remains_a_single_timing_measurement(self):
        from core.game_engine import score_attempt
        raw_score, unit, performance = score_attempt(
            'reaction', {}, {'milliseconds': 400}
        )
        self.assertEqual((raw_score, unit), (400.0, 'ms'))
        self.assertAlmostEqual(performance, 50.0)


class GameAssignmentLifecycleTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.programme = Programme.objects.create(
            name='Lifecycle Programme', location='Edinburgh'
        )
        self.worker_user = User.objects.create_user(
            'lifecycle-worker', password='YouthQuest123!'
        )
        self.worker = Profile.objects.create(
            user=self.worker_user,
            role='worker',
            gamertag='Coach',
            programme=self.programme,
        )
        self.player_user = User.objects.create_user(
            'lifecycle-player', password='YouthQuest123!'
        )
        self.player = Profile.objects.create(
            user=self.player_user,
            role='youth',
            gamertag='Nova',
            programme=self.programme,
        )
        self.group = Group.objects.create(
            name='Meadow Group', programme=self.programme
        )
        self.group.members.add(self.player)

    def add_player(self, username, gamertag):
        user = User.objects.create_user(username, password='YouthQuest123!')
        return Profile.objects.create(
            user=user,
            role='youth',
            gamertag=gamertag,
            programme=self.programme,
        )

    def reaction_game(self, title='Quick Tap'):
        return Challenge.objects.create(
            programme=self.programme,
            kind='reaction',
            title=title,
            description='React fast',
            retries_per_player=3,
            game_config={},
        )

    def test_group_assignment_replaces_played_direct_assignment(self):
        game = self.reaction_game()
        old = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=self.player,
        )
        attempt = GameAttempt.objects.create(
            assignment=old,
            profile=self.player,
            game=game,
            challenge_data={},
            status='completed',
            raw_score=300,
            score_unit='ms',
            performance=83,
            completed_at=timezone.now(),
        )
        self.client.force_login(self.worker_user)
        response = self.client.post(
            '/api/staff/games/',
            data=json.dumps({'gameId': game.id, 'groupId': self.group.id}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        old.refresh_from_db()
        self.assertFalse(old.active)
        new = GameAssignment.objects.get(pk=response.json()['id'])
        self.assertTrue(new.active)
        self.assertEqual(new.target_group_id, self.group.id)
        self.assertIsNone(new.target_profile_id)
        self.assertTrue(GameAttempt.objects.filter(pk=attempt.pk).exists())
        self.assertEqual(GameAssignment.objects.filter(game=game, active=True).count(), 1)

        self.client.force_login(self.player_user)
        listed = self.client.get('/api/challenges/').json()['items']
        self.assertTrue(any(item['assignmentId'] == new.id for item in listed))
        started = self.client.post(
            '/api/games/start/',
            data=json.dumps({'gameId': game.id, 'assignmentId': new.id}),
            content_type='application/json',
        )
        self.assertEqual(started.status_code, 201, started.content)

    def test_group_assignment_replaces_unused_direct_assignment(self):
        game = self.reaction_game('Unused Tap')
        old = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=self.player,
        )
        self.client.force_login(self.worker_user)
        response = self.client.post(
            '/api/staff/games/',
            data=json.dumps({'gameId': game.id, 'groupId': self.group.id}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        old.refresh_from_db()
        self.assertFalse(old.active)
        new = GameAssignment.objects.get(pk=response.json()['id'])
        self.assertTrue(new.active)
        self.assertEqual(new.target_group_id, self.group.id)
        self.assertEqual(GameAssignment.objects.filter(game=game, active=True).count(), 1)

    def test_group_assignment_replaces_existing_group_lifecycle(self):
        game = self.reaction_game('Group Tap')
        old = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_group=self.group,
        )
        self.client.force_login(self.worker_user)
        response = self.client.post(
            '/api/staff/games/',
            data=json.dumps({'gameId': game.id, 'groupId': self.group.id}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        old.refresh_from_db()
        self.assertFalse(old.active)
        new = GameAssignment.objects.get(pk=response.json()['id'])
        self.assertTrue(new.active)
        self.assertNotEqual(new.id, old.id)
        self.assertEqual(GameAssignment.objects.filter(game=game, active=True).count(), 1)

    def test_explicit_reassign_retires_target_direct_assignment(self):
        player_two = self.add_player('lifecycle-player-two', 'Echo')
        game = self.reaction_game('Move Tap')
        first = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=self.player,
        )
        second = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=player_two,
        )
        self.client.force_login(self.worker_user)
        response = self.client.post(
            '/api/staff/games/',
            data=json.dumps({
                'action': 'reassign_assignment',
                'assignmentId': first.id,
                'profileId': player_two.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertFalse(first.active)
        self.assertFalse(second.active)
        new = GameAssignment.objects.get(pk=response.json()['id'])
        self.assertTrue(new.active)
        self.assertEqual(new.target_profile_id, player_two.id)
        self.assertEqual(GameAssignment.objects.filter(game=game, active=True).count(), 1)

    def test_explicit_reassign_to_group_retires_member_direct_assignment(self):
        other_player = self.add_player('lifecycle-other', 'Echo')
        game = self.reaction_game('Regroup Tap')
        source = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=other_player,
        )
        member_direct = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=self.player,
        )
        self.client.force_login(self.worker_user)
        response = self.client.post(
            '/api/staff/games/',
            data=json.dumps({
                'action': 'reassign_assignment',
                'assignmentId': source.id,
                'groupId': self.group.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        source.refresh_from_db()
        member_direct.refresh_from_db()
        self.assertFalse(source.active)
        self.assertFalse(member_direct.active)
        new = GameAssignment.objects.get(pk=response.json()['id'])
        self.assertTrue(new.active)
        self.assertEqual(new.target_group_id, self.group.id)
        self.assertEqual(GameAssignment.objects.filter(game=game, active=True).count(), 1)

    def test_assigning_players_replaces_group_lifecycle_after_submission(self):
        game = self.reaction_game('Played Group Tap')
        group_assignment = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_group=self.group,
        )
        attempt = GameAttempt.objects.create(
            assignment=group_assignment,
            profile=self.player,
            game=game,
            challenge_data={},
            status='completed',
            raw_score=310,
            score_unit='ms',
            performance=88,
            completed_at=timezone.now(),
        )
        self.client.force_login(self.worker_user)
        response = self.client.post(
            '/api/staff/games/',
            data=json.dumps({
                'gameId': game.id,
                'profileIds': [self.player.id],
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        group_assignment.refresh_from_db()
        self.assertFalse(group_assignment.active)
        new = GameAssignment.objects.get(pk=response.json()['ids'][0])
        self.assertTrue(new.active)
        self.assertEqual(new.target_profile_id, self.player.id)
        self.assertIsNone(new.target_group_id)
        self.assertEqual(GameAssignment.objects.filter(game=game, active=True).count(), 1)
        self.assertTrue(GameAttempt.objects.filter(pk=attempt.pk).exists())

        # The fresh lifecycle can be played again.
        self.client.force_login(self.player_user)
        started = self.client.post(
            '/api/games/start/',
            data=json.dumps({'gameId': game.id, 'assignmentId': new.id}),
            content_type='application/json',
        )
        self.assertEqual(started.status_code, 201, started.content)

    def test_reassigning_same_group_after_submission_creates_fresh_lifecycle(self):
        game = self.reaction_game('Replay Group Tap')
        old = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_group=self.group,
        )
        GameAttempt.objects.create(
            assignment=old,
            profile=self.player,
            game=game,
            challenge_data={},
            status='completed',
            raw_score=290,
            score_unit='ms',
            performance=91,
            completed_at=timezone.now(),
        )
        self.client.force_login(self.worker_user)
        response = self.client.post(
            '/api/staff/games/',
            data=json.dumps({'gameId': game.id, 'groupId': self.group.id}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201, response.content)
        old.refresh_from_db()
        self.assertFalse(old.active)
        new = GameAssignment.objects.get(pk=response.json()['id'])
        self.assertTrue(new.active)
        self.assertEqual(new.target_group_id, self.group.id)
        self.assertNotEqual(new.id, old.id)
        self.assertEqual(GameAssignment.objects.filter(game=game, active=True).count(), 1)

        self.client.force_login(self.player_user)
        started = self.client.post(
            '/api/games/start/',
            data=json.dumps({'gameId': game.id, 'assignmentId': new.id}),
            content_type='application/json',
        )
        self.assertEqual(started.status_code, 201, started.content)


class GamesLeaderboardTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.programme = Programme.objects.create(
            name='Leaderboard Programme', location='Edinburgh'
        )
        self.worker_user = User.objects.create_user(
            'lb-worker', password='YouthQuest123!'
        )
        self.worker = Profile.objects.create(
            user=self.worker_user,
            role='worker',
            gamertag='Coach',
            programme=self.programme,
        )
        self.viewer_user = User.objects.create_user(
            'lb-viewer', password='YouthQuest123!'
        )
        self.viewer = Profile.objects.create(
            user=self.viewer_user,
            role='youth',
            gamertag='Viewer',
            programme=self.programme,
        )

    def add_player(self, username, gamertag, programme=None):
        user = User.objects.create_user(username, password='YouthQuest123!')
        return Profile.objects.create(
            user=user,
            role='youth',
            gamertag=gamertag,
            programme=programme or self.programme,
        )

    def create_attempt(
        self,
        game,
        profile,
        *,
        raw_score,
        unit,
        performance,
        status='completed',
        assignment=None,
    ):
        assignment = assignment or GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=profile,
        )
        return GameAttempt.objects.create(
            assignment=assignment,
            profile=profile,
            game=game,
            challenge_data={},
            status=status,
            raw_score=raw_score,
            score_unit=unit,
            performance=performance,
            completed_at=timezone.now(),
        )

    def test_per_game_leaderboard_ranks_best_result_per_player(self):
        reaction = Challenge.objects.create(
            programme=self.programme,
            kind='reaction',
            title='Lightning Tap',
            description='React fast',
            retries_per_player=3,
            game_config={},
        )
        typing = Challenge.objects.create(
            programme=self.programme,
            kind='typing',
            title='Type Sprint',
            description='Type fast',
            retries_per_player=3,
            game_config={},
        )
        star = self.add_player('lb-star', 'Quickdraw')
        reaction_assignment = GameAssignment.objects.create(
            game=reaction, assigned_by=self.worker_user, target_profile=star
        )
        self.create_attempt(
            reaction,
            star,
            assignment=reaction_assignment,
            raw_score=360,
            unit='ms',
            performance=60,
        )
        self.create_attempt(
            reaction,
            star,
            assignment=reaction_assignment,
            raw_score=265,
            unit='ms',
            performance=95,
        )
        self.create_attempt(
            typing,
            star,
            raw_score=85,
            unit='WPM',
            performance=92,
        )
        self.create_attempt(
            reaction,
            self.viewer,
            raw_score=340,
            unit='ms',
            performance=72,
        )
        rejected = self.add_player('lb-rejected', 'Rejected Player')
        self.create_attempt(
            reaction,
            rejected,
            raw_score=200,
            unit='ms',
            performance=99,
            status='rejected',
        )
        other_programme = Programme.objects.create(
            name='Other Programme', location='Glasgow'
        )
        other_game = Challenge.objects.create(
            programme=other_programme,
            kind='reaction',
            title='Other Game',
            description='Other',
            retries_per_player=1,
            game_config={},
        )
        outsider = self.add_player(
            'lb-outsider', 'Outsider', programme=other_programme
        )
        self.create_attempt(
            other_game,
            outsider,
            raw_score=100,
            unit='ms',
            performance=100,
        )

        self.client.force_login(self.worker_user)
        self.assertEqual(
            self.client.get(f'/api/games/{reaction.id}/leaderboard/').status_code,
            403,
        )

        self.client.force_login(self.viewer_user)
        response = self.client.get(f'/api/games/{reaction.id}/leaderboard/')
        self.assertEqual(response.status_code, 200)
        items = response.json()['items']
        self.assertEqual([item['rank'] for item in items], [1, 2])
        self.assertEqual(items[0]['gamertag'], 'Quickdraw')
        self.assertEqual(items[0]['score'], 265)
        self.assertEqual(items[0]['scoreUnit'], 'ms')
        self.assertFalse(items[0]['isCurrent'])
        self.assertEqual(items[1]['gamertag'], 'Viewer')
        self.assertEqual(items[1]['score'], 340)
        self.assertTrue(items[1]['isCurrent'])
        self.assertNotIn('performance', items[0])
        self.assertNotIn('gameTitle', items[0])
        self.assertNotIn('Rejected Player', {item['gamertag'] for item in items})
        self.assertNotIn('Outsider', {item['gamertag'] for item in items})

        # Typing results do not leak into the reaction game leaderboard.
        self.assertNotIn('Quickdraw 85', [f"{x['gamertag']} {x['score']}" for x in items])
        typing_response = self.client.get(f'/api/games/{typing.id}/leaderboard/')
        self.assertEqual(typing_response.status_code, 200)
        typing_items = typing_response.json()['items']
        self.assertEqual(len(typing_items), 1)
        self.assertEqual(typing_items[0]['score'], 85)
        self.assertEqual(typing_items[0]['scoreUnit'], 'WPM')

        # Games from another programme are not visible through the endpoint.
        self.assertEqual(
            self.client.get(f'/api/games/{other_game.id}/leaderboard/').status_code,
            404,
        )
        self.assertEqual(
            self.client.get('/api/games/999999/leaderboard/').status_code,
            404,
        )

    def test_leaderboard_limits_to_ten_and_drawing_uses_best_valid_submission(self):
        drawing = Challenge.objects.create(
            programme=self.programme,
            kind='drawing',
            title='Shape Sketch',
            description='Draw a circle',
            shape='circle',
            retries_per_player=2,
            score_ranges=[{'min': 0, 'max': 100, 'xp': 75}],
        )
        players = []
        for index in range(12):
            player = self.add_player(f'lb-draw-{index}', f'Drawer {index}')
            DrawingSubmission.objects.create(
                profile=player,
                game=drawing,
                title='Shape Sketch',
                accuracy=50 + index,
                score=50 + index,
                status='submitted',
            )
            if index == 0:
                DrawingSubmission.objects.create(
                    profile=player,
                    game=drawing,
                    title='Shape Sketch',
                    accuracy=90,
                    score=90,
                    status='submitted',
                )
            players.append(player)
        rejected_player = self.add_player('lb-draw-rejected', 'Rejected')
        DrawingSubmission.objects.create(
            profile=rejected_player,
            game=drawing,
            title='Shape Sketch',
            accuracy=100,
            score=100,
            status='rejected',
        )

        self.client.force_login(self.viewer_user)
        response = self.client.get(f'/api/games/{drawing.id}/leaderboard/')
        self.assertEqual(response.status_code, 200)
        items = response.json()['items']
        self.assertEqual(len(items), 10)
        self.assertEqual([item['rank'] for item in items], list(range(1, 11)))
        self.assertEqual(items[0]['gamertag'], 'Drawer 0')
        self.assertEqual(items[0]['score'], 90)
        self.assertEqual(items[0]['scoreUnit'], '%')
        self.assertEqual(items[1]['gamertag'], 'Drawer 11')
        self.assertEqual(items[1]['score'], 61)
        self.assertNotIn('Rejected', {item['gamertag'] for item in items})
        self.assertEqual(
            sum(1 for item in items if item['isCurrent']),
            0,
        )
        # Viewer is outside the top ten, so no row is marked as current.
        self.assertTrue(all(not item['isCurrent'] for item in items))


class EarlyGameCompletionTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=False)
        self.programme = Programme.objects.create(name='Early Finish', location='London')
        self.worker_user = User.objects.create_user('early-worker', password='YouthQuest123!')
        self.worker = Profile.objects.create(
            user=self.worker_user, role='worker', gamertag='Worker', programme=self.programme,
        )
        self.player_user = User.objects.create_user('early-player', password='YouthQuest123!')
        self.player = Profile.objects.create(
            user=self.player_user, role='youth', gamertag='Nova', programme=self.programme,
        )
        self.client.post('/api/auth/login/', data=json.dumps({
            'username': 'early-player', 'password': 'YouthQuest123!',
        }), content_type='application/json')
        self.player.refresh_from_db()
        self.starting_xp = self.player.current_xp

    def _reaction_game(self, retries=3):
        return Challenge.objects.create(
            programme=self.programme, kind='reaction', title='Early reaction',
            description='Finish anytime', retries_per_player=retries, scoring_policy='best',
            game_config={'scoring': [{'maxMs': 250, 'xp': 100}, {'maxMs': 5000, 'xp': 20}]},
        )

    def _start(self, game, assignment):
        response = self.client.post('/api/games/start/', data=json.dumps({
            'gameId': game.id, 'assignmentId': assignment.id,
        }), content_type='application/json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()['attemptId']

    def _submit_reaction(self, attempt_id, milliseconds, finish=False):
        import time
        time.sleep(0.06)
        return self.client.post('/api/games/submit/', data=json.dumps({
            'attemptId': attempt_id, 'result': {'milliseconds': milliseconds},
            'durationMs': 50, 'finish': finish,
        }), content_type='application/json')

    def test_finish_benchmark_game_early_awards_best_completed_attempt_once(self):
        game = self._reaction_game(retries=3)
        assignment = GameAssignment.objects.create(
            game=game, assigned_by=self.worker_user, target_profile=self.player,
        )
        first_id = self._start(game, assignment)
        first = self._submit_reaction(first_id, 200)
        self.assertEqual(first.status_code, 201, first.content)
        self.assertFalse(first.json()['finalAttempt'])
        self.assertEqual(first.json()['xp'], 0)
        # Start a second attempt and abandon it by finishing the game early.
        abandoned_id = self._start(game, assignment)
        finished = self.client.post('/api/games/finish/', data=json.dumps({
            'assignmentId': assignment.id, 'gameId': game.id,
        }), content_type='application/json')
        self.assertEqual(finished.status_code, 200, finished.content)
        body = finished.json()
        self.assertTrue(body['finalAttempt'])
        self.assertTrue(body['earlyCompleted'])
        self.assertEqual(body['attemptsRemaining'], 0)
        self.assertEqual(body['xp'], 100)
        self.assertEqual(body['selectedScore'], 200)
        self.assertEqual(body['selectedScoreUnit'], 'ms')
        self.assertEqual(GameAttempt.objects.get(pk=abandoned_id).status, 'rejected')
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.completed_at)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, self.starting_xp + 100)
        # Finished games stay visible on /games as completed and cannot be restarted.
        listing = self.client.get('/api/challenges/').json()['items']
        row = next(item for item in listing if item['assignmentId'] == assignment.id)
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['attemptsRemaining'], 0)
        restarted = self.client.post('/api/games/start/', data=json.dumps({
            'gameId': game.id, 'assignmentId': assignment.id,
        }), content_type='application/json')
        self.assertEqual(restarted.status_code, 400)
        # Repeat finish is idempotent and does not award XP twice.
        again = self.client.post('/api/games/finish/', data=json.dumps({
            'assignmentId': assignment.id, 'gameId': game.id,
        }), content_type='application/json')
        self.assertEqual(again.status_code, 200, again.content)
        self.assertEqual(again.json()['xp'], 100)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, self.starting_xp + 100)
        self.assertEqual(
            XPTransaction.objects.filter(target=self.player, source='benchmark-game').count(), 1,
        )

    def test_submit_with_finish_flag_completes_benchmark_game_early(self):
        game = self._reaction_game(retries=3)
        assignment = GameAssignment.objects.create(
            game=game, assigned_by=self.worker_user, target_profile=self.player,
        )
        attempt_id = self._start(game, assignment)
        result = self._submit_reaction(attempt_id, 200, finish=True)
        self.assertEqual(result.status_code, 201, result.content)
        body = result.json()
        self.assertTrue(body['finalAttempt'])
        self.assertTrue(body['earlyCompleted'])
        self.assertEqual(body['xp'], 100)
        self.assertEqual(body['attemptsRemaining'], 0)
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.completed_at)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, self.starting_xp + 100)

    def test_finish_without_completed_attempt_still_ends_game(self):
        game = self._reaction_game(retries=2)
        assignment = GameAssignment.objects.create(
            game=game, assigned_by=self.worker_user, target_profile=self.player,
        )
        attempt_id = self._start(game, assignment)
        finished = self.client.post('/api/games/finish/', data=json.dumps({
            'assignmentId': assignment.id,
        }), content_type='application/json')
        self.assertEqual(finished.status_code, 200, finished.content)
        body = finished.json()
        self.assertTrue(body['finalAttempt'])
        self.assertTrue(body['earlyCompleted'])
        self.assertEqual(body['xp'], 0)
        self.assertEqual(body['attemptsRemaining'], 0)
        self.assertIsNone(body['selectedScore'])
        self.assertEqual(GameAttempt.objects.get(pk=attempt_id).status, 'rejected')
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.completed_at)
        row = next(
            item for item in self.client.get('/api/challenges/').json()['items']
            if item['assignmentId'] == assignment.id
        )
        self.assertEqual(row['status'], 'completed')

    def test_past_assignment_due_date_marks_game_ended_and_blocks_play(self):
        game = self._reaction_game(retries=3)
        assignment = GameAssignment.objects.create(
            game=game,
            assigned_by=self.worker_user,
            target_profile=self.player,
            due_at=timezone.now() - timedelta(days=1),
        )
        row = next(
            item for item in self.client.get('/api/challenges/').json()['items']
            if item['assignmentId'] == assignment.id
        )
        self.assertEqual(row['status'], 'expired')
        self.assertTrue(row['due_at'])
        dashboard = self.client.get('/api/dashboard/').json()
        dashboard_row = next(
            item for item in dashboard['challenges']
            if item['assignmentId'] == assignment.id
        )
        self.assertEqual(dashboard_row['status'], 'expired')
        started = self.client.post('/api/games/start/', data=json.dumps({
            'gameId': game.id, 'assignmentId': assignment.id,
        }), content_type='application/json')
        self.assertEqual(started.status_code, 400, started.content)
        self.assertIn('ended', started.json()['detail'].lower())
        finished = self.client.post('/api/games/finish/', data=json.dumps({
            'assignmentId': assignment.id, 'gameId': game.id,
        }), content_type='application/json')
        self.assertEqual(finished.status_code, 400, finished.content)
        self.assertIn('ended', finished.json()['detail'].lower())

    def _drawing_game(self, retries=2):
        return Challenge.objects.create(
            programme=self.programme, kind='drawing', title='Early drawing',
            description='Finish anytime', shape='circle', retries_per_player=retries,
            scoring_policy='best',
            score_ranges=[{'min': 50, 'max': 100, 'xp': 100}, {'min': 0, 'max': 49, 'xp': 5}],
        )

    def _drawing_payload(self, game, assignment, client_id, finish=False):
        import math
        stroke = [[
            [500 + 150 * math.cos(2 * math.pi * i / 40),
             400 + 150 * math.sin(2 * math.pi * i / 40)]
            for i in range(40)
        ]]
        return {
            'gameId': game.id, 'assignmentId': assignment.id,
            'clientRequestId': client_id, 'strokes': stroke,
            'preview': False, 'finish': finish,
        }

    def test_finish_drawing_game_early_awards_best_submission_once(self):
        game = self._drawing_game(retries=2)
        assignment = GameAssignment.objects.create(
            game=game, assigned_by=self.worker_user, target_profile=self.player,
        )
        first = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, 'early-drawing-first')
        ), content_type='application/json')
        self.assertEqual(first.status_code, 201, first.content)
        self.assertFalse(first.json()['finalAttempt'])
        self.assertEqual(first.json()['xp'], 0)
        attempt_xp = first.json()['attemptXp']
        self.assertGreater(attempt_xp, 0)
        finished = self.client.post('/api/drawings/finish/', data=json.dumps({
            'assignmentId': assignment.id, 'gameId': game.id,
        }), content_type='application/json')
        self.assertEqual(finished.status_code, 200, finished.content)
        body = finished.json()
        self.assertTrue(body['finalAttempt'])
        self.assertTrue(body['earlyCompleted'])
        self.assertEqual(body['attemptsRemaining'], 0)
        self.assertEqual(body['awardedXp'], attempt_xp)
        self.assertEqual(body['selectedScore'], first.json()['accuracy'])
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.completed_at)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, self.starting_xp + attempt_xp)
        row = next(
            item for item in self.client.get('/api/challenges/').json()['items']
            if item['assignmentId'] == assignment.id
        )
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['attemptsRemaining'], 0)
        blocked = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, 'early-drawing-late')
        ), content_type='application/json')
        self.assertEqual(blocked.status_code, 409)
        again = self.client.post('/api/drawings/finish/', data=json.dumps({
            'assignmentId': assignment.id, 'gameId': game.id,
        }), content_type='application/json')
        self.assertEqual(again.status_code, 200, again.content)
        self.assertEqual(again.json()['awardedXp'], attempt_xp)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_xp, self.starting_xp + attempt_xp)
        self.assertEqual(
            XPTransaction.objects.filter(target=self.player, source='drawing-game').count(), 1,
        )

    def test_drawing_submit_with_finish_flag_completes_game_early(self):
        game = self._drawing_game(retries=3)
        assignment = GameAssignment.objects.create(
            game=game, assigned_by=self.worker_user, target_profile=self.player,
        )
        result = self.client.post('/api/drawings/submit/', data=json.dumps(
            self._drawing_payload(game, assignment, 'early-drawing-flag', finish=True)
        ), content_type='application/json')
        self.assertEqual(result.status_code, 201, result.content)
        body = result.json()
        self.assertTrue(body['finalAttempt'])
        self.assertTrue(body['earlyCompleted'])
        self.assertEqual(body['attemptsRemaining'], 0)
        self.assertGreater(body['awardedXp'], 0)
        assignment.refresh_from_db()
        self.assertIsNotNone(assignment.completed_at)
