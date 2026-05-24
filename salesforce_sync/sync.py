"""Salesforce → platform polling sync.

Called by the Beat-driven Celery task on `sync_interval_minutes` cadence
(default 5m). For each Org with an active connection:

Lead/Contact polling (Type 1 — cold outreach):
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

Disco Task polling (Type 2 — post-discovery dual outreach):
6. Query SF Tasks where Subject LIKE ``disco_task_subject_pattern`` and
   Status = 'Completed', modified since ``last_sync_at``.
7. Resolve the Task's WhoId (Lead/Contact) → platform Lead via linkedin_url.
8. Find the owner's post_disco campaign AND the org's admin_outreach_profile's
   post_disco campaign.  Create two Deals (same ``disco_pair_id``) so both
   accounts send a connection request and warm follow-up independently.

Audit via ``SyncLog`` + ``SalesforceRecord``.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.db import transaction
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


def _has_org_collision(
    lead: Lead,
    organization: Organization,
    exclude_campaign: Campaign,
    disco_pair_id: int | None = None,
) -> bool:
    """True if another active deal in this org already targets this lead.

    "Active" = anywhere from READY_TO_CONNECT through CONNECTED/COMPLETED.
    QUALIFIED is excluded because that's the pre-outreach state we're trying
    to land in ourselves.

    Deals sharing the same ``disco_pair_id`` are intentionally parallel
    (owner + admin for Type 2 outreach) and are excluded from the collision
    check.
    """
    active = (
        ProfileState.READY_TO_CONNECT.value,
        ProfileState.PENDING.value,
        ProfileState.CONNECTED.value,
        ProfileState.COMPLETED.value,
    )
    qs = (
        Deal.objects
        .filter(lead=lead, campaign__organization=organization, state__in=active)
        .exclude(campaign=exclude_campaign)
    )
    if disco_pair_id is not None:
        qs = qs.exclude(disco_pair_id=disco_pair_id)
    return qs.exists()


def _build_disco_task_query(pattern: str, since) -> str:
    since_str = since.strftime(_SF_DT_FMT)
    safe = pattern.replace("'", "\\'")
    return (
        "SELECT Id, OwnerId, Owner.Name, Owner.Email, WhoId, WhatId "
        "FROM Task "
        f"WHERE Subject LIKE '%{safe}%' "
        "AND Status = 'Completed' "
        f"AND LastModifiedDate > {since_str}"
    )


def _get_linkedin_url_for_sf_id(sf, sf_id: str) -> str | None:
    """Fetch LinkedIn_Profile_URL__c from a Lead or Contact by Id."""
    for obj_type in ("Lead", "Contact"):
        try:
            result = sf.query(
                f"SELECT Id, LinkedIn_Profile_URL__c FROM {obj_type} WHERE Id = '{sf_id}'"
            )
            records = result.get("records", [])
            if records:
                return (records[0].get("LinkedIn_Profile_URL__c") or "").strip() or None
        except Exception:
            continue
    return None


def _post_disco_campaign_for(profile: LinkedInProfile) -> Campaign | None:
    """Find or create the post_disco campaign for a LinkedInProfile."""
    qs = Campaign.objects.filter(
        owner=profile.user,
        organization=profile.organization,
        outreach_type=Campaign.OutreachType.POST_DISCO,
    )
    existing = qs.first()
    if existing:
        return existing
    # Auto-create a bare post_disco campaign so no manual setup is needed.
    camp, _ = Campaign.objects.get_or_create(
        name=f"{profile.user.username} Post-Discovery",
        defaults={
            "organization": profile.organization,
            "owner": profile.user,
            "outreach_type": Campaign.OutreachType.POST_DISCO,
            "campaign_objective": "Warm follow-up after a discovery call.",
        },
    )
    return camp


def _create_disco_deal(
    lead: Lead,
    campaign: Campaign,
    profile: LinkedInProfile,
    disco_pair_id: int,
    sf_task_id: str,
) -> Deal | None:
    """Create a READY_TO_CONNECT deal for one side of a disco pair.

    Returns None if a deal for (lead, campaign) already exists.
    """
    deal, created = Deal.objects.get_or_create(
        lead=lead, campaign=campaign,
        defaults={
            "state": ProfileState.READY_TO_CONNECT.value,
            "disco_pair_id": disco_pair_id,
            "reason": f"Post-discovery outreach triggered by SF Task {sf_task_id}",
        },
    )
    if not created:
        return None
    with bind_linkedin_profile(profile):
        on_deal_state_entered(deal)
    return deal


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

        # Type 2: post-discovery dual outreach via completed disco Tasks.
        if config.disco_task_subject_pattern:
            try:
                task_result = sf.query_all(
                    _build_disco_task_query(config.disco_task_subject_pattern, since)
                )
            except Exception as e:
                logger.warning("SF Task query failed for org %s: %s", org.slug, e)
                task_result = {"records": []}

            for sf_task in task_result.get("records", []):
                records_found += 1
                if _process_disco_task(org, sf_task, sf):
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
    if _has_org_collision(lead, org, campaign, disco_pair_id=None):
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


def _process_disco_task(org: Organization, sf_task: dict, sf) -> bool:
    """Handle one completed SF Task for post-discovery dual outreach.

    Creates two Deals sharing a ``disco_pair_id`` — one for the AE/SDR's
    post_disco campaign and one for the org's admin_outreach_profile campaign.
    Returns True if at least one new Deal was created.
    """
    task_id = sf_task["Id"]

    # Already processed?
    if SalesforceRecord.objects.filter(organization=org, sf_record_id=task_id).exists():
        return False

    who_id = sf_task.get("WhoId")
    if not who_id:
        logger.debug("SF Task %s has no WhoId — skipping", task_id)
        return False

    linkedin_url = _get_linkedin_url_for_sf_id(sf, who_id)
    if not linkedin_url:
        logger.info("SF Task %s WhoId %s has no LinkedIn URL — skipping", task_id, who_id)
        return False

    public_id = url_to_public_id(linkedin_url)
    if not public_id:
        logger.warning("SF Task %s: cannot parse public_id from %s", task_id, linkedin_url)
        return False

    lead, _ = Lead.objects.get_or_create(
        linkedin_url=linkedin_url,
        defaults={"public_identifier": public_id, "organization": org},
    )
    if lead.organization_id is None:
        lead.organization = org
        lead.save(update_fields=["organization"])

    owner = sf_task.get("Owner") or {}
    sf_owner_id = sf_task["OwnerId"]
    owner_profile = resolve_owner_to_profile(
        org, sf_owner_id, owner.get("Name", ""), owner.get("Email", ""),
    )

    admin_profile: LinkedInProfile | None = org.admin_outreach_profile

    if not owner_profile and not admin_profile:
        logger.warning(
            "SF Task %s: no owner profile and no admin_outreach_profile — skipping", task_id,
        )
        _mark_sf_record(org, task_id, "Task", sf_owner_id, linkedin_url, lead, None, False)
        return False

    # Allocate a shared pair id so collision checks know these deals are siblings.
    # We use the max existing disco_pair_id + 1, serialised inside a transaction.
    with transaction.atomic():
        from django.db.models import Max
        max_pair = Deal.objects.aggregate(m=Max("disco_pair_id"))["m"] or 0
        disco_pair_id = max_pair + 1

    created_any = False

    # Post-disco deals bypass the cold-outreach collision check — they are
    # intentional warm follow-ups after a discovery call and are allowed to
    # run alongside (or after) existing cold outreach deals.
    if owner_profile:
        campaign = _post_disco_campaign_for(owner_profile)
        deal = _create_disco_deal(lead, campaign, owner_profile, disco_pair_id, task_id)
        if deal:
            created_any = True

    if admin_profile and admin_profile != owner_profile:
        campaign = _post_disco_campaign_for(admin_profile)
        deal = _create_disco_deal(lead, campaign, admin_profile, disco_pair_id, task_id)
        if deal:
            created_any = True

    _mark_sf_record(org, task_id, "Task", sf_owner_id, linkedin_url, lead, None, created_any)
    return created_any


def _mark_sf_record(
    org, sf_record_id, record_type, sf_owner_id, linkedin_url, lead, deal, automation_triggered,
):
    SalesforceRecord.objects.update_or_create(
        organization=org, sf_record_id=sf_record_id,
        defaults={
            "record_type": record_type,
            "sf_owner_id": sf_owner_id,
            "linkedin_url": linkedin_url,
            "lead": lead,
            "deal": deal,
            "automation_triggered": automation_triggered,
        },
    )
