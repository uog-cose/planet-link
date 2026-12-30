from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .rules import CARD_TYPES, RESTRICTION_LABELS, RESTRICTION_MAINTENANCE, RESTRICTION_PRIORITY, RESTRICTION_RESTORATIVE, RESTRICTION_SESSION


class WorkerGroupAssignment(models.Model):
    """Explicit group scope for the behaviour module only."""

    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="behaviour_group_assignments",
    )
    group = models.ForeignKey(
        "core.Group",
        on_delete=models.CASCADE,
        related_name="behaviour_worker_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["worker", "group"],
                condition=Q(ended_at__isnull=True),
                name="uniq_active_behaviour_worker_group",
            ),
        ]
        indexes = [
            models.Index(fields=["worker", "ended_at"], name="beh_assign_worker_idx"),
            models.Index(fields=["group", "ended_at"], name="beh_assign_group_idx"),
        ]


class IncidentCategory(models.Model):
    level = models.PositiveSmallIntegerField()
    code = models.SlugField(max_length=60)
    label = models.CharField(max_length=120)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["level", "label", "id"]
        constraints = [
            models.UniqueConstraint(fields=["level", "code"], name="uniq_behaviour_category"),
        ]

    def __str__(self):
        return f"Level {self.level}: {self.label}"


class BehaviourSession(models.Model):
    """One attendance day for a programme. Group origin is stored on incidents."""

    programme = models.ForeignKey(
        "core.Programme",
        on_delete=models.PROTECT,
        related_name="behaviour_sessions",
    )
    local_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-local_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["programme", "local_date"], name="uniq_behaviour_session_day",
            ),
        ]


class Incident(models.Model):
    player = models.ForeignKey(
        "core.Profile", on_delete=models.PROTECT, related_name="behaviour_incidents",
    )
    origin_group = models.ForeignKey(
        "core.Group", on_delete=models.PROTECT, related_name="behaviour_incidents",
    )
    session = models.ForeignKey(
        BehaviourSession, on_delete=models.PROTECT, related_name="incidents",
    )
    programme = models.ForeignKey(
        "core.Programme", on_delete=models.PROTECT, related_name="behaviour_incidents",
    )
    card_type = models.CharField(max_length=10, choices=CARD_TYPES)
    level = models.PositiveSmallIntegerField()
    auto_escalated = models.BooleanField(default=False)
    category = models.ForeignKey(
        IncidentCategory,
        on_delete=models.PROTECT,
        related_name="incidents",
        null=True,
        blank=True,
    )
    description = models.TextField()
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="behaviour_incidents_issued",
    )
    issued_at = models.DateTimeField(default=timezone.now)
    multiplier_before = models.DecimalField(max_digits=5, decimal_places=2)
    multiplier_after = models.DecimalField(max_digits=5, decimal_places=2)
    streak_before = models.PositiveIntegerField(default=0)
    streak_after = models.PositiveIntegerField(default=0)
    attendance_xp_reversed = models.PositiveIntegerField(default=0)
    reversal_transaction = models.ForeignKey(
        "core.XPTransaction",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    idempotency_key = models.UUIDField()
    request_hash = models.CharField(max_length=64)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="behaviour_incidents_revoked",
    )
    revoke_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-issued_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["issued_by", "idempotency_key"],
                name="uniq_behaviour_card_idempotency",
            ),
        ]
        indexes = [
            models.Index(fields=["player", "programme", "issued_at"], name="beh_incident_player_idx"),
            models.Index(fields=["origin_group", "issued_at"], name="beh_incident_group_idx"),
            models.Index(fields=["session", "card_type"], name="beh_incident_session_idx"),
            models.Index(fields=["issued_by", "issued_at"], name="beh_incident_issuer_idx"),
        ]


class AccountRestriction(models.Model):
    KIND_CHOICES = tuple(RESTRICTION_LABELS.items())

    player = models.ForeignKey(
        "core.Profile",
        on_delete=models.PROTECT,
        related_name="behaviour_restrictions",
    )
    incident = models.OneToOneField(
        Incident, on_delete=models.PROTECT, related_name="restriction",
    )
    kind = models.CharField(max_length=32, choices=KIND_CHOICES)
    required_restorative = models.BooleanField(default=False)
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="behaviour_restrictions_ended",
    )
    end_reason = models.CharField(max_length=20, blank=True)
    unlock_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts_at", "-id"]
        indexes = [
            models.Index(fields=["player", "ended_at"], name="beh_restriction_player_idx"),
            models.Index(fields=["ended_at", "expires_at"], name="beh_restriction_active_idx"),
        ]


class RestrictionEvent(models.Model):
    KIND_CHOICES = [
        ("issued", "Issued"),
        ("expired", "Expired"),
        ("restoration_completed", "Restorative session completed"),
        ("unlocked", "Unlocked"),
        ("revoked", "Card revoked"),
    ]

    restriction = models.ForeignKey(
        AccountRestriction, on_delete=models.CASCADE, related_name="events",
    )
    kind = models.CharField(max_length=32, choices=KIND_CHOICES)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="behaviour_restriction_events",
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]


class RestorativeSession(models.Model):
    STATUS_CHOICES = [
        ("outstanding", "Outstanding"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]

    incident = models.OneToOneField(
        Incident, on_delete=models.PROTECT, related_name="restorative_session",
    )
    player = models.ForeignKey(
        "core.Profile", on_delete=models.PROTECT, related_name="behaviour_restorations",
    )
    group = models.ForeignKey(
        "core.Group", on_delete=models.PROTECT, related_name="behaviour_restorations",
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="outstanding")
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="behaviour_restorations_completed",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "-created_at", "-id"]
        indexes = [
            models.Index(fields=["group", "status"], name="beh_restoration_group_idx"),
            models.Index(fields=["player", "status"], name="beh_restoration_player_idx"),
        ]


class AttendanceReset(models.Model):
    """Stops attendance streak counting up to and including effective_date."""

    player = models.ForeignKey(
        "core.Profile", on_delete=models.PROTECT, related_name="behaviour_attendance_resets",
    )
    programme = models.ForeignKey(
        "core.Programme", on_delete=models.PROTECT, related_name="behaviour_attendance_resets",
    )
    incident = models.OneToOneField(
        Incident, on_delete=models.PROTECT, related_name="attendance_reset",
    )
    effective_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["player", "programme", "effective_date"], name="beh_reset_player_idx"),
        ]


def active_restrictions(queryset=None, now=None):
    now = now or timezone.now()
    qs = queryset if queryset is not None else AccountRestriction.objects.all()
    return qs.filter(ended_at__isnull=True).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))


def restriction_priority(kind):
    return RESTRICTION_PRIORITY.get(kind, 0)


def restriction_label(kind):
    return RESTRICTION_LABELS.get(kind, kind)


def is_restorative_lock(kind):
    return kind in {RESTRICTION_RESTORATIVE, RESTRICTION_MAINTENANCE}


def is_session_lock(kind):
    return kind == RESTRICTION_SESSION
