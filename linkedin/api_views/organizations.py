import secrets

from django.contrib.auth.models import User
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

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

    @action(detail=True, methods=["post"])
    def invite(self, request, pk=None):
        """Create a User + Membership in this org. Admin-only.

        Returns a one-time temporary password the inviter must communicate
        out-of-band (email flow is a future enhancement). The platform never
        emails plaintext passwords itself, so leaking through this endpoint
        is bounded by admin trust.
        """
        org = self.get_queryset().filter(pk=pk).first()
        if org is None:
            raise PermissionDenied("Organization not in your scope.")
        if not Membership.objects.filter(
            user=request.user, organization=org, role=Membership.Role.ADMIN,
        ).exists():
            raise PermissionDenied("Admin role required.")

        email = (request.data.get("email") or "").strip().lower()
        username = (request.data.get("username") or email.split("@")[0]).strip()
        role = request.data.get("role") or Membership.Role.OPERATOR

        if not email or not username:
            raise ValidationError("email and username are required.")
        if role not in Membership.Role.values:
            raise ValidationError(f"role must be one of {Membership.Role.values}")
        if User.objects.filter(username=username).exists():
            raise ValidationError("A user with that username already exists.")

        temp_password = secrets.token_urlsafe(16)
        user = User.objects.create_user(
            username=username, email=email, password=temp_password,
        )
        Membership.objects.create(user=user, organization=org, role=role)

        return Response(
            {
                "user_id": user.id,
                "username": user.username,
                "email": user.email,
                "role": role,
                "temporary_password": temp_password,
                "note": "Communicate this password out-of-band. The user must change it on first login.",
            },
            status=status.HTTP_201_CREATED,
        )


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
