from django.contrib import admin

from salesforce_sync.models import (
    OwnershipMapping, SalesforceConfig, SalesforceRecord, SyncLog,
)


@admin.register(SalesforceConfig)
class SalesforceConfigAdmin(admin.ModelAdmin):
    list_display = ("organization", "instance_url", "is_active", "last_sync_at")
    list_filter = ("is_active",)


@admin.register(OwnershipMapping)
class OwnershipMappingAdmin(admin.ModelAdmin):
    list_display = ("sf_user_name", "sf_user_email", "linkedin_profile", "organization", "is_active")
    list_filter = ("organization", "is_active")
    search_fields = ("sf_user_name", "sf_user_email", "sf_user_id")
    raw_id_fields = ("linkedin_profile",)


@admin.register(SalesforceRecord)
class SalesforceRecordAdmin(admin.ModelAdmin):
    list_display = ("sf_record_id", "record_type", "sf_owner_name", "automation_triggered", "synced_at")
    list_filter = ("record_type", "organization", "automation_triggered")
    raw_id_fields = ("lead", "deal")


@admin.register(SyncLog)
class SyncLogAdmin(admin.ModelAdmin):
    list_display = ("organization", "started_at", "status", "records_found", "records_created")
    list_filter = ("status", "organization")
    date_hierarchy = "started_at"
    readonly_fields = (
        "organization", "started_at", "completed_at",
        "records_found", "records_created", "records_updated",
        "errors", "status",
    )
