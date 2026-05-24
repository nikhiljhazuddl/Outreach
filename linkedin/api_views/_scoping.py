"""Shared queryset-scoping helpers for the API.

Every ViewSet must filter by the requesting user. These helpers centralize
the role-aware filtering rules so individual viewsets stay small and the
"per-user isolation" contract is enforced in one place.
"""
from __future__ import annotations

from django.db.models import Q

from linkedin.models import Campaign, Membership, Organization
from linkedin.permissions import is_privileged, user_orgs


def visible_orgs(user) -> "models.QuerySet[Organization]":
    return user_orgs(user)


def visible_campaigns(user) -> "models.QuerySet[Campaign]":
    """Campaigns the user can see.

    - Admins/managers see all campaigns in their org.
    - Operators/viewers see campaigns they own or are listed on.
    """
    orgs = visible_orgs(user)
    privileged_orgs = [o for o in orgs if is_privileged(user, o)]

    base = Campaign.objects.filter(
        Q(owner=user) | Q(users=user)
    )
    if privileged_orgs:
        base = base | Campaign.objects.filter(organization__in=privileged_orgs)
    return base.distinct()


def user_membership_roles(user) -> dict[int, str]:
    """Map of organization_id → role for this user."""
    return {
        m.organization_id: m.role
        for m in Membership.objects.filter(user=user).only("organization_id", "role")
    }
