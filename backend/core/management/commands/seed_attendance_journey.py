from datetime import datetime, time, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from core.models import (
    Attendance,
    AttendanceScheduleChange,
    AttendanceSession,
    Profile,
    Programme,
)
from core.services import (
    attendance_streak_multiplier,
    programme_local_date,
    programme_progress_for,
    scheduled_attendance_streak,
)


class Command(BaseCommand):
    help = (
        "Seed a local multi-day attendance journey (schedule history + mixed "
        "attended/missed/upcoming stops) for one young person without resetting "
        "the rest of the demo data."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--username",
            default="alex",
            help="Young person's username (default: alex). Ignored when --profile is given.",
        )
        parser.add_argument(
            "--profile",
            type=int,
            help="Profile id to seed instead of --username.",
        )
        parser.add_argument(
            "--programme",
            type=int,
            help="Programme id. Defaults to the profile's active programme.",
        )
        parser.add_argument(
            "--days",
            default="0,2,4",
            help=(
                "Comma-separated weekday numbers using Python's weekday() "
                "(Mon=0 ... Sun=6). Default: 0,2,4 (Mon/Wed/Fri)."
            ),
        )
        parser.add_argument(
            "--weeks",
            type=int,
            default=5,
            help="Number of past weeks to seed (1-5). Default: 5.",
        )

    def _parse_days(self, raw_days):
        try:
            days = sorted({int(part.strip()) for part in raw_days.split(",") if part.strip()})
        except ValueError as exc:
            raise CommandError("--days must be comma-separated weekday numbers from 0 to 6.") from exc
        if not days or any(day < 0 or day > 6 for day in days):
            raise CommandError("--days must contain weekday numbers from 0 to 6.")
        return days

    def handle(self, *args, **options):
        days = self._parse_days(options["days"])
        weeks = options["weeks"]
        if weeks < 1 or weeks > 5:
            raise CommandError("--weeks must be between 1 and 5 to match the journey window.")

        programmes = Programme.objects.all().order_by("id")
        programme = (
            programmes.filter(id=options["programme"]).first()
            if options.get("programme")
            else None
        )
        if options.get("programme") and not programme:
            raise CommandError("Programme not found.")

        if options.get("profile"):
            profile = Profile.objects.filter(id=options["profile"], role="youth").first()
            if not profile:
                raise CommandError("Young person profile not found.")
            programme = programme or profile.programme
        else:
            programme = programme or programmes.first()
            if not programme:
                raise CommandError("No programme exists. Seed the demo programme first.")
            profile = Profile.objects.filter(
                role="youth", programme=programme, user__username=options["username"]
            ).select_related("user").first()
            if not profile:
                raise CommandError("Young person profile not found in that programme.")
        if not programme:
            raise CommandError("The selected profile has no programme.")
        if profile.programme_id != programme.id:
            raise CommandError("The selected profile does not belong to that programme.")

        actor = (
            User.objects.filter(username__in=["worker", "admin"], is_staff=True)
            .order_by("username").first()
            or User.objects.filter(is_staff=True).order_by("username").first()
            or profile.user
        )
        now = timezone.now()
        today = programme_local_date(programme, now)
        monday = today - timedelta(days=today.weekday())
        window_start = monday - timedelta(weeks=weeks)
        local_tz = timezone.get_current_timezone()

        with transaction.atomic():
            progress = programme_progress_for(profile, programme)

            # Keep both the admin-facing override and the derived schedule in sync
            # with the seeded pattern.
            if progress.attendance_days != days:
                progress.attendance_days = days
                progress.save(update_fields=["attendance_days", "updated_at"])
            if profile.attendance_days != days:
                profile.attendance_days = days
                profile.save(update_fields=["attendance_days", "updated_at"])

            # Backdate the individual schedule so every visible past week resolves
            # to the multi-day pattern. Any later individual override for this same
            # profile is aligned too, otherwise it would win for newer dates.
            person_changes = AttendanceScheduleChange.objects.filter(
                programme=programme, scope_type="person", profile=profile
            )
            change = person_changes.filter(effective_from=window_start).order_by("id").first()
            schedule_created = False
            if change:
                if change.days != days:
                    change.days = days
                    change.changed_by = actor
                    change.save(update_fields=["days", "changed_by"])
            else:
                AttendanceScheduleChange.objects.create(
                    programme=programme,
                    scope_type="person",
                    profile=profile,
                    days=days,
                    effective_from=window_start,
                    changed_by=actor,
                )
                schedule_created = True
            aligned_changes = (
                person_changes.filter(effective_from__gt=window_start)
                .exclude(days=days)
                .update(days=days)
            )

            added = 0
            existing = 0
            oldest_missed_kept = None
            seeded_dates = []

            for offset in range(-weeks, 1):
                week_start = monday + timedelta(weeks=offset)
                for position, weekday in enumerate(days):
                    day = week_start + timedelta(days=weekday)
                    if day > today:
                        continue
                    if offset == 0 and day == today:
                        # Leave today's stop open so it renders as "Today".
                        continue
                    is_oldest_missed_slot = offset == -weeks and position == 0
                    if is_oldest_missed_slot:
                        if not Attendance.objects.filter(
                            participant=profile, programme=programme, attendance_date=day
                        ).exists():
                            continue
                        oldest_missed_kept = day

                    token = f"seed-journey-{profile.id}-{day.isoformat()}"
                    session, _ = AttendanceSession.objects.get_or_create(
                        token=token,
                        defaults={
                            "programme": programme,
                            "event": None,
                            "created_by": actor,
                            "expires_at": now,
                            "active": False,
                        },
                    )
                    attendance, created = Attendance.objects.get_or_create(
                        participant=profile,
                        programme=programme,
                        attendance_date=day,
                        defaults={"session": session},
                    )
                    if created:
                        Attendance.objects.filter(pk=attendance.pk).update(
                            attended_at=timezone.make_aware(
                                datetime.combine(day, time(18, 0)), local_tz
                            )
                        )
                        added += 1
                    else:
                        existing += 1
                    seeded_dates.append(day)

            streak = scheduled_attendance_streak(profile, programme, now)
            multiplier = attendance_streak_multiplier(programme, streak)
            if progress.streak != streak:
                progress.streak = streak
                progress.save(update_fields=["streak", "updated_at"])
            if profile.streak != streak:
                profile.streak = streak
                profile.save(update_fields=["streak", "updated_at"])

        weekday_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        self.stdout.write(self.style.SUCCESS(
            f"Seeded attendance journey for {profile.gamertag} ({profile.user.username}) "
            f"in {programme.name}."
        ))
        self.stdout.write(
            f"Schedule: {', '.join(weekday_labels[d] for d in days)} "
            f"from {window_start.isoformat()} "
            f"({'created' if schedule_created else 'updated'} individual override"
            f"{f', aligned {aligned_changes} later override(s)' if aligned_changes else ''})."
        )
        self.stdout.write(
            f"Attendance in window: {added} added, {existing} already present, "
            f"{len(seeded_dates)} attended date(s)."
        )
        if oldest_missed_kept:
            self.stdout.write(
                f"Oldest week's first slot is already attended ({oldest_missed_kept.isoformat()}); left untouched."
            )
        else:
            first_missed = monday - timedelta(weeks=weeks, days=0)
            first_missed = first_missed + timedelta(days=days[0])
            self.stdout.write(f"Oldest week starts with a missed stop on {first_missed.isoformat()}.")
        self.stdout.write(
            f"Today: {today.isoformat()} ({weekday_labels[today.weekday()]}). "
            f"Assigned attendance streak: {streak} day(s), multiplier: {multiplier:g}x."
        )
