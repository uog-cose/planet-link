from datetime import timedelta
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from .common import *
from core.game_engine import GAME_TYPES, DEFAULT_RANGES, validate_game_scoring, validate_drawing_ranges
from core.services import fresh_reward_inventory
from core.models import GroupTierUnlock

@require_http_methods(["GET"])
def worker_participants(request):
    if not require_role(request,["worker","admin"]): return ok({"detail":"Forbidden"},403)
    actor = profile_for(request)
    selected = active_programme_for(actor)
    group_qs = (Group.objects.all() if actor.role == 'admin' else Group.objects.filter(programme=selected)).select_related('programme')
    people_qs = Profile.objects.filter(role="youth").exclude(gamertag='Deleted account').select_related('programme','user').order_by('programme__name','gamertag')
    groups=list(group_qs.annotate(member_count=Count('members',filter=Q(members__role='youth',members__user__is_active=True))).order_by('programme__name','name').values('id','name','programme_id','programme__name','member_count'))
    items=[]
    for person in people_qs:
        memberships=[]
        for membership in ProgrammeMembership.objects.filter(user=person.user).select_related('programme').order_by('programme__name'):
            programme=membership.programme
            progress=ProgrammeMemberProgress.objects.filter(profile=person,programme=programme).first()
            memberships.append({
                'programmeId':programme.id,'programmeName':programme.name,'status':membership.status,
                'currentXp':progress.current_xp if progress else 0,
                'lifetimeXp':progress.lifetime_xp if progress else 0,
                'level':progress.level if progress else 1,
                'attendanceCount':Attendance.objects.filter(participant=person,programme=programme).count(),
                'pointsTransactionCount':XPTransaction.objects.filter(target=person,programme=programme).count(),
                'groupNames':list(GroupMembership.objects.filter(profile=person,group__programme=programme).values_list('group__name',flat=True).distinct()),
            })
        selected_membership=next((m for m in memberships if selected and m['programmeId']==selected.id and m['status']=='active'),None)
        items.append({
            'id':person.id,'userId':person.user_id,'gamertag':person.gamertag,'avatar':person.avatar,
            'avatarImageUrl':request.build_absolute_uri(f'/api/profile/avatar-image/{person.id}/') if person.avatar_image else None,
            'milestoneTier':milestone_tier(person,selected) if selected_membership else 'grey','milestoneColor':milestone_color(person,selected) if selected_membership else '#6f778d','milestoneNumber':milestone_number(person,selected) if selected_membership else 0,
            'xp':selected_membership['currentXp'] if selected_membership else 0,
            'programmeId':person.programme_id,'programmes':memberships,
            'canEdit':actor.role=='admin' or (bool(selected_membership) and person.user.is_active and user_can_access_programme(actor.user,selected)),'canAward':bool(selected_membership and person.user.is_active),
        })
    return ok({'items':items,'groups':[{**g,'memberCount':g.get('member_count',0),'programmeName':g.get('programme__name'),'canEdit':actor.role=='admin' or (selected and g['programme_id']==selected.id),'canAward':bool(selected and g['programme_id']==selected.id and g.get('member_count',0)>0)} for g in groups],'selectedProgrammeId':selected.id if selected else None})

@require_http_methods(["GET"])
def worker_participant_history(request):
    actor=require_role(request,['worker','admin'])
    if not actor:return ok({'detail':'Forbidden'},403)
    try:
        profile=Profile.objects.select_related('user').get(pk=safe_int(request.GET.get('profileId'),minimum=1),role='youth')
    except (ValueError,Profile.DoesNotExist):
        return ok({'detail':'Young person not found'},404)
    programmes=[]
    memberships=ProgrammeMembership.objects.filter(user=profile.user).select_related('programme').order_by('programme__name')
    for membership in memberships:
        programme=membership.programme
        progress=ProgrammeMemberProgress.objects.filter(profile=profile,programme=programme).first()
        attendance=list(Attendance.objects.filter(participant=profile,programme=programme).select_related('session__event').order_by('-attended_at').values('attendance_date','attended_at','session__event__title'))
        points=list(XPTransaction.objects.filter(target=profile,programme=programme).order_by('-created_at').values('amount','source','reason','created_at'))
        groups=list(GroupMembership.objects.filter(profile=profile,group__programme=programme).select_related('group').order_by('-joined_at').values('group__name','group__xp','status','joined_at','left_at','reason'))
        programmes.append({
            'programmeId':programme.id,'programmeName':programme.name,'membershipStatus':membership.status,
            'currentXp':progress.current_xp if progress else 0,'lifetimeXp':progress.lifetime_xp if progress else 0,
            'level':progress.level if progress else 1,'streak':progress.streak if progress else 0,
            'attendance':attendance,'points':points,'groups':groups,
        })
    return ok({'profileId':profile.id,'gamertag':profile.gamertag,'programmes':programmes})


@require_http_methods(["POST"])
def assign_avatar(request):
    if not require_role(request,["worker","admin"]): return ok({"detail":"Forbidden"},403)
    body=parse_json(request) or {}
    try: target=Profile.objects.get(id=int(body.get("profileId")),role="youth") if profile_for(request).role=='admin' else profiles_in_programme(active_programme_for(profile_for(request))).get(id=int(body.get("profileId")))
    except (ValueError,TypeError,Profile.DoesNotExist): return ok({"detail":"Young person not found"},404)
    avatar=str(body.get("avatar","orbit"))[:40]
    if avatar not in {"orbit","comet","rocket","star","moon","wave","alex","ben","charlie","daniel","ethan","finley","george","henry","jack","logan","ava","bella","chloe","daisy","ella","freya","grace","holly","isabella","sophie"}: return ok({"detail":"Avatar not available"},400)
    target.avatar=avatar
    if target.avatar_image: target.avatar_image.delete(save=False)
    target.save(update_fields=["avatar","avatar_image"])
    return ok({"ok":True,"avatar":avatar,"milestoneTier":milestone_tier(target, active_programme_for(profile_for(request))),"milestoneColor":milestone_color(target, active_programme_for(profile_for(request))),"milestoneNumber":milestone_number(target, active_programme_for(profile_for(request)))})

@require_http_methods(["POST"])
def assign_avatar_upload(request):
    actor=require_role(request,["worker","admin"])
    if not actor:return ok({"detail":"Forbidden"},403)
    upload=request.FILES.get('avatar')
    if not upload:return ok({'detail':'Choose an avatar image'},400)
    if upload.size>5*1024*1024:return ok({'detail':'Avatar image must be 5 MB or smaller'},400)
    name=os.path.basename(upload.name or '').lower()
    ext=os.path.splitext(name)[1]
    if ext not in {'.jpg','.jpeg','.png'}:return ok({'detail':'Avatar must be JPG, JPEG or PNG'},400)
    if str(upload.content_type or '').lower() not in {'image/jpeg','image/png'}:return ok({'detail':'Avatar must be a JPG, JPEG or PNG image'},400)
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
        Image.MAX_IMAGE_PIXELS=20_000_000
        raw=upload.read()
        image=Image.open(io.BytesIO(raw))
        image.verify()
        image=Image.open(io.BytesIO(raw))
        image=ImageOps.exif_transpose(image)
        if image.width<32 or image.height<32 or image.width>4096 or image.height>4096:return ok({'detail':'Avatar dimensions must be between 32×32 and 4096×4096 pixels'},400)
        fmt=image.format
        if fmt not in {'JPEG','PNG'}:return ok({'detail':'Avatar must be a JPG, JPEG or PNG image'},400)
        if fmt=='JPEG': image=image.convert('RGB'); out_ext='.jpg'; content_type='image/jpeg'; fmt_out='JPEG'
        else: image=image.convert('RGBA'); out_ext='.png'; content_type='image/png'; fmt_out='PNG'
        buffer=io.BytesIO(); image.save(buffer,format=fmt_out,optimize=True)
    except Exception:
        return ok({'detail':'The avatar file could not be validated as a safe image'},400)
    try: target=Profile.objects.get(id=int(request.POST.get('profileId')),role='youth',user__is_active=True) if actor.role=='admin' else profiles_in_programme(active_programme_for(actor)).get(id=int(request.POST.get('profileId')))
    except (ValueError,TypeError,Profile.DoesNotExist):return ok({'detail':'Young person not found'},404)
    if target.avatar_image: target.avatar_image.delete(save=False)
    target.avatar_image.save(f'{target.id}{out_ext}',ContentFile(buffer.getvalue()),save=False)
    target.save(update_fields=['avatar_image'])
    AuditLog.objects.create(actor=request.user,action='avatar_uploaded',target=str(target.id),detail={'contentType':content_type,'size':len(buffer.getvalue())})
    return ok({'ok':True,'avatarImageUrl':request.build_absolute_uri(f'/api/profile/avatar-image/{target.id}/'),'milestoneTier':milestone_tier(target, active_programme_for(actor)),'milestoneColor':milestone_color(target, active_programme_for(actor)),'milestoneNumber':milestone_number(target, active_programme_for(actor))})

