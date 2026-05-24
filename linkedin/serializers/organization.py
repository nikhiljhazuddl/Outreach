from rest_framework import serializers

from linkedin.models import Membership, Organization


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = (
            "id", "name", "slug", "created_at",
            "llm_provider", "ai_model", "llm_api_base",
        )
        read_only_fields = ("id", "created_at")
        # llm_api_key intentionally omitted — fetched via a dedicated admin
        # endpoint to avoid leaking it in every org listing response.


class MembershipSerializer(serializers.ModelSerializer):
    user_username = serializers.CharField(source="user.username", read_only=True)
    user_email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = Membership
        fields = (
            "id", "user", "user_username", "user_email",
            "organization", "role", "created_at",
        )
        read_only_fields = ("id", "created_at")
