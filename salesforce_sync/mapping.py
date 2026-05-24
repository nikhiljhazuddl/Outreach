"""Resolve a Salesforce user → platform LinkedInProfile."""
from __future__ import annotations

from linkedin.models import LinkedInProfile, Organization
from salesforce_sync.models import OwnershipMapping


def resolve_owner_to_profile(
    organization: Organization,
    sf_user_id: str,
    sf_name: str = "",
    sf_email: str = "",
) -> LinkedInProfile | None:
    """Return the LinkedInProfile that should run automation for this SF owner.

    Priority:
    1. Explicit ``OwnershipMapping`` row.
    2. Email match (SF owner email == LinkedInProfile.user.email) — auto-creates
       the mapping on match so subsequent calls are O(1).
    3. ``None`` (caller logs the unmapped record and skips automation).
    """
    mapping = (
        OwnershipMapping.objects
        .filter(organization=organization, sf_user_id=sf_user_id, is_active=True)
        .select_related("linkedin_profile")
        .first()
    )
    if mapping:
        return mapping.linkedin_profile

    if sf_email:
        profile = (
            LinkedInProfile.objects
            .filter(organization=organization, user__email__iexact=sf_email, is_active=True)
            .select_related("user")
            .first()
        )
        if profile:
            OwnershipMapping.objects.create(
                organization=organization,
                sf_user_id=sf_user_id,
                sf_user_name=sf_name,
                sf_user_email=sf_email,
                linkedin_profile=profile,
            )
            return profile

    return None
