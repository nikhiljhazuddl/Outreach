from rest_framework import serializers

from linkedin.models import Campaign


class CampaignSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source="owner.username", read_only=True)

    class Meta:
        model = Campaign
        fields = (
            "id", "name", "organization", "owner", "owner_username", "users",
            "product_docs", "campaign_objective", "booking_link",
            "is_freemium", "is_paused", "action_fraction", "seed_public_ids",
        )
        read_only_fields = ("id", "owner_username")