@require_http_methods(["GET","POST"])
def staff_accounts(request):
    actor=require_role(request,['worker','admin'])
    if not actor:return ok({'detail':'Forbidden'},403)
    if request.method=='GET':
        qs=User.objects.filter(profile__isnull=False).select_related('profile','profile__programme').exclude(username__startswith='deleted_')
        if actor.role=='worker':
            # Workers have organisation-wide read visibility; write endpoints still
            # enforce assignment to the currently selected programme.
            qs=qs.filter(profile__role='youth').exclude(profile__gamertag='Deleted account')
        q=str(request.GET.get('q','')).strip()
        role=str(request.GET.get('role','')).strip()
        if role in {'youth','worker','admin'}: qs=qs.filter(profile__role=role)
        if q: qs=qs.filter(models.Q(profile__gamertag__icontains=q)|models.Q(username__icontains=q))
        total=qs.distinct().count()
        try: page=max(1,int(request.GET.get('page','1')))
        except ValueError: page=1
        try: limit=max(10,min(100,int(request.GET.get('limit','40'))))
        except ValueError: limit=40
        rows=qs.distinct().order_by('profile__role','profile__gamertag')[(page-1)*limit:page*limit]
        items=[]
        for u in rows:
            memberships=list(ProgrammeMembership.objects.filter(user=u).select_related('programme').order_by('programme__name').values('programme_id','programme__name','status'))
            items.append({'userId':u.id,'profileId':u.profile.id,'username':u.username,'gamertag':u.profile.gamertag,'role':u.profile.role,'avatar':u.profile.avatar,'isActive':bool(u.is_active),'programmeId':u.profile.programme_id,'programmeName':u.profile.programme.name if u.profile.programme_id else None,'programmes':[{'id':m['programme_id'],'name':m['programme__name'],'status':m['status']} for m in memberships],'selectedProgrammeId':active_programme_for(actor).id if active_programme_for(actor) else None,'canEdit':actor.role=='admin' or profile_has_active_membership(u.profile,active_programme_for(actor))})
        return ok({'items':items,'total':total,'page':page,'limit':limit,'hasMore':page*limit<total})
    body=parse_json(request) or {}
    if body.get('action') in {'archive_membership','restore_membership','set_memberships'}:
        if actor.role != 'admin':
            return ok({'detail':'Only administrators can change programme memberships.'},403)
        try:
            target = User.objects.select_related('profile').get(id=int(body.get('userId')), profile__role__in=['youth','worker'])
        except (TypeError,ValueError,User.DoesNotExist):
            return ok({'detail':'Account not found.'},404)
        if body.get('action') == 'set_memberships':
            raw_ids = body.get('programmeIds')
            if not isinstance(raw_ids,list) or not raw_ids:
                return ok({'detail':'Assign at least one programme.'},400)
            try: programme_ids = list(dict.fromkeys(safe_int(x,minimum=1) for x in raw_ids))
            except ValueError: return ok({'detail':'Invalid programme selection.'},400)
            programmes = list(Programme.objects.filter(id__in=programme_ids,active=True,status='active').order_by('name','id'))
            if len(programmes) != len(programme_ids): return ok({'detail':'One or more selected programmes are unavailable.'},400)
            with transaction.atomic():
                # Keep the same lock order as XP awards: Profile, membership, then progress.
                target_profile = Profile.objects.select_for_update(of=('self',)).get(pk=target.profile.id)
                existing = {m.programme_id:m for m in ProgrammeMembership.objects.select_for_update().filter(user=target)}
                for pid, membership in existing.items():
                    if pid not in programme_ids and membership.status == 'active':
                        membership.status='archived'; membership.archived_at=timezone.now(); membership.changed_by=request.user; membership.reason='Membership removed by administrator'; membership.save(update_fields=['status','archived_at','changed_by','reason','updated_at'])
                for programme in programmes:
                    membership = existing.get(programme.id)
                    if membership:
                        membership.status='active'; membership.archived_at=None; membership.changed_by=request.user; membership.reason='Membership restored/assigned by administrator'; membership.save(update_fields=['status','archived_at','changed_by','reason','updated_at'])
                    else:
                        ProgrammeMembership.objects.create(user=target,programme=programme,assigned_by=request.user,changed_by=request.user)
                if target_profile.programme_id not in programme_ids:
                    target_profile.programme=programmes[0]
                    new_progress=ProgrammeMemberProgress.objects.filter(profile=target_profile,programme=programmes[0]).first()
                    target_profile.current_xp=new_progress.current_xp if new_progress else 0
                    target_profile.lifetime_xp=new_progress.lifetime_xp if new_progress else 0
                    target_profile.group_xp=new_progress.group_xp if new_progress else 0
                    target_profile.level=new_progress.level if new_progress else 1
                    target_profile.streak=new_progress.streak if new_progress else 0
                    target_profile.attendance_days=new_progress.attendance_days if new_progress else None
                    target_profile.save(update_fields=['programme','current_xp','lifetime_xp','group_xp','level','streak','attendance_days','updated_at'])
                AuditLog.objects.create(actor=request.user,action='programme_memberships_updated',target=str(target.profile.id),detail={'programmeIds':programme_ids})
            return ok({'ok':True,'programmeIds':programme_ids})
        try:
            programme = Programme.objects.get(id=int(body.get('programmeId')))
            membership = ProgrammeMembership.objects.get(user=target,programme=programme)
        except (TypeError,ValueError,Programme.DoesNotExist,ProgrammeMembership.DoesNotExist):
            return ok({'detail':'Membership not found.'},404)
        if body.get('action') == 'archive_membership':
            if target.profile.programme_id == programme.id:
                return ok({'detail':'Select another default programme before archiving this membership.'},400)
            membership.status='archived'; membership.archived_at=timezone.now(); membership.changed_by=request.user; membership.reason=str(body.get('reason','Archived by administrator'))[:240]
        else:
            if not programme.active or programme.status != 'active': return ok({'detail':'Archived programmes cannot be restored to active membership.'},400)
            membership.status='active'; membership.archived_at=None; membership.changed_by=request.user; membership.reason=str(body.get('reason','Restored by administrator'))[:240]
        membership.save(update_fields=['status','archived_at','changed_by','reason','updated_at'])
        AuditLog.objects.create(actor=request.user,programme=programme,action='programme_membership_archived' if membership.status=='archived' else 'programme_membership_restored',target=str(target.profile.id),detail={'userId':target.id,'programmeId':programme.id,'reason':membership.reason})
        return ok({'ok':True,'status':membership.status,'programmeId':programme.id})

    if body.get('action') == 'reassign_programme':
        if actor.role != 'admin':
            return ok({'detail':'Only administrators can reassign programme membership.'},403)
        if body.get('confirmResetPoints') is not True:
            return ok({'detail':'Explicit confirmation is required because all points across every programme will be permanently deleted.'},400)
        try:
            target = User.objects.select_related('profile').get(id=int(body.get('userId')), profile__role__in=['youth', 'worker'])
            destination = Programme.objects.get(id=int(body.get('programmeId')), active=True, status='active')
        except (TypeError, ValueError, User.DoesNotExist, Programme.DoesNotExist):
            return ok({'detail':'Select a valid account and active destination programme.'},404)
        with transaction.atomic():
            profile = Profile.objects.select_for_update().get(pk=target.profile.id)
            old_programme_id = profile.programme_id
            if old_programme_id == destination.id:
                return ok({'ok':True,'programmeId':destination.id,'detail':'Account is already assigned to this programme.'})
            if old_programme_id:
                old_programme = Programme.objects.select_for_update().filter(pk=old_programme_id).first()
                AttendanceSession.objects.filter(programme_id=old_programme_id, created_by=target, active=True).update(active=False)
                GroupMembership.objects.filter(profile=profile, group__programme_id=old_programme_id, status__in=['active','inactive'], left_at__isnull=True).update(status='transferred',left_at=timezone.now(),changed_by=request.user,reason='Programme reassignment')
                profile.groups.remove(*list(profile.groups.filter(programme_id=old_programme_id)))
                ProgrammeMembership.objects.filter(user=target,programme_id=old_programme_id).update(status='archived',archived_at=timezone.now(),changed_by=request.user,reason='Reassigned; all points permanently deleted')
            # The user explicitly confirmed a complete points reset. Remove every
            # programme ledger, request and mutable progress row, while retaining
            # attendance and group-membership history for read-only audit purposes.
            affected_group_ids=list(GroupXPContribution.objects.filter(transaction__target=profile).values_list('group_id',flat=True).distinct())
            GroupXPContribution.objects.filter(transaction__target=profile).delete()
            XPTransaction.objects.filter(target=profile).delete()
            # Keep game performance history, but do not leave stale XP-awarded
            # figures after the player's points ledger has been reset.
            GameAttempt.objects.filter(profile=profile).exclude(xp_awarded=0).update(xp_awarded=0)
            PointAwardRequest.objects.filter(target=profile).delete()
            PublicPointRequest.objects.filter(target=profile).delete()
            ProfileBadge.objects.filter(profile=profile).delete()
            ProgrammeMemberProgress.objects.filter(profile=profile).delete()
            DailyLogin.objects.filter(profile=profile).delete()
            LoginStreakAward.objects.filter(profile=profile).delete()
            for group in Group.objects.filter(id__in=affected_group_ids):
                contribution_total=GroupXPContribution.objects.filter(group=group).aggregate(total=Sum('amount'))['total'] or 0
                group.xp=max(0,int(group.historical_xp or 0)+int(contribution_total))
                group.save(update_fields=['xp'])
            destination_membership, _ = ProgrammeMembership.objects.get_or_create(user=target,programme=destination,defaults={'assigned_by':request.user,'changed_by':request.user})
            destination_membership.status='active'; destination_membership.archived_at=None; destination_membership.changed_by=request.user; destination_membership.reason='Reassigned by administrator'; destination_membership.save(update_fields=['status','archived_at','changed_by','reason','updated_at'])
            profile.programme = destination
            profile.attendance_days = None
            profile.streak = 0
            profile.current_xp = 0
            profile.lifetime_xp = 0
            profile.group_xp = 0
            profile.level = 1
            profile.save(update_fields=['programme','attendance_days','streak','current_xp','lifetime_xp','group_xp','level','updated_at'])
            if profile.role == 'youth':
                ProgrammeMemberProgress.objects.create(profile=profile,programme=destination)
            AuditLog.objects.create(actor=request.user,programme=destination,action='profile_reassigned_programme',target=str(profile.id),detail={'fromProgrammeId':old_programme_id,'toProgrammeId':destination.id,'allProgrammePointsDeleted':True,'attendanceHistoryRetained':True})
        return ok({'ok':True,'programmeId':destination.id,'allProgrammePointsDeleted':True,'attendanceHistoryRetained':True})
    if body.get('action') in {'set_access','delete'}:
        if actor.role != 'admin':
            return ok({'detail':'Only administrators can change account-wide access or delete accounts.'},403)
        try: target=User.objects.select_related('profile').get(id=int(body.get('userId'))) if actor.role=='admin' else User.objects.select_related('profile').get(id=int(body.get('userId')),programme_memberships__programme=active_programme_for(actor),programme_memberships__status='active')
        except (TypeError,ValueError,User.DoesNotExist,Profile.DoesNotExist): return ok({'detail':'Account not found'},404)
        if target.id==request.user.id: return ok({'detail':'You cannot change your own account access here'},400)
        target_profile=target.profile
        if actor.role=='worker' and target_profile.role!='youth':
            return ok({'detail':'Youth workers can only manage player accounts'},403)
        if body.get('action')=='set_access':
            active=bool(body.get('active'))
            if target_profile.role=='admin' and not active and User.objects.filter(is_active=True,profile__role='admin',profile__programme=target_profile.programme).exclude(id=target.id).count()==0:
                return ok({'detail':'The programme must retain at least one active admin'},400)
            target.is_active=active; target.save(update_fields=['is_active'])
            if active:
                GroupMembership.objects.filter(profile=target_profile,status='inactive',left_at__isnull=True).update(status='active',changed_by=request.user,reason='Account reactivated')
            else:
                GroupMembership.objects.filter(profile=target_profile,status='active',left_at__isnull=True).update(status='inactive',changed_by=request.user,reason='Account deactivated')
                RefreshToken.objects.filter(user=target,revoked_at__isnull=True).update(revoked_at=timezone.now())
            AuditLog.objects.create(actor=request.user,action='account_access_changed',target=str(target.id),detail={'active':active,'role':target_profile.role})
            return ok({'ok':True,'isActive':active})
        if target_profile.role=='admin' and User.objects.filter(is_active=True,profile__role='admin',profile__programme=target_profile.programme).exclude(id=target.id).count()==0:
            return ok({'detail':'The programme must retain at least one active admin'},400)
        previous_username=target.username
        target.is_active=False; target.save(update_fields=['is_active'])
        GroupMembership.objects.filter(profile=target_profile,status='active',left_at__isnull=True).update(status='inactive',changed_by=request.user,reason='Account deactivated')
        target_profile.deletion_requested=False; target_profile.save(update_fields=['deletion_requested'])
        RefreshToken.objects.filter(user=target,revoked_at__isnull=True).update(revoked_at=timezone.now())
        AuditLog.objects.create(actor=request.user,action='account_deleted',target=str(target.id),detail={'previousUsername':previous_username,'role':target_profile.role,'softDelete':True})
        return ok({'ok':True,'isActive':False})
    username=str(body.get('username','')).strip(); password=str(body.get('password','')); gamertag=str(body.get('gamertag','Explorer')).strip()[:40] or 'Explorer'; role=str(body.get('role','youth'))
    allowed={'youth'} if actor.role=='worker' else {'youth','worker','admin'}
    if role not in allowed:return ok({'detail':'This role cannot be created by your account'},403)
    if len(username)<3 or len(username)>150 or len(password)<10:
        return ok({'detail':'Username must be 3–150 characters and password at least 10 characters'},400)
    if User.objects.filter(username__iexact=username).exists():return ok({'detail':'Username already exists'},409)
    programme=active_programme_for(actor)
    if not programme:return ok({'detail':'No active programme'},400)
    raw_programme_ids = body.get('programmeIds') if actor.role == 'admin' else [programme.id]
    if not isinstance(raw_programme_ids,list) or not raw_programme_ids:
        return ok({'detail':'Select at least one programme for this account.'},400)
    try: programme_ids = list(dict.fromkeys(safe_int(x,minimum=1) for x in raw_programme_ids))
    except ValueError: return ok({'detail':'Invalid programme selection.'},400)
    programmes = list(Programme.objects.filter(id__in=programme_ids,active=True,status='active').order_by('name','id'))
    if len(programmes) != len(programme_ids): return ok({'detail':'One or more selected programmes are unavailable.'},400)
    if actor.role == 'worker' and programme.id not in programme_ids:
        return ok({'detail':'Youth workers can only assign accounts to their active programme.'},403)
    programme = next((x for x in programmes if x.id == programme.id), programmes[0])
    avatar=str(body.get('avatar','orbit')).strip()[:40]
    allowed_avatars={'orbit','comet','rocket','star','moon','wave','alex','ben','charlie','daniel','ethan','finley','george','henry','jack','logan','ava','bella','chloe','daisy','ella','freya','grace','holly','isabella','sophie'}
    if avatar not in allowed_avatars:return ok({'detail':'Avatar not available'},400)
    try:
        # Keep the account, profile, memberships and audit record in one commit.
        # The database uniqueness constraint remains the final guard against two
        # simultaneous requests creating the same username.
        with transaction.atomic():
            user=User.objects.create_user(username=username,password=password,is_active=True,is_staff=(role=='admin'))
            Profile.objects.create(user=user,role=role,gamertag=gamertag,programme=programme,avatar=avatar,must_change_password=True)
            ProgrammeMembership.objects.bulk_create([ProgrammeMembership(user=user,programme=instance,assigned_by=request.user,changed_by=request.user) for instance in programmes])
            AuditLog.objects.create(actor=request.user,programme=programme,action='account_created',target=str(user.id),detail={'role':role,'programmeIds':programme_ids})
    except IntegrityError:
        # Most commonly a concurrent account creation won the username race.
        if User.objects.filter(username__iexact=username).exists():
            return ok({'detail':'Username already exists'},409)
        return ok({'detail':'The account could not be created because of a data conflict. Please retry.'},409)
    return ok({'userId':user.id,'username':username,'gamertag':gamertag,'role':role,'programmeIds':programme_ids},201)

