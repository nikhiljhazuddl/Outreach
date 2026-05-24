from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from linkedin.models import LinkedInProfile, Membership
from linkedin.permissions import is_privileged, user_orgs
from linkedin.serializers import LinkedInProfileSerializer


class LinkedInProfileViewSet(viewsets.ModelViewSet):
    """CRUD + start/pause for the requester's LinkedIn account(s).

    Operators see only their own profile. Admins/managers in the same org can
    list everyone's profile for visibility but can't impersonate (start/pause
    is owner-only because automation acts as a specific identity).
    """

    serializer_class = LinkedInProfileSerializer

    def get_queryset(self):
        user = self.request.user
        orgs = user_orgs(user)
        privileged_orgs = [o for o in orgs if is_privileged(user, o)]
        if privileged_orgs:
            return LinkedInProfile.objects.filter(
                organization__in=privileged_orgs,
            ).select_related("user", "organization").order_by("id")
        return LinkedInProfile.objects.filter(user=user).select_related("user", "organization").order_by("id")

    def perform_create(self, serializer):
        if LinkedInProfile.objects.filter(user=self.request.user).exists():
            raise PermissionDenied("You already have a LinkedIn account connected.")
        # The LinkedInProfile is 1:1 with the requesting user — we always own
        # ours, regardless of what payload says.
        serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        if serializer.instance.user_id != self.request.user.id:
            raise PermissionDenied("You cannot modify another user's LinkedIn profile.")
        serializer.save()

    def perform_destroy(self, instance):
        if instance.user_id != self.request.user.id:
            raise PermissionDenied("You cannot delete another user's LinkedIn profile.")
        instance.delete()

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        profile = self._owned_profile_or_403(pk)
        profile.is_active = True
        profile.daemon_status = LinkedInProfile.DaemonStatus.IDLE
        profile.last_heartbeat = timezone.now()
        profile.save(update_fields=["is_active", "daemon_status", "last_heartbeat"])
        return Response(LinkedInProfileSerializer(profile).data)

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        profile = self._owned_profile_or_403(pk)
        profile.is_active = False
        profile.daemon_status = LinkedInProfile.DaemonStatus.PAUSED
        profile.save(update_fields=["is_active", "daemon_status"])
        return Response(LinkedInProfileSerializer(profile).data)

    def _owned_profile_or_403(self, pk):
        profile = self.get_queryset().filter(pk=pk).first()
        if profile is None:
            raise PermissionDenied("Profile not found.")
        if profile.user_id != self.request.user.id:
            raise PermissionDenied("Only the profile owner may start/pause automation.")
        return profile
