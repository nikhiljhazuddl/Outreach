from rest_framework import serializers

from crm.models import Lead


class LeadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lead
        fields = (
            "id", "linkedin_url", "public_identifier", "urn",
            "disqualified", "organization", "creation_date", "update_date",
        )
        read_only_fields = ("id", "creation_date", "update_date")
