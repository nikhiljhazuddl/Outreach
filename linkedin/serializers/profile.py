from rest_framework import serializers

from linkedin.models import LinkedInProfile


class LinkedInProfileSerializer(serializers.ModelSerializer):
    user_username = serializers.CharField(source="user.username", read_only=True)
    # linkedin_password is write-only so reads never expose the credential.
    linkedin_password = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = LinkedInProfile
        fields = (
            "id", "user", "user_username", "organization",
            "linkedin_username", "linkedin_password",
            "is_active", "legal_accepted", "subscribe_newsletter",
            "connect_daily_limit", "connect_weekly_limit", "follow_up_daily_limit",
            "daemon_status", "last_heartbeat",
        )
        read_only_fields = ("id", "user", "daemon_status", "last_heartbeat", "user_username")
