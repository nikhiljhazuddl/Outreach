"""Celery tasks for Salesforce polling sync.

Beat fires ``poll_all_salesforce_orgs`` every 5 minutes (configurable per
org via ``SalesforceConfig.sync_interval_minutes`` — currently informational;
Beat runs a global cadence and the engine queries against ``last_sync_at``).
"""
from __future__ import annotations

import logging

from celery import shared_task

from salesforce_sync.models import SalesforceConfig

logger = logging.getLogger(__name__)


@shared_task
def poll_all_salesforce_orgs() -> int:
    """Run the sync engine once per active SF connection. Returns the number
    of orgs synced (used by metrics/tests)."""
    from salesforce_sync.sync import run_sf_sync

    synced = 0
    for config in SalesforceConfig.objects.filter(is_active=True).select_related("organization"):
        try:
            run_sf_sync(config.organization_id)
            synced += 1
        except Exception:
            logger.exception("SF sync failed for org %s", config.organization.slug)
    return synced
