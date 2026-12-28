"""Backfill missing rung unlocks/grants from the current programme ledgers."""
from django.core.management.base import BaseCommand, CommandError

from core.models import (
    Group, LevelAwardGrant, LevelRung, LevelRungUnlock,
    Programme, ProgrammeMemberProgress,
)
from core.progression import evaluate_group_rungs, evaluate_level_rungs


class Command(BaseCommand):
    help = 'Create any missing rung unlocks and awards for already-earned XP.'

    def add_arguments(self, parser):
        parser.add_argument('--programme', type=int, default=None, help='Limit to one programme id.')
        parser.add_argument(
            '--notify', action='store_true',
            help='Send youth notifications for unlocks created during reconciliation.',
        )

    def handle(self, *args, **options):
        programmes = Programme.objects.all().order_by('id')
        if options['programme'] is not None:
            programmes = programmes.filter(pk=options['programme'])
            if not programmes.exists():
                raise CommandError('Programme not found.')
        programme_ids = list(programmes.values_list('id', flat=True))
        active_rungs = LevelRung.objects.filter(programme_id__in=programme_ids, active=True)
        if not active_rungs.exists():
            self.stdout.write(self.style.SUCCESS('No active level rungs to reconcile.'))
            return

        before_unlocks = LevelRungUnlock.objects.filter(rung__programme_id__in=programme_ids).count()
        before_grants = LevelAwardGrant.objects.filter(programme_id__in=programme_ids).count()
        notify = bool(options['notify'])

        # Evaluate individual tracks first; their bonus/award XP can also move
        # group ledgers, which are then checked below.
        candidate_ids = set()
        for rung in active_rungs.filter(group__isnull=True).only('programme_id', 'xp'):
            candidate_ids.update(
                ProgrammeMemberProgress.objects.filter(
                    programme_id=rung.programme_id, lifetime_xp__gte=rung.xp,
                ).values_list('profile_id', flat=True)
            )
        for profile_id in sorted(candidate_ids):
            progress = ProgrammeMemberProgress.objects.select_related('programme').filter(
                profile_id=profile_id,
            ).first()
            if not progress:
                continue
            evaluate_level_rungs(
                progress.profile, progress.programme, actor=None, notify=notify,
            )

        # Evaluate every group that has crossed at least one of its active rungs.
        group_ids = set()
        for rung in active_rungs.filter(group__isnull=False).only('group_id', 'xp'):
            group_ids.update(
                Group.objects.filter(
                    pk=rung.group_id, xp__gte=rung.xp,
                ).values_list('id', flat=True)
            )
        for group in Group.objects.select_related('programme').filter(pk__in=sorted(group_ids)):
            evaluate_group_rungs(group, group.programme, actor=None, notify=notify)

        after_unlocks = LevelRungUnlock.objects.filter(rung__programme_id__in=programme_ids).count()
        after_grants = LevelAwardGrant.objects.filter(programme_id__in=programme_ids).count()
        self.stdout.write(self.style.SUCCESS(
            f'Reconciled level rungs: {after_unlocks - before_unlocks} new unlock(s), '
            f'{after_grants - before_grants} new award grant(s).'
        ))
