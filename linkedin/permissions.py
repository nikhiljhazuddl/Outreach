"""DRF permission classes + small helpers for per-user/per-org scoping.

The platform's core invariant is that every API view filters by the requesting
user. Permission checks here back that up at the object level; queryset
scoping in each ViewSet is what actually keeps users from seeing each other's
data. Both layers are required — neither alone is sufficient.
"""
from __future__ import annotations

from rest_framework.permissions import SAFE_METHODS, BasePermission

from linkedin.models import Membership, Organization

_PRIVILEGED_ROLES = {Membership.Role.ADMIN, Membership.Role.MANAGER}


def get_user_memberships(user):
    if not user or not user.is_authenticated:
        return Membership.objects.none()
    return Membership.objects.filter(user=user).select_related("organization")


def get_user_role(user, organization: Organization) -> str | None:
    """Role of ``user`` in ``organization``, or None if not a member."""
    if not user or not user.is_authenticated or organization is None:
        return None
    membership = Membership.objects.filter(
        user=user, organization=organization,
    ).first()
    return membership.role if membership else None


def user_orgs(user):
    """Organizations the user belongs to."""
    return Organization.objects.filter(memberships__user=user).distinct()


def is_privileged(user, organization: Organization) -> bool:
    """True if the user is admin or manager in the given organization."""
    return get_user_role(user, organization) in _PRIVILEGED_ROLES


def _resolve_org(obj) -> Organization | None:
    """Resolve the Organization associated with a model instance."""
    org = getattr(obj, "organization", None)
    if org is not None:
        return org
    # Cross-app fallbacks (Deal.campaign.organization, Task.linkedin_profile.organization)
    campaign = getattr(obj, "campaign", None)
    if campaign is not None and getattr(campaign, "organization", None) is not None:
        return campaign.organization
    profile = getattr(obj, "linkedin_profile", None)
    if profile is not None and getattr(profile, "organization", None) is not None:
        return profile.organization
    return None


class IsOrgMember(BasePermission):
    """Requires user to be a member of the resource's organization."""

    def has_object_permission(self, request, view, obj):
        org = _resolve_org(obj)
        if org is None:
            return True
        return Membership.objects.filter(user=request.user, organization=org).exists()


class IsOrgAdmin(BasePermission):
    """Requires user to be admin in the resource's organization."""

    def has_object_permission(self, request, view, obj):
        org = _resolve_org(obj)
        if org is None:
            return True
        return Membership.objects.filter(
            user=request.user, organization=org, role=Membership.Role.ADMIN,
        ).exists()


class IsOwnerOrPrivileged(BasePermission):
    """Owner has full access; manager/admin in same org gets read-only access.

    "Owner" here means ``obj.user`` (LinkedInProfile), ``obj.owner``
    (Campaign), or ``obj`` itself (User).
    """

    def has_object_permission(self, request, view, obj):
        owner = (
            getattr(obj, "user", None)
            or getattr(obj, "owner", None)
            or (obj if hasattr(obj, "username") else None)
        )
        if owner == request.user:
            return True

        org = _resolve_org(obj)
        if org is None:
            return False

        if request.method in SAFE_METHODS:
            return is_privileged(request.user, org)
        return get_user_role(request.user, org) == Membership.Role.ADMIN
