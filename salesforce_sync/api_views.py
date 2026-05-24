"""DRF endpoints for Salesforce connection + mapping management.

Mounted at /api/salesforce/ from linkedin/api_urls.py.
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from linkedin.models import Membership, Organization
from linkedin.permissions import is_privileged, user_orgs
from salesforce_sync import oauth as sf_oauth
from salesforce_sync.models import (
    OwnershipMapping, SalesforceConfig, SyncLog,
)
from salesforce_sync.serializers import (
    OwnershipMappingSerializer, SalesforceConfigSerializer, SyncLogSerializer,
)


def _admin_org(request) -> Organization:
    """Resolve the requester's org and require admin role.

    SF connection settings are an org-level concern, so we keep this
    admin-only and pick the first org the user admins in. Most teams have
    one org, so this is fine; multi-org admins can pass ``?org_id=`` to
    target a specific one.
    """
    org_id = request.query_params.get("org_id") or request.data.get("organization")
    orgs = user_orgs(request.user)

    if org_id:
        org = orgs.filter(pk=org_id).first()
        if org is None:
            raise NotFound("Organization not in your scope.")
    else:
        org = orgs.first()
        if org is None:
            raise PermissionDenied("You don't belong to any organization.")

    role = Membership.objects.filter(user=request.user, organization=org).values_list("role", flat=True).first()
    if role != Membership.Role.ADMIN:
        raise PermissionDenied("Admin role required to manage Salesforce.")
    return org


class SalesforceOAuthAuthorizeView(APIView):
    """Returns the URL the frontend should redirect to for SF login."""

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        if not settings.SALESFORCE_CLIENT_ID:
            raise ValidationError(
                "Server is missing SALESFORCE_CLIENT_ID — admin must configure it.",
            )
        org = _admin_org(request)
        redirect_uri = request.query_params.get(
            "redirect_uri",
        ) or settings.SALESFORCE_REDIRECT_URI
        if not redirect_uri:
            raise ValidationError("redirect_uri is required.")
        url = sf_oauth.get_authorization_url(redirect_uri, state=str(org.pk))
        return Response({"authorization_url": url})


class SalesforceOAuthCallbackView(APIView):
    """Exchanges the ?code returned by SF for tokens and stores them."""

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        code = request.data.get("code")
        redirect_uri = request.data.get("redirect_uri") or settings.SALESFORCE_REDIRECT_URI
        if not code or not redirect_uri:
            raise ValidationError("code and redirect_uri are required.")
        org = _admin_org(request)

        tokens = sf_oauth.exchange_code(code, redirect_uri)
        config, _ = SalesforceConfig.objects.update_or_create(
            organization=org,
            defaults={
                "instance_url": tokens["instance_url"],
                "access_token": tokens["access_token"],
                "refresh_token": tokens.get("refresh_token", ""),
                "token_expiry": timezone.now() + timedelta(hours=1),
                "is_active": True,
            },
        )
        return Response(SalesforceConfigSerializer(config).data,
                        status=status.HTTP_201_CREATED)


class SalesforceConfigView(APIView):
    """Show / disconnect the current org's SF connection."""

    permission_classes = (IsAuthenticated,)

    def get(self, request):
        org = _resolve_org_for_read(request)
        config = SalesforceConfig.objects.filter(organization=org, is_active=True).first()
        if config is None:
            return Response({"connected": False})
        return Response({"connected": True, **SalesforceConfigSerializer(config).data})

    def delete(self, request):
        org = _admin_org(request)
        SalesforceConfig.objects.filter(organization=org).update(is_active=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _resolve_org_for_read(request) -> Organization:
    """Less strict than ``_admin_org``: any privileged role can read."""
    orgs = user_orgs(request.user)
    org_id = request.query_params.get("org_id")
    org = orgs.filter(pk=org_id).first() if org_id else orgs.first()
    if org is None:
        raise PermissionDenied("You don't belong to any organization.")
    if not is_privileged(request.user, org):
        raise PermissionDenied("Manager or admin role required.")
    return org


class OwnershipMappingViewSet(viewsets.ModelViewSet):
    serializer_class = OwnershipMappingSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return (
            OwnershipMapping.objects
            .filter(organization__in=user_orgs(self.request.user))
            .select_related("linkedin_profile", "linkedin_profile__user", "organization")
            .order_by("-created_at")
        )

    def perform_create(self, serializer):
        org = serializer.validated_data["organization"]
        role = Membership.objects.filter(
            user=self.request.user, organization=org,
        ).values_list("role", flat=True).first()
        if role != Membership.Role.ADMIN:
            raise PermissionDenied("Admin role required to create mappings.")
        serializer.save()


class SyncLogListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        org = _resolve_org_for_read(request)
        logs = SyncLog.objects.filter(organization=org)[:50]
        return Response(SyncLogSerializer(logs, many=True).data)


class SalesforceSyncTriggerView(APIView):
    """Manually trigger a sync run (Phase 5 implements the actual sync)."""

    permission_classes = (IsAuthenticated,)

    def post(self, request):
        org = _admin_org(request)
        config = SalesforceConfig.objects.filter(organization=org, is_active=True).first()
        if config is None:
            raise ValidationError("No active Salesforce connection.")

        try:
            from salesforce_sync.sync import run_sf_sync
        except ImportError:
            return Response(
                {"detail": "Sync engine not yet available — landing in Phase 5."},
                status=status.HTTP_501_NOT_IMPLEMENTED,
            )
        log = run_sf_sync(org.pk)
        return Response(SyncLogSerializer(log).data, status=status.HTTP_202_ACCEPTED)
