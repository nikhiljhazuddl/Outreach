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
        # Auto-resolve organization from the user's first membership so the
        # frontend doesn't need to send it (and can't spoof another org).
        membership = Membership.objects.filter(user=self.request.user).select_related("organization").first()
        org = membership.organization if membership else None
        serializer.save(user=self.request.user, organization=org)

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

    @action(detail=True, methods=["post"], url_path="submit_otp")
    def submit_otp(self, request, pk=None):
        profile = self._owned_profile_or_403(pk)
        otp = request.data.get("otp", "").strip()
        if not otp:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"otp": ["OTP is required."]})
        profile.pending_otp = otp
        profile.save(update_fields=["pending_otp"])
        return Response({"detail": "OTP submitted. Automation will resume shortly."})

    def _owned_profile_or_403(self, pk):
        profile = self.get_queryset().filter(pk=pk).first()
        if profile is None:
            raise PermissionDenied("Profile not found.")
        if profile.user_id != self.request.user.id:
            raise PermissionDenied("Only the profile owner may start/pause automation.")
        return profile
