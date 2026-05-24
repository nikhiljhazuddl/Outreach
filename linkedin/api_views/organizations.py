from rest_framework import viewsets
from rest_framework.exceptions import PermissionDenied

from linkedin.models import Membership, Organization
from linkedin.permissions import is_privileged, user_orgs
from linkedin.serializers import MembershipSerializer, OrganizationSerializer


class OrganizationViewSet(viewsets.ModelViewSet):
    serializer_class = OrganizationSerializer

    def get_queryset(self):
        return user_orgs(self.request.user)

    def perform_create(self, serializer):
        # Creating an org auto-grants admin membership to the creator.
        org = serializer.save()
        Membership.objects.create(
            user=self.request.user,
            organization=org,
            role=Membership.Role.ADMIN,
        )

    def perform_update(self, serializer):
        if not is_privileged(self.request.user, serializer.instance):
            raise PermissionDenied("Only org admins or managers may update settings.")
        serializer.save()


class MembershipViewSet(viewsets.ModelViewSet):
    serializer_class = MembershipSerializer

    def get_queryset(self):
        orgs = user_orgs(self.request.user)
        return Membership.objects.filter(organization__in=orgs).select_related("user", "organization")

    def perform_create(self, serializer):
        org = serializer.validated_data["organization"]
        role = self._role_in(org)
        if role != Membership.Role.ADMIN:
            raise PermissionDenied("Only admins may add members.")
        serializer.save()

    def perform_update(self, serializer):
        org = serializer.instance.organization
        if self._role_in(org) != Membership.Role.ADMIN:
            raise PermissionDenied("Only admins may change member roles.")
        serializer.save()

    def perform_destroy(self, instance):
        if self._role_in(instance.organization) != Membership.Role.ADMIN:
            raise PermissionDenied("Only admins may remove members.")
        instance.delete()

    def _role_in(self, org: Organization) -> str | None:
        membership = Membership.objects.filter(
            user=self.request.user, organization=org,
        ).first()
        return membership.role if membership else None
