from rest_framework import serializers

from crm.models import Deal


class DealSerializer(serializers.ModelSerializer):
    lead_public_identifier = serializers.CharField(
        source="lead.public_identifier", read_only=True,
    )
    lead_url = serializers.CharField(source="lead.linkedin_url", read_only=True)
    campaign_name = serializers.CharField(source="campaign.name", read_only=True)

    class Meta:
        model = Deal
        fields = (
            "id", "lead", "lead_public_identifier", "lead_url",
            "campaign", "campaign_name",
            "state", "outcome", "reason",
            "connect_attempts", "backoff_hours",
            "profile_summary", "chat_summary",
            "creation_date", "update_date",
        )
        read_only_fields = ("id", "creation_date", "update_date")