@require_http_methods(["GET","POST"])
def staff_groups(request):
    actor=require_role(request,['worker','admin'])
    if not actor:return ok({'detail':'Forbidden'},403)
    programme=active_programme_for(actor)
    if not programme and actor.role != 'admin':return ok({'detail':'No active programme'},400)
    if request.method=='GET':
        items=[]
        # Workers may only see groups in their currently selected programme.
        # Admins retain the cross-programme overview.
        group_queryset = Group.objects.all() if actor.role == 'admin' else Group.objects.filter(programme=programme)
        for g in group_queryset.prefetch_related('members','programme').order_by('programme__name','name'):
            member_qs=g.members.filter(id__in=profiles_in_programme(g.programme,include_inactive=True).values('id'))
            active_member_qs=member_qs.filter(user__is_active=True)
            member_ids=list(member_qs.values_list('id',flat=True))
            # Keep collective milestone XP on its immutable group ledger; the
            # per-member average below uses current programme balances.
            eligible_qs=member_qs if g.include_inactive_members else active_member_qs
            eligible_people=list(eligible_qs.only('id', 'current_xp', 'programme_id'))
            eligible_count=len(eligible_people)
            contribution_total=GroupXPContribution.objects.filter(group=g).aggregate(total=Sum('amount'))['total'] or 0
            total=max(0,int(g.historical_xp or 0)+int(contribution_total))
            if g.xp != total:
                Group.objects.filter(pk=g.pk).update(xp=total)
                g.xp=total
            progress_by_profile = dict(ProgrammeMemberProgress.objects.filter(
                programme=g.programme, profile_id__in=[person.id for person in eligible_people]
            ).values_list('profile_id', 'current_xp'))
            scoring_xp=max(0,sum(
                int(progress_by_profile.get(person.id, person.current_xp if person.programme_id == g.programme_id else 0) or 0)
                for person in eligible_people
            ))
            average_xp=round(scoring_xp/eligible_count,2) if eligible_count else 0
            tiers=g.tier_targets if isinstance(g.tier_targets,list) else []
            valid_tiers=sorted([x for x in tiers if isinstance(x,dict) and str(x.get('name','')).strip() and str(x.get('xp','')).isdigit() and int(x.get('xp',0))>0],key=lambda x:int(x['xp']))
            next_tier=next((x for x in valid_tiers if total<int(x['xp'])),None)
            items.append({'id':g.id,'name':g.name,'canEdit':actor.role=='admin' or (programme and g.programme_id==programme.id),'programmeId':g.programme_id,'programmeName':g.programme.name,'xp':total,'memberIds':member_ids,'memberNames':list(member_qs.values_list('gamertag',flat=True)),'activeMemberCount':active_member_qs.count(),'eligibleMembers':eligible_count,'averageXpPerMember':average_xp,'scoringXp':scoring_xp,'includeInactiveMembers':g.include_inactive_members,'tierTargets':valid_tiers,'nextTier':next_tier,'pointsToNext':max(0,int(next_tier['xp'])-total) if next_tier else 0,'progressPercent':min(100,round(total*100/int(next_tier['xp']))) if next_tier else 100})
        return ok({'items':items,'groupScoringConfig':programme.group_scoring_config if programme else {}})
    body=parse_json(request) or {}
    if body.get('action') == 'rename':
        try: group_id=safe_int(body.get('groupId'),minimum=1)
        except ValueError: return ok({'detail':'Invalid group'},400)
        group=(Group.objects.filter(pk=group_id).first() if actor.role=='admin' else Group.objects.filter(pk=group_id,programme=programme).first())
        if not group: return ok({'detail':'Group not found'},404)
        new_name=str(body.get('name','')).strip()
        if not new_name: return ok({'detail':'Group name is required'},400)
        if len(new_name)>120: return ok({'detail':'Group name must be 120 characters or fewer'},400)
        with transaction.atomic():
            group=Group.objects.select_for_update().get(pk=group.pk)
            previous_name=group.name
            if previous_name == new_name: return ok({'ok':True,'id':group.id,'name':group.name,'unchanged':True})
            group.name=new_name
            group.save(update_fields=['name'])
            AuditLog.objects.create(actor=request.user,programme=group.programme,action='group_renamed',target=str(group.id),detail={'previousName':previous_name,'newName':new_name})
        group.programme.save(update_fields=['updated_at'])
        return ok({'ok':True,'id':group.id,'name':group.name})
    if not programme:return ok({'detail':'Select an active programme before creating a group'},400)
    name=str(body.get('name','')).strip()[:120]
    if not name:return ok({'detail':'Group name is required'},400)
    ids=body.get('memberIds',[]) or []
    if not isinstance(ids,list):return ok({'detail':'Member selection must be a list'},400)
    try: ids=[safe_int(x,minimum=1) for x in ids]
    except ValueError:return ok({'detail':'Member selection contains an invalid player id'},400)
    members=profiles_in_programme(programme).filter(id__in=ids)
    group=Group.objects.create(name=name,programme=programme); group.members.set(members)
    GroupMembership.objects.filter(group=group,status='active',profile__in=members).update(changed_by=request.user)
    group.xp=0
    group.save(update_fields=['xp'])
    AuditLog.objects.create(actor=request.user,action='group_created',target=str(group.id),detail={'memberIds':list(members.values_list('id',flat=True))})
    programme.save(update_fields=['updated_at'])
    return ok({'id':group.id,'name':group.name,'memberIds':list(members.values_list('id',flat=True))},201)

