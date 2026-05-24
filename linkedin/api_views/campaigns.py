from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied

from linkedin.api_views._scoping import visible_campaigns
from linkedin.permissions import get_user_role, is_privileged
from linkedin.models import Membership
from linkedin.serializers import CampaignSerializer


class CampaignViewSet(viewsets.ModelViewSet):
    serializer_class = CampaignSerializer

    def get_queryset(self):
        return (
            visible_campaigns(self.request.user)
            .select_related("organization", "owner")
            .order_by("-id")
        )

    def perform_create(self, serializer):
        org = serializer.validated_data.get("organization")
        if org is None:
            raise PermissionDenied("organization is required when creating a campaign.")
        role = get_user_role(self.request.user, org)
        if role is None:
            raise PermissionDenied("You are not a member of that organization.")
        # Operators may create campaigns; viewers may not.
        if role == Membership.Role.VIEWER:
            raise PermissionDenied("Viewers cannot create campaigns.")
        # Default owner = creator if not provided.
        owner = serializer.validated_data.get("owner") or self.request.user
        serializer.save(owner=owner)

    def perform_update(self, serializer):
        campaign = serializer.instance
        if not self._can_modify(campaign):
            raise PermissionDenied("Only the owner or org admins may modify this campaign.")
        serializer.save()

    def perform_destroy(self, instance):
        if not self._can_modify(instance):
            raise PermissionDenied("Only the owner or org admins may delete this campaign.")
        instance.delete()

    def _can_modify(self, campaign) -> bool:
        if campaign.owner_id == self.request.user.id:
            return True
        if campaign.organization is None:
            return False
        return is_privileged(self.request.user, campaign.organization)
