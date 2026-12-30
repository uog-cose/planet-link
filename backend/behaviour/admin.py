from django.contrib import admin

from .models import (
    AccountRestriction,
    BehaviourSession,
    Incident,
    IncidentCategory,
    RestorativeSession,
    WorkerGroupAssignment,
)


@admin.register(IncidentCategory)
class IncidentCategoryAdmin(admin.ModelAdmin):
    list_display = ("level", "label", "code", "active")
    list_filter = ("level", "active")


@admin.register(WorkerGroupAssignment)
class WorkerGroupAssignmentAdmin(admin.ModelAdmin):
    list_display = ("worker", "group", "created_at", "ended_at")
    list_filter = ("group",)


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ("player", "origin_group", "card_type", "level", "issued_by", "issued_at")
    list_filter = ("card_type", "level", "origin_group")
    readonly_fields = [field.name for field in Incident._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccountRestriction)
class AccountRestrictionAdmin(admin.ModelAdmin):
    list_display = ("player", "kind", "starts_at", "expires_at", "ended_at", "end_reason")
    list_filter = ("kind", "end_reason")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RestorativeSession)
class RestorativeSessionAdmin(admin.ModelAdmin):
    list_display = ("player", "group", "status", "completed_by", "completed_at")
    list_filter = ("status", "group")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(BehaviourSession)
class BehaviourSessionAdmin(admin.ModelAdmin):
    list_display = ("programme", "local_date", "created_at")