@require_http_methods(["GET", "POST"])
def staff_group_progress(request):
    actor=require_role(request,['worker','admin'])
    if not actor:return ok({'detail':'Forbidden'},403)
    programme=active_programme_for(actor)
    if not programme and actor.role != 'admin':return ok({'detail':'No active programme'},400)
    if request.method=='GET':
        # Reuse the canonical list calculation, including exact ledger totals.
        return staff_groups(request)
    body=parse_json(request) or {}
    try: group_id=safe_int(body.get('groupId'),minimum=1)
    except ValueError:return ok({'detail':'Invalid group'},400)
    group=(Group.objects.filter(pk=group_id).first() if actor.role=='admin' else Group.objects.filter(pk=group_id,programme=programme).first())
    if not group:return ok({'detail':'Group not found'},404)
    tiers=body.get('tiers')
    if not isinstance(tiers,list) or len(tiers)>20:return ok({'detail':'Provide up to 20 tier targets'},400)
    cleaned=[]; seen=set()
    for item in tiers:
        if not isinstance(item,dict):return ok({'detail':'Each tier must be an object'},400)
        name=str(item.get('name','')).strip()[:80]
        try: threshold=safe_int(item.get('xp'),minimum=1,maximum=100000000)
        except ValueError:return ok({'detail':'Tier XP must be a positive whole number'},400)
        if not name:return ok({'detail':'Each tier needs a name'},400)
        if threshold in seen:return ok({'detail':'Tier thresholds must be unique'},400)
        seen.add(threshold);cleaned.append({'name':name,'xp':threshold,'prize':str(item.get('prize','')).strip()[:160]})
    group.tier_targets=sorted(cleaned,key=lambda x:x['xp']);group.save(update_fields=['tier_targets'])
    # If targets are configured after a group has already passed them, unlock them immediately.
    for tier in group.tier_targets:
        if int(tier['xp']) <= int(group.xp or 0):
            unlock,created=GroupTierUnlock.objects.get_or_create(group=group,threshold=int(tier['xp']),defaults={'tier_name':tier['name'],'prize':tier['prize']})
            if created:
                prize_text=f" Prize: {unlock.prize}." if unlock.prize else ''
                for member in group.members.filter(id__in=profiles_in_programme(group.programme).filter(user__is_active=True).values('id')):
                    create_notification(profile=member,title=f"{group.name} unlocked {unlock.tier_name}!",body=f"Your group reached {unlock.threshold:,} XP.{prize_text}",kind='reward',url='/rewards')
    AuditLog.objects.create(actor=request.user,programme=group.programme,action='group_tiers_updated',target=str(group.id),detail={'tiers':group.tier_targets})
    return ok({'ok':True,'tiers':group.tier_targets})

@require_http_methods(["POST"])
def assign_group_members(request):
    actor=require_role(request,['worker','admin'])
    if not actor:return ok({'detail':'Forbidden'},403)
    body=parse_json(request) or {}
    try: group_id=safe_int(body.get('groupId'),minimum=1)
    except ValueError:return ok({'detail':'Invalid group'},400)
    group=(Group.objects.filter(id=group_id).first() if actor.role=='admin' else Group.objects.filter(id=group_id,programme=active_programme_for(actor)).first())
    if not group:return ok({'detail':'Group not found'},404)
    member_ids=body.get('memberIds') or []
    if not isinstance(member_ids,list):return ok({'detail':'Member selection must be a list'},400)
    try: member_ids=[safe_int(x,minimum=1) for x in member_ids]
    except ValueError:return ok({'detail':'Member selection contains an invalid player id'},400)
    include_inactive_members=body.get('includeInactiveMembers', group.include_inactive_members)
    change_reason=str(body.get('reason','')).strip()[:240]
    if not isinstance(include_inactive_members, bool):
        return ok({'detail':'Include inactive members must be true or false'},400)
    with transaction.atomic():
        group=Group.objects.select_for_update().get(pk=group.pk)
        if group.include_inactive_members != include_inactive_members:
            GroupScoringPolicyHistory.objects.create(
                group=group, include_inactive_members=include_inactive_members, changed_by=request.user,
            )
        group.include_inactive_members=include_inactive_members
        previous_ids=set(group.members.filter(role='youth').values_list('id',flat=True))
        members=profiles_in_programme(group.programme,include_inactive=True).filter(id__in=member_ids).filter(Q(user__is_active=True)|Q(id__in=previous_ids))
        current_ids=set(members.values_list('id',flat=True))
        removed_ids=previous_ids-current_ids
        if removed_ids:
            for removed_id in removed_ids:
                has_other_group = Profile.objects.filter(
                    pk=removed_id, groups__programme=group.programme,
                ).exclude(groups=group).exists()
                GroupMembership.objects.filter(group=group,profile_id=removed_id,status__in=['active','inactive']).update(
                    status='transferred' if has_other_group else 'withdrawn',
                    left_at=timezone.now(), changed_by=request.user,
                    reason=change_reason or ('Transferred to another group' if has_other_group else 'Removed from group by staff'),
                )
        group.members.set(members)
        GroupMembership.objects.filter(group=group,status='active',profile_id__in=current_ids,changed_by__isnull=True).update(changed_by=request.user)
        if change_reason:
            GroupMembership.objects.filter(group=group,status='active',profile_id__in=current_ids).update(reason=change_reason)
        # Recompute only from the group's own immutable contribution ledger.
        contribution_total=GroupXPContribution.objects.filter(group=group).aggregate(total=Sum('amount'))['total'] or 0
        group.xp=max(0,int(group.historical_xp or 0)+int(contribution_total))
        group.save(update_fields=['xp','include_inactive_members'])
    group.programme.save(update_fields=['updated_at'])
    newly_added=members.exclude(id__in=previous_ids)
    for member in newly_added: create_notification(profile=member,title='Group updated',body=f'You are now in {group.name}.',kind='group',url='/')
    AuditLog.objects.create(actor=request.user,programme=group.programme,action='group_membership_updated',target=str(group.id),detail={'addedProfileIds':list(newly_added.values_list('id',flat=True)),'removedProfileIds':sorted(removed_ids),'includeInactiveMembers':include_inactive_members,'reason':change_reason})
    return ok({'ok':True,'memberIds':list(members.values_list('id',flat=True)),'notifiedCount':newly_added.count()})

