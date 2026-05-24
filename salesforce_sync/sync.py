"""Salesforce → platform polling sync.

Called by the Beat-driven Celery task on `sync_interval_minutes` cadence
(default 5m). For each Org with an active connection:

1. Query SF for Leads + Contacts modified since ``last_sync_at`` whose
   ``LinkedIn_Profile_URL__c`` is populated.
2. Resolve each record's owner → ``LinkedInProfile`` via
   ``mapping.resolve_owner_to_profile``.
3. Dedup/create the platform ``Lead`` (shared per linkedin_url at the org level)
   and create a ``Deal`` in QUALIFIED state on the owner's first campaign.
4. Trigger the scheduler hook for READY_TO_CONNECT — the centralized scheduler
   creates the connect Task scoped to the right LinkedInProfile.
5. Anti-collision: if another active deal in the same org already targets
   this lead, skip (prevents two operators connecting from two LinkedIn accounts).
6. Audit via ``SyncLog`` + ``SalesforceRecord``.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from crm.models import Deal, Lead
from linkedin.enums import ProfileState
from linkedin.models import Campaign, LinkedInProfile, Organization
from linkedin.tasks.scheduler import bind_linkedin_profile, on_deal_state_entered
from linkedin.url_utils import url_to_public_id
from salesforce_sync.client import get_sf_client
from salesforce_sync.mapping import resolve_owner_to_profile
from salesforce_sync.models import (
    SalesforceConfig, SalesforceRecord, SyncLog,
)

logger = logging.getLogger(__name__)

# SF datetime format SOQL expects: 2024-01-15T00:00:00Z
_SF_DT_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _lookback_window(config: SalesforceConfig):
    """Cap the lookback to 24h on a cold start to avoid replaying a giant org."""
    if config.last_sync_at:
        return config.last_sync_at
    return timezone.now() - timedelta(hours=24)


def _build_query(record_type: str, since) -> str:
    """SOQL for Leads or Contacts modified since ``since`` with a LinkedIn URL."""
    since_str = since.strftime(_SF_DT_FMT)
    if record_type == "Lead":
        return (
            "SELECT Id, OwnerId, Owner.Name, Owner.Email, "
            "FirstName, LastName, Company, Title, LinkedIn_Profile_URL__c "
            "FROM Lead "
            f"WHERE LastModifiedDate > {since_str} "
            "AND LinkedIn_Profile_URL__c != null "
            "AND IsConverted = false"
        )
    if record_type == "Contact":
        return (
            "SELECT Id, OwnerId, Owner.Name, Owner.Email, "
            "FirstName, LastName, Account.Name, Title, LinkedIn_Profile_URL__c "
            "FROM Contact "
            f"WHERE LastModifiedDate > {since_str} "
            "AND LinkedIn_Profile_URL__c != null"
        )
    raise ValueError(f"Unsupported record_type: {record_type}")


def _campaign_for(profile: LinkedInProfile) -> Campaign | None:
    """Pick the SF-routed campaign for a user. Heuristic: their first owned
    non-freemium campaign in the same org, else any owned campaign, else None.

    For finer routing (per-segment SF mappings), an explicit
    ``Campaign.sf_default=True`` flag could be added later — this is sufficient
    until users tell us they need more.
    """
    qs = Campaign.objects.filter(owner=profile.user, organization=profile.organization)
    return qs.filter(is_freemium=False).first() or qs.first()


def _has_org_collision(lead: Lead, organization: Organization, exclude_campaign: Campaign) -> bool:
    """True if another active deal in this org already targets this lead.

    "Active" = anywhere from READY_TO_CONNECT through CONNECTED/COMPLETED.
    QUALIFIED is excluded because that's the pre-outreach state we're trying
    to land in ourselves.
    """
    active = (
        ProfileState.READY_TO_CONNECT.value,
        ProfileState.PENDING.value,
        ProfileState.CONNECTED.value,
        ProfileState.COMPLETED.value,
    )
    return (
        Deal.objects
        .filter(lead=lead, campaign__organization=organization, state__in=active)
        .exclude(campaign=exclude_campaign)
        .exists()
    )


def run_sf_sync(organization_id: int) -> SyncLog:
    """Run one sync cycle for the given organization. Returns the SyncLog row."""
    org = Organization.objects.get(pk=organization_id)
    config = SalesforceConfig.objects.filter(organization=org, is_active=True).first()
    if config is None:
        raise ValueError(f"No active SF config for org {org.slug}")

    log = SyncLog.objects.create(organization=org, status=SyncLog.Status.RUNNING)
    since = _lookback_window(config)

    try:
        sf = get_sf_client(config)
        records_found = 0
        records_created = 0

        for record_type in ("Lead", "Contact"):
            try:
                result = sf.query_all(_build_query(record_type, since))
            except Exception as e:
                # LinkedIn_Profile_URL__c may not exist on this org — log and skip.
                logger.warning("SF query failed for %s in org %s: %s", record_type, org.slug, e)
                continue

            for record in result.get("records", []):
                records_found += 1
                if _process_record(org, record, record_type):
                    records_created += 1

        log.records_found = records_found
        log.records_created = records_created
        log.status = SyncLog.Status.COMPLETED
        log.completed_at = timezone.now()
        log.save()

        config.last_sync_at = timezone.now()
        config.save(update_fields=["last_sync_at"])
        return log

    except Exception as exc:
        log.status = SyncLog.Status.FAILED
        log.errors = str(exc)[:2000]
        log.completed_at = timezone.now()
        log.save()
        logger.exception("SF sync failed for org %s", org.slug)
        raise


def _process_record(org: Organization, record: dict, record_type: str) -> bool:
    """Process one SF record. Returns True if a new platform Deal was created."""
    linkedin_url = (record.get("LinkedIn_Profile_URL__c") or "").strip()
    if not linkedin_url:
        return False

    owner = record.get("Owner") or {}
    sf_owner_id = record["OwnerId"]
    profile = resolve_owner_to_profile(
        org, sf_owner_id, owner.get("Name", ""), owner.get("Email", ""),
    )
    if profile is None:
        logger.info(
            "SF: no mapping for owner %s (%s) — record %s skipped",
            owner.get("Name", "?"), sf_owner_id, record["Id"],
        )
        return False

    campaign = _campaign_for(profile)
    if campaign is None:
        logger.warning(
            "SF: profile %s has no campaign — record %s skipped",
            profile, record["Id"],
        )
        return False

    public_id = url_to_public_id(linkedin_url)
    if not public_id:
        logger.warning("SF: cannot parse public_id from %s", linkedin_url)
        return False

    lead, _ = Lead.objects.get_or_create(
        linkedin_url=linkedin_url,
        defaults={"public_identifier": public_id, "organization": org},
    )
    # Backfill org on legacy leads.
    if lead.organization_id is None:
        lead.organization = org
        lead.save(update_fields=["organization"])

    # Anti-collision: another user in this org is already contacting this lead.
    if _has_org_collision(lead, org, campaign):
        logger.warning(
            "SF: lead %s already in pipeline via another operator in org %s — skipping",
            public_id, org.slug,
        )
        SalesforceRecord.objects.update_or_create(
            organization=org, sf_record_id=record["Id"],
            defaults={
                "record_type": record_type,
                "sf_owner_id": sf_owner_id,
                "sf_owner_name": owner.get("Name", ""),
                "linkedin_url": linkedin_url,
                "lead": lead,
                "automation_triggered": False,
            },
        )
        return False

    deal, deal_created = Deal.objects.get_or_create(
        lead=lead, campaign=campaign,
        defaults={
            "state": ProfileState.QUALIFIED.value,
            "reason": f"Imported from Salesforce ({record_type} {record['Id']})",
        },
    )

    sf_record, _ = SalesforceRecord.objects.update_or_create(
        organization=org, sf_record_id=record["Id"],
        defaults={
            "record_type": record_type,
            "sf_owner_id": sf_owner_id,
            "sf_owner_name": owner.get("Name", ""),
            "linkedin_url": linkedin_url,
            "lead": lead,
            "deal": deal,
            "automation_triggered": deal_created,
        },
    )

    if deal_created:
        # Promote to READY_TO_CONNECT and trigger the scheduler hook bound to
        # the correct LinkedInProfile so the connect task lands on the right
        # operator's queue.
        deal.state = ProfileState.READY_TO_CONNECT.value
        deal.save(update_fields=["state"])
        with bind_linkedin_profile(profile):
            on_deal_state_entered(deal)
        return True

    return False
