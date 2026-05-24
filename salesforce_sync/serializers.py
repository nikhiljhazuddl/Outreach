from rest_framework import serializers

from salesforce_sync.models import (
    OwnershipMapping, SalesforceConfig, SyncLog,
)


class SalesforceConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = SalesforceConfig
        fields = (
            "id", "organization", "instance_url", "is_active",
            "last_sync_at", "sync_interval_minutes", "created_at",
        )
        # Tokens are intentionally NOT in `fields` — they never leave the
        # server. UI only needs to know "is something connected".
        read_only_fields = ("id", "instance_url", "last_sync_at", "created_at")


class OwnershipMappingSerializer(serializers.ModelSerializer):
    linkedin_profile_username = serializers.CharField(
        source="linkedin_profile.user.username", read_only=True,
    )

    class Meta:
        model = OwnershipMapping
        fields = (
            "id", "organization", "sf_user_id", "sf_user_name", "sf_user_email",
            "linkedin_profile", "linkedin_profile_username",
            "is_active", "created_at",
        )
        read_only_fields = ("id", "created_at", "linkedin_profile_username")


class SyncLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = SyncLog
        fields = (
            "id", "organization", "started_at", "completed_at",
            "records_found", "records_created", "records_updated",
            "errors", "status",
        )
        read_only_fields = fields