@require_http_methods(["GET","POST"])
def staff_rewards(request):
    actor=require_role(request,['worker','admin'])
    if not actor:return ok({'detail':'Forbidden'},403)
    if request.method=='GET':
        programme=active_programme_for(actor)
        rewards=list(Reward.objects.filter(programme=programme,active=True).values('id','name','description','start_at','end_at','awards','fallback_xp'))
        assignment_rows=list(RewardAssignment.objects.filter(active=True,reward__programme=programme).select_related('reward','target_group','target_profile').order_by('reward_id','id'))
        groups=list(Group.objects.filter(programme=programme).prefetch_related('members').order_by('name'))
        youth=list(profiles_in_programme(programme).values('id','gamertag','avatar'))
        assignment_items=[]
        covered_profiles=set()
        active_group_assignments=[a for a in assignment_rows if a.target_group_id]
        for a in active_group_assignments:
            member_list=[m for m in a.target_group.members.all() if m.role=='youth' and ProgrammeMembership.objects.filter(user_id=m.user_id,programme=programme,status='active').exists() and m.user.is_active]
            member_ids={m.id for m in member_list}
            if not member_ids: continue
            assignment_items.append({'id':a.id,'reward_id':a.reward_id,'target_group_id':a.target_group_id,'target_profile_id':None,'playerCount':len(member_ids),'assignmentIds':[a.id]})
            covered_profiles.update((a.reward_id,pid) for pid in member_ids)
        for a in assignment_rows:
            if a.target_group_id or (a.target_profile_id and (a.reward_id,a.target_profile_id) in covered_profiles): continue
            assignment_items.append({'id':a.id,'reward_id':a.reward_id,'target_group_id':None,'target_profile_id':a.target_profile_id,'playerCount':1,'assignmentIds':[a.id]})
        group_payload=[{'id':g.id,'name':g.name,'memberCount':sum(1 for m in g.members.all() if m.role=='youth' and ProgrammeMembership.objects.filter(user_id=m.user_id,programme=programme,status='active').exists() and m.user.is_active)} for g in groups]
        fulfillment_qs=RewardFulfillment.objects.filter(
            claim__reward__programme=programme,
            claim__award_type__in=['physical','voucher','qr','text','other'],
        ).select_related('claim','claim__reward','claim__profile','fulfilled_by')
        fulfillment_fields=(
            'id','status','notes','fulfilled_at','created_at','claim_id',
            'claim__award_name','claim__award_type','claim__award_value','claim__amount',
            'claim__reward__name','claim__profile__id','claim__profile__gamertag',
        )
        pending_fulfillments=fulfillment_qs.filter(status='pending').count()
        fulfilled_fulfillments=fulfillment_qs.filter(status='fulfilled').count()
        fulfillment_params=request.GET
        paginated=any(key in fulfillment_params for key in ('fulfillmentStatus','fulfillmentPage','fulfillmentLimit'))
        if paginated:
            status=str(fulfillment_params.get('fulfillmentStatus','')).strip().lower()
            filtered_qs=fulfillment_qs.filter(status=status) if status in {'pending','fulfilled'} else fulfillment_qs
            try: page=max(1,int(fulfillment_params.get('fulfillmentPage',1) or 1))
            except (TypeError,ValueError): page=1
            try: limit=max(1,min(50,int(fulfillment_params.get('fulfillmentLimit',10) or 10)))
            except (TypeError,ValueError): limit=10
            total=filtered_qs.count()
            total_pages=max(1,(total+limit-1)//limit)
            if page>total_pages: page=total_pages
            start=(page-1)*limit
            fulfillments=list(filtered_qs.order_by('-created_at','-id')[start:start+limit].values(*fulfillment_fields))
            fulfillment_meta={'page':page,'pageSize':limit,'total':total,'totalPages':total_pages,'hasMore':page<total_pages,'status':status or 'all'}
        else:
            fulfillments=list(fulfillment_qs.order_by('-created_at')[:200].values(*fulfillment_fields))
            fulfillment_meta={'page':1,'pageSize':len(fulfillments),'total':pending_fulfillments+fulfilled_fulfillments,'totalPages':1,'hasMore':False,'status':'all'}
        fulfillment_meta.update({'pending':pending_fulfillments,'fulfilled':fulfilled_fulfillments})
        return ok({
            'items':rewards,'assignments':assignment_items,'groups':group_payload,'youth':youth,
            'fulfillments':fulfillments,'fulfillmentMeta':fulfillment_meta,
            'fulfillmentCounts':{'pending':pending_fulfillments,'fulfilled':fulfilled_fulfillments},
        })
    body=parse_json(request) or {}
    if body.get('action')=='assignment_players':
        try:
            assignment=RewardAssignment.objects.select_related('reward','target_group','target_profile').get(
                pk=int(body.get('assignmentId')), reward__programme=active_programme_for(actor), active=True
            )
        except (TypeError,ValueError,RewardAssignment.DoesNotExist):
            return ok({'detail':'Assignment not found'},404)
        if assignment.target_group_id:
            names=list(assignment.target_group.members.filter(
                role='youth', programme=active_programme_for(actor), user__is_active=True
            ).order_by('gamertag').values_list('gamertag',flat=True))
        elif assignment.target_profile_id:
            names=[assignment.target_profile.gamertag]
        else:
            names=[]
        return ok({'assignmentId':assignment.id,'playerCount':len(names),'players':names})
    if body.get('action')=='fulfill':
        try: fulfillment=RewardFulfillment.objects.select_related('claim','claim__reward','claim__profile').get(pk=int(body.get('fulfillmentId')),claim__reward__programme=active_programme_for(actor),claim__award_type__in=['physical','voucher','qr','text','other'])
        except (TypeError,ValueError,RewardFulfillment.DoesNotExist): return ok({'detail':'Reward transaction not found'},404)
        if fulfillment.status=='fulfilled': return ok({'detail':'This reward is already marked as fulfilled'},409)
        fulfillment.status='fulfilled'; fulfillment.fulfilled_by=request.user; fulfillment.fulfilled_at=timezone.now(); fulfillment.notes=str(body.get('notes','')).strip()[:240]; fulfillment.save(update_fields=['status','fulfilled_by','fulfilled_at','notes'])
        AuditLog.objects.create(actor=request.user,action='reward_fulfilled',target=str(fulfillment.claim_id),detail={'award':fulfillment.claim.award_name,'profileId':fulfillment.claim.profile_id})
        if fulfillment.claim.award_type in {'qr','text'}:
            body_text=f'{fulfillment.claim.award_name} is ready to view in Rewards.'
        else:
            body_text=f'{fulfillment.claim.award_name} has been marked as handed over.'
        create_notification(
            profile=fulfillment.claim.profile,title='Prize approved',body=body_text,
            kind='reward',url='/rewards',
        )
        return ok({'ok':True,'status':'fulfilled'})
    if body.get('action')=='update':
        try: reward=Reward.objects.get(pk=int(body.get('rewardId')),programme=active_programme_for(actor),active=True)
        except (TypeError,ValueError,Reward.DoesNotExist): return ok({'detail':'Scratch card not found'},404)
        name=str(body.get('name',reward.name)).strip()[:120]
        awards=body.get('awards',[])
        if not name or not isinstance(awards,list) or not awards:return ok({'detail':'A scratch card needs a name and at least one award'},400)
        old=list(reward.awards) if isinstance(reward.awards,list) else []
        clean=[]
        for i,a in enumerate(awards[:30]):
            if not isinstance(a,dict): continue
            an=str(a.get('name','')).strip()[:120]
            atype=str(a.get('type','xp')).strip().lower()
            if atype not in {'xp','physical','voucher','other'}: atype='other'
            if not an and atype != 'xp': continue
            if not an: an='XP points'
            try: quantity=max(1,int(str(a.get('quantity',1)).lstrip('0') or '1'))
            except (TypeError,ValueError): quantity=1
            try: weight=max(1,int(str(a.get('weightage',a.get('weight',1))).lstrip('0') or '1'))
            except (TypeError,ValueError): weight=1
            try: amount=max(0,int(str(a.get('xp',a.get('value',0))).lstrip('0') or '0'))
            except (TypeError,ValueError): amount=0
            value=str(a.get('value',amount if atype=='xp' else '')).strip()[:160]
            previous=old[i] if i < len(old) and isinstance(old[i],dict) else {}
            previous_qty=max(1,int(previous.get('quantity',quantity) or quantity))
            previous_remaining=max(0,int(previous.get('remaining',previous_qty) or 0))
            consumed=max(0,previous_qty-previous_remaining)
            remaining=max(0,quantity-consumed)
            clean.append({'name':an,'type':atype,'value':value,'xp':amount if atype=='xp' else 0,'quantity':quantity,'remaining':remaining,'weightage':weight,'available':bool(a.get('available',True))})
        if not clean:return ok({'detail':'Add at least one valid award'},400)
        def _reward_dt_update(value, fallback):
            if value in (None,''): return fallback
            if str(value).strip().upper()=='NOW': return timezone.now()
            parsed=timezone.datetime.fromisoformat(str(value).replace('Z','+00:00'))
            return timezone.make_aware(parsed, timezone.get_current_timezone()) if timezone.is_naive(parsed) else parsed
        try:
            start_at=_reward_dt_update(body.get('startAt'),reward.start_at)
            end_at=None if body.get('noExpiry') is True else _reward_dt_update(body.get('endAt'),reward.end_at)
            if end_at and start_at and end_at<=start_at:return ok({'detail':'End date/time must be after start date/time'},400)
        except Exception:return ok({'detail':'Invalid reward date/time'},400)
        try: fallback_xp=max(0,int(str(body.get('fallbackXp',reward.fallback_xp)).lstrip('0') or '0'))
        except (TypeError,ValueError): fallback_xp=int(reward.fallback_xp or 0)
        reward.name=name; reward.description=str(body.get('description',reward.description)).strip()[:240]; reward.start_at=start_at; reward.end_at=end_at; reward.awards=clean; reward.fallback_xp=fallback_xp
        reward.save(update_fields=['name','description','start_at','end_at','awards','fallback_xp'])
        AuditLog.objects.create(actor=request.user,action='scratch_card_reconfigured',target=str(reward.id),detail={'awardCount':len(clean)})
        active_programme_for(actor).save(update_fields=['updated_at'])
        return ok({'ok':True,'id':reward.id})
    if body.get('action')=='delete':
        try: reward=Reward.objects.get(pk=int(body.get('rewardId')),programme=active_programme_for(actor),active=True)
        except (TypeError,ValueError,Reward.DoesNotExist): return ok({'detail':'Scratch card not found'},404)
        reward_id=reward.id
        reward.active=False
        reward.save(update_fields=['active'])
        RewardAssignment.objects.filter(reward=reward,active=True).update(active=False)
        AuditLog.objects.create(actor=request.user,action='scratch_card_deleted',target=str(reward_id),detail={'softDelete':True})
        active_programme_for(actor).save(update_fields=['updated_at'])
        return ok({'ok':True})
    if body.get('action')=='assign':
        try:
            reward_id=int(body.get('rewardId'))
            target_id=int(body.get('targetId'))
        except (TypeError,ValueError):
            return ok({'detail':'Choose a valid scratch card and target'},400)

        programme=active_programme_for(actor)
        target_type=str(body.get('targetType','group'))

        if target_type=='group':
            target=Group.objects.filter(pk=target_id,programme=programme).first()
            if not target:
                return ok({'detail':'Group not found'},404)
            members=list(target.members.filter(
                id__in=profiles_in_programme(programme).filter(user__is_active=True).values('id')
            ))
            if not members:
                return ok({'detail':'This group has no active young people to receive the scratch card.'},400)

        elif target_type=='youth':
            target=profiles_in_programme(programme).filter(pk=target_id).first()
            if not target:
                return ok({'detail':'Young person not found'},404)
            members=[target]

        else:
            return ok({'detail':'Invalid assignment target'},400)

        try:
            with transaction.atomic():
                locked_reward=Reward.objects.select_for_update().get(
                    pk=reward_id,programme=programme,active=True
                )

                # Retire every previous assignment, including the individual
                # records created for members of a previously assigned group.
                previous_ids=list(
                    RewardAssignment.objects.filter(
                        reward=locked_reward,active=True
                    ).values_list('id',flat=True)
                )
                if previous_ids:
                    RewardAssignment.objects.filter(
                        id__in=previous_ids
                    ).update(active=False)

                if target_type=='group':
                    assignment=RewardAssignment.objects.create(
                        reward=locked_reward,
                        target_group=target,
                        assigned_by=request.user,
                        awards_remaining=fresh_reward_inventory(locked_reward),
                        active=True,
                    )
                    for member in members:
                        RewardAssignment.objects.create(
                            reward=locked_reward,
                            target_profile=member,
                            assigned_by=request.user,
                            parent_assignment=assignment,
                            awards_remaining=fresh_reward_inventory(locked_reward),
                            active=True,
                        )
                        create_notification(
                            profile=member,
                            title='New reward available',
                            body=f'{locked_reward.name} is now available.',
                            kind='reward',
                            url='/rewards',
                        )
                else:
                    assignment=RewardAssignment.objects.create(
                        reward=locked_reward,
                        target_profile=target,
                        assigned_by=request.user,
                        awards_remaining=fresh_reward_inventory(locked_reward),
                        active=True,
                    )
                    create_notification(
                        profile=target,
                        title='New reward available',
                        body=f'{locked_reward.name} is now available.',
                        kind='reward',
                        url='/rewards',
                    )

                AuditLog.objects.create(
                    actor=request.user,
                    action='scratch_card_reassigned' if previous_ids else 'scratch_card_assigned',
                    target=str(locked_reward.id),
                    detail={
                        'assignmentId':assignment.id,
                        'targetType':target_type,
                        'targetId':target_id,
                        'updatedCount':len(members),
                        'deactivatedAssignmentIds':previous_ids,
                    },
                )

            programme.save(update_fields=['updated_at'])
            return ok({
                'assignmentId':assignment.id,
                'updatedCount':len(members),
                'reassigned':bool(previous_ids),
            },201)

        except Reward.DoesNotExist:
            return ok({'detail':'Scratch card not found'},404)

    if body.get('action')=='unassign':
        try: assignment=RewardAssignment.objects.select_related('target_group','reward').get(pk=int(body.get('assignmentId')),reward__programme=active_programme_for(actor),active=True)
        except (TypeError,ValueError,RewardAssignment.DoesNotExist): return ok({'detail':'Assignment not found'},404)
        assignment.active=False; assignment.save(update_fields=['active'])
        deactivated=[assignment.id]
        if assignment.target_group_id:
            linked_qs=RewardAssignment.objects.filter(
                reward=assignment.reward,active=True,parent_assignment=assignment,
            )
            child_ids=list(linked_qs.values_list('id',flat=True))
            deactivated += child_ids
            linked_qs.update(active=False)
        AuditLog.objects.create(actor=request.user,action='scratch_card_unassigned',target=str(assignment.reward_id),detail={'assignmentId':assignment.id,'deactivatedAssignmentIds':deactivated})
        active_programme_for(actor).save(update_fields=['updated_at'])
        return ok({'ok':True,'deactivatedCount':len(deactivated)})
    name=str(body.get('name','')).strip()[:120]
    awards=body.get('awards',[])
    if not name or not isinstance(awards,list) or not awards:return ok({'detail':'A scratch card needs a name and at least one award'},400)
    clean=[]
    for a in awards[:30]:
        if not isinstance(a,dict):continue
        an=str(a.get('name','')).strip()[:120]
        atype=str(a.get('type','xp')).strip().lower()
        if atype not in {'xp','physical','voucher','other'}: atype='other'
        if not an and atype != 'xp': continue
        if not an: an='XP points'
        try: amount=max(0,int(str(a.get('xp',a.get('value',0))).lstrip('0') or '0'))
        except (TypeError,ValueError): amount=0
        try: quantity=max(1,int(str(a.get('quantity',1)).lstrip('0') or '1'))
        except (TypeError,ValueError): quantity=1
        try: weight=max(1,int(str(a.get('weightage',a.get('weight',1))).lstrip('0') or '1'))
        except (TypeError,ValueError): weight=1
        value=str(a.get('value',amount if atype=='xp' else '')).strip()[:160]
        clean.append({'name':an,'type':atype,'value':value,'xp':amount if atype=='xp' else 0,'quantity':quantity,'remaining':quantity,'weightage':weight,'available':bool(a.get('available',True))})
    if not clean:return ok({'detail':'Add at least one valid award'},400)
    start_at=body.get('startAt') or 'NOW'
    end_at=None if body.get('noExpiry') is True else (body.get('endAt') or (timezone.now()+timedelta(hours=24)).isoformat())
    try:
        sa=timezone.now() if str(start_at).strip().upper()=='NOW' else timezone.datetime.fromisoformat(str(start_at).replace('Z','+00:00'))
        if timezone.is_naive(sa): sa=timezone.make_aware(sa,timezone.get_current_timezone())
        ea=None
        if end_at is not None:
            ea=timezone.datetime.fromisoformat(str(end_at).replace('Z','+00:00'))
            if timezone.is_naive(ea): ea=timezone.make_aware(ea,timezone.get_current_timezone())
        if sa < timezone.now().replace(second=0,microsecond=0): return ok({'detail':'Start date/time has already passed'},400)
        if ea is not None and ea<=sa: return ok({'detail':'End date/time must be after start date/time'},400)
    except Exception: return ok({'detail':'Invalid reward date/time'},400)

    try: fallback_xp=max(0,int(str(body.get('fallbackXp',0)).lstrip('0') or '0'))
    except (TypeError,ValueError): fallback_xp=0
    def _reward_dt(value):
        if value is None: return None
        if str(value).strip().upper()=='NOW': return timezone.now()
        raw=str(value).replace('Z','+00:00')
        parsed=timezone.datetime.fromisoformat(raw)
        return timezone.make_aware(parsed, timezone.get_current_timezone()) if timezone.is_naive(parsed) else parsed
    start_at=_reward_dt(start_at); end_at=_reward_dt(end_at)
    if start_at < timezone.now().replace(second=0,microsecond=0):
        start_at=timezone.now()
    r=Reward.objects.create(programme=active_programme_for(actor),name=name,description=str(body.get('description','')).strip()[:240],cost_xp=0,start_at=start_at,end_at=end_at,awards=clean,fallback_xp=fallback_xp,active=True)
    AuditLog.objects.create(actor=request.user,action='scratch_card_configured',target=str(r.id),detail={'awardCount':len(clean)})
    programme = active_programme_for(actor)
    programme.save(update_fields=['updated_at'])
    return ok({'id':r.id},201)

def _retire_game_assignment(assignment, actor, *, reason, previous_assignment_id=None):
    """Deactivate one lifecycle row while keeping its history intact."""
    if not assignment.active:
        return
    assignment.active = False
    assignment.save(update_fields=['active'])
    detail = {
        'gameId': assignment.game_id,
        'profileId': assignment.target_profile_id,
        'groupId': assignment.target_group_id,
        'reason': reason,
    }
    if previous_assignment_id is not None:
        detail['previousAssignmentId'] = previous_assignment_id
    AuditLog.objects.create(
        actor=actor,
        action='game_assignment_reassigned',
        target=str(assignment.id),
        detail=detail,
    )


def _create_game_assignment_lifecycle(
    actor, game, *, target_group=None, target_profile=None, due_at=None,
    reason='active_assignment_replaced',
):
    """Retire overlapping active assignments and create a fresh lifecycle.

    Callers must hold ``transaction.atomic()`` and lock the game row so two
    staff actions cannot race to create duplicate active assignments.
    """
    conflicts = {}
    if target_group is not None:
        for row in GameAssignment.objects.select_for_update().filter(
            game=game, active=True, target_group=target_group,
        ):
            conflicts[row.id] = row
        for row in GameAssignment.objects.select_for_update().filter(
            game=game, active=True, target_profile__isnull=False,
            target_profile__groups=target_group,
        ):
            conflicts[row.id] = row
    else:
        for row in GameAssignment.objects.select_for_update().filter(
            game=game, active=True, target_profile=target_profile,
        ):
            conflicts[row.id] = row
        # A direct assignment replaces any active group lifecycle that already
        # covers this player, so staff can assign the same game again after it
        # has been played without being blocked by an old group assignment.
        for row in GameAssignment.objects.select_for_update().filter(
            game=game, active=True, target_group__members=target_profile,
        ):
            conflicts[row.id] = row
    for existing in conflicts.values():
        _retire_game_assignment(existing, actor, reason=reason)
    return GameAssignment.objects.create(
        game=game,
        assigned_by=actor,
        target_group=target_group,
        target_profile=target_profile,
        due_at=due_at if due_at is not None else game.due_at,
        active=True,
    )


@require_http_methods(["GET", "POST"])
def game_assignments(request):
    actor = require_role(request, ['worker', 'admin'])
    if not actor:
        return ok({'detail': 'Forbidden'}, 403)
    programme = active_programme_for(actor)
    if not programme:
        return ok({'detail': 'No active programme'}, 400)

    def parse_game_datetime(value, required=False):
        if value in (None, ''):
            if required:
                raise ValueError('required')
            return None
        if str(value).strip().upper()=='NOW':
            return timezone.now()
        raw = str(value).strip().replace('Z', '+00:00')
        if 'T' in raw:
            date_part, time_part = raw.split('T', 1)
            if len(time_part) >= 4 and time_part[1] == ':':
                raw = f'{date_part}T0{time_part}'
        dt = timezone.datetime.fromisoformat(raw)
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.get_current_timezone())
        return dt

    if request.method == 'GET':
        games = list(Challenge.objects.filter(programme=programme).order_by('-active', '-start_at', '-id').values(
            'id','title','description','xp_reward','start_at','end_at','due_at','kind','shape','score_ranges','game_config','retries_per_player','scoring_policy','active'))
        groups = list(Group.objects.filter(programme=programme).values('id','name'))
        youth = list(profiles_in_programme(programme).values('id','gamertag','avatar'))
        assignments = list(GameAssignment.objects.filter(game__programme=programme).order_by('-active','-assigned_at','-id').values(
            'id','game_id','game__title','target_group_id','target_group__name','target_profile_id','target_profile__gamertag','due_at','assigned_at','active'))
        return ok({'games':games,'groups':groups,'youth':youth,'assignments':assignments})

    body = parse_json(request) or {}
    action = str(body.get('action','')).strip()

    if action in {'revoke_assignment','reassign_assignment'}:
        try:
            assignment = GameAssignment.objects.get(id=int(body.get('assignmentId')), game__programme=programme)
        except (TypeError,ValueError,GameAssignment.DoesNotExist):
            return ok({'detail':'Game assignment not found'},404)
        if action == 'revoke_assignment':
            if not assignment.active:
                return ok({'detail':'This assignment is already revoked'},400)
            assignment.active=False
            assignment.save(update_fields=['active'])
            AuditLog.objects.create(actor=request.user,action='game_assignment_revoked',target=str(assignment.id),detail={'gameId':assignment.game_id})
            return ok({'ok':True,'active':False})
        group = Group.objects.filter(id=body.get('groupId'),programme=programme).first() if body.get('groupId') else None
        profile = profiles_in_programme(programme).filter(id=body.get('profileId')).first() if body.get('profileId') else None
        if bool(group)==bool(profile):
            return ok({'detail':'Choose one group or one young person'},400)
        # A reassignment is a new assignment lifecycle. Keeping old rows inactive
        # preserves audit/history while the new row gets a fresh assigned_at
        # timestamp, so previously played rounds do not block reassignment and
        # earlier drawing submissions do not make the fresh game appear completed.
        with transaction.atomic():
            locked_assignment = GameAssignment.objects.select_for_update().get(pk=assignment.pk)
            game = Challenge.objects.select_for_update().get(pk=locked_assignment.game_id)
            if not game.active:
                game.active=True
                game.save(update_fields=['active'])
                AuditLog.objects.create(actor=request.user,action='game_restored',target=str(game.id),detail={'reason':'assignment_reactivated'})
            _retire_game_assignment(
                locked_assignment, request.user,
                reason='reassigned_to_new_lifecycle',
                previous_assignment_id=locked_assignment.id,
            )
            new_assignment = _create_game_assignment_lifecycle(
                request.user, game,
                target_group=group,
                target_profile=profile,
                due_at=body.get('dueAt') or locked_assignment.due_at or game.due_at,
                reason='reassigned_to_new_lifecycle',
            )
            AuditLog.objects.create(actor=request.user,action='game_assignment_reassigned',target=str(new_assignment.id),detail={
                'gameId':game.id,
                'previousAssignmentId':locked_assignment.id,
                'profileId':profile.id if profile else None,
                'groupId':group.id if group else None,
            })
        programme.save(update_fields=['updated_at'])
        return ok({'ok':True,'id':new_assignment.id,'previousAssignmentId':assignment.id,'active':True})

    if action == 'delete_game':
        try:
            game = Challenge.objects.get(id=int(body.get('gameId')),programme=programme)
        except (TypeError,ValueError,Challenge.DoesNotExist):
            return ok({'detail':'Game not found'},404)
        game.active=False
        game.assignments.filter(active=True).update(active=False)
        game.save(update_fields=['active'])
        AuditLog.objects.create(actor=request.user,action='game_deleted',target=str(game.id),detail={'title':game.title,'softDelete':True})
        programme.save(update_fields=['updated_at'])
        return ok({'ok':True,'active':False})

    game_id = body.get('gameId')
    creating = not game_id
    if creating:
        title=str(body.get('title','')).strip()[:120]; kind=str(body.get('kind','activity'))
        if not title or kind not in {'activity','drawing',*GAME_TYPES.keys()}: return ok({'detail':'Title and valid game type are required'},400)
        try: xp_reward=int(body.get('xpReward',100))
        except (TypeError,ValueError): xp_reward=100
        if xp_reward<0 or xp_reward>5000: return ok({'detail':'XP reward must be between 0 and 5000'},400)
        shape=str(body.get('shape','circle')).lower() if kind=='drawing' else 'circle'
        if shape not in {'circle','triangle','rectangle','pentagon','hexagon'}: return ok({'detail':'Unsupported drawing shape'},400)
        ranges=body.get('scoreRanges',[]) if kind in {'drawing',*GAME_TYPES.keys()} else []
        if not isinstance(ranges,list): return ok({'detail':'Score ranges must be a list'},400)
        clean_ranges=[]
        if kind == 'drawing':
            if not ranges:
                clean_ranges=DEFAULT_RANGES.copy()
            else:
                clean_ranges, ranges_error = validate_drawing_ranges(ranges)
                if ranges_error:
                    return ok({'detail':ranges_error},400)
        elif kind in GAME_TYPES:
            clean_ranges=[]
        try:
            start_at=parse_game_datetime(body.get('startAt')) or timezone.now(); end_at=parse_game_datetime(body.get('endAt')) or (start_at + timedelta(hours=24))
        except (ValueError,TypeError): return ok({'detail':'Invalid game date/time. Use a valid date and time.'},400)
        if start_at < timezone.now() - timedelta(minutes=2): return ok({'detail':'Start date/time has already passed'},400)
        if end_at<=start_at: return ok({'detail':'End date/time must be after the start date/time'},400)
        try: retries=max(1,min(20,int(body.get('retries',3))))
        except (TypeError,ValueError): retries=3
        scoring_policy=str(body.get('scoringPolicy','best')).lower()
        if scoring_policy not in {'best','last'}:
            return ok({'detail':'Scoring policy must be best or last'},400)
        game_config=body.get('gameConfig') if isinstance(body.get('gameConfig'),dict) else {}
        if kind in GAME_TYPES:
            scoring=game_config.get('scoring')
            if not isinstance(scoring,list) or not scoring:
                return ok({'detail':'Add at least one game-specific scoring rule'},400)
            normalized_scoring, scoring_error = validate_game_scoring(kind, scoring)
            if scoring_error:
                return ok({'detail':scoring_error},400)
            game_config['scoring'] = normalized_scoring
        if kind in GAME_TYPES and not isinstance(body.get('scoreRanges'),list): clean_ranges=[]
        game=Challenge.objects.create(programme=programme,title=title,description=str(body.get('description','')).strip()[:300],kind=kind,xp_reward=xp_reward,start_at=start_at,end_at=end_at,shape=shape,score_ranges=clean_ranges,retries_per_player=retries,scoring_policy=scoring_policy,game_config=game_config,active=True)
        AuditLog.objects.create(actor=request.user,action='game_created',target=str(game.id),detail={'kind':kind,'xp':xp_reward,'shape':shape,'retries':retries})
    else:
        try: game=Challenge.objects.get(id=int(game_id),programme=programme)
        except (TypeError,ValueError,Challenge.DoesNotExist): return ok({'detail':'Game not found'},404)
        original_kind=game.kind
        if 'scoreRanges' in body and not isinstance(body['scoreRanges'],list):
            return ok({'detail':'Score ranges must be a list'},400)
        if 'title' in body and body['title']: game.title=str(body['title']).strip()[:120]
        if 'description' in body: game.description=str(body['description']).strip()[:300]
        if 'kind' in body and str(body['kind']) in {'drawing','activity',*GAME_TYPES.keys()}: game.kind=str(body['kind'])
        if 'gameConfig' in body:
            if not isinstance(body['gameConfig'],dict):
                return ok({'detail':'Game configuration must be an object'},400)
            next_config=body['gameConfig']
            if game.kind in GAME_TYPES:
                normalized_scoring, scoring_error = validate_game_scoring(game.kind, next_config.get('scoring'))
                if scoring_error:
                    return ok({'detail':scoring_error},400)
                next_config = {**next_config, 'scoring': normalized_scoring}
            game.game_config=next_config
        if 'xpReward' in body: game.xp_reward=max(0,min(5000,int(body['xpReward'])))
        if 'startAt' in body:
            try: game.start_at=parse_game_datetime(body.get('startAt')) or timezone.now()
            except (ValueError,TypeError): return ok({'detail':'Invalid start date/time'},400)
        if 'endAt' in body:
            try: game.end_at=parse_game_datetime(body.get('endAt')) or (game.start_at + timedelta(hours=24) if game.start_at else timezone.now()+timedelta(hours=24))
            except (ValueError,TypeError): return ok({'detail':'Invalid end date/time'},400)
        if game.start_at and game.end_at and game.end_at<=game.start_at: return ok({'detail':'End date/time must be after the start date/time'},400)
        if 'shape' in body and str(body['shape']) in {'circle','triangle','rectangle','pentagon','hexagon'}: game.shape=str(body['shape'])
        if 'scoreRanges' in body and isinstance(body['scoreRanges'],list):
            if game.kind == 'drawing':
                normalized, ranges_error = validate_drawing_ranges(body['scoreRanges'])
                if ranges_error:
                    return ok({'detail':ranges_error},400)
                game.score_ranges=normalized
            elif game.kind in GAME_TYPES:
                game.score_ranges=[]
        if 'retries' in body: game.retries_per_player=max(1,min(20,int(body['retries'])))
        if 'scoringPolicy' in body:
            policy=str(body['scoringPolicy']).lower()
            if policy not in {'best','last'}:
                return ok({'detail':'Scoring policy must be best or last'},400)
            game.scoring_policy=policy
        if 'active' in body: game.active=bool(body['active'])
        if game.kind in GAME_TYPES and ('gameConfig' in body or game.kind != original_kind):
            normalized_scoring, scoring_error = validate_game_scoring(
                game.kind, (game.game_config or {}).get('scoring') if isinstance(game.game_config,dict) else None
            )
            if scoring_error:
                return ok({'detail':scoring_error},400)
            game.game_config = {**(game.game_config or {}), 'scoring': normalized_scoring}
        if game.kind == 'drawing' and game.kind != original_kind and 'scoreRanges' not in body:
            if not game.score_ranges:
                game.score_ranges = DEFAULT_RANGES.copy()
            else:
                normalized, ranges_error = validate_drawing_ranges(game.score_ranges)
                if ranges_error:
                    return ok({'detail':ranges_error},400)
                game.score_ranges = normalized
        game.save()
        AuditLog.objects.create(actor=request.user,action='game_updated',target=str(game.id),detail={'title':game.title})
        programme.save(update_fields=['updated_at'])

    # A game definition can be edited without assigning it again.
    profile_ids = body.get('profileIds') if isinstance(body.get('profileIds'), list) else None
    if not body.get('groupId') and not body.get('profileId') and not profile_ids:
        return ok({'id':game.id,'updated':True},200 if not creating else 201)
    group=Group.objects.filter(id=body.get('groupId'),programme=programme).first() if body.get('groupId') else None
    if group:
        profiles=list(profiles_in_programme(programme).filter(id__in=profile_ids or [])) if profile_ids else []
        if profiles:
            return ok({'detail':'Choose either a group or young people, not both.'},400)
        members = list(group.members.filter(
            id__in=profiles_in_programme(programme).filter(user__is_active=True).values('id')
        ))
        with transaction.atomic():
            game = Challenge.objects.select_for_update().get(pk=game.pk)
            assignment = _create_game_assignment_lifecycle(
                request.user, game,
                target_group=group,
                due_at=body.get('dueAt') or game.due_at,
                reason='active_direct_assignment_replaced_by_group',
            )
            for member in members:
                create_notification(profile=member,title='New game assigned',body=f'{game.title} is ready in Games.',kind='game',url='/games')
        programme.save(update_fields=['updated_at'])
        return ok({'id':assignment.id,'count':1},201)
    raw_ids = profile_ids if profile_ids is not None else ([body.get('profileId')] if body.get('profileId') else [])
    try: raw_ids=[int(x) for x in raw_ids]
    except (TypeError,ValueError): return ok({'detail':'Choose valid young people'},400)
    raw_ids=list(dict.fromkeys(raw_ids))[:200]
    profiles=list(profiles_in_programme(programme).filter(id__in=raw_ids))
    if not profiles:return ok({'detail':'Choose at least one young person'},400)
    with transaction.atomic():
        game = Challenge.objects.select_for_update().get(pk=game.pk)
        created=[]
        for profile in profiles:
            created.append(_create_game_assignment_lifecycle(
                request.user, game,
                target_profile=profile,
                due_at=body.get('dueAt') or game.due_at,
                reason='active_direct_assignment_replaced',
            ))
            create_notification(profile=profile,title='New game assigned',body=f'{game.title} is ready in Games.',kind='game',url='/games')
    programme.save(update_fields=['updated_at'])
    return ok({'ids':[x.id for x in created],'count':len(created)},201)
