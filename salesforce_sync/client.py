"""Thin wrapper around simple-salesforce with token refresh."""
from __future__ import annotations

from datetime import timedelta

import requests
from django.conf import settings
from django.utils import timezone

from salesforce_sync.models import SalesforceConfig


def get_sf_client(config: SalesforceConfig):
    """Return an authenticated ``simple_salesforce.Salesforce`` client.

    Imports simple_salesforce lazily — keeps tests fast and avoids the import
    in environments that haven't installed the optional dependency yet.
    """
    if config.token_expiry and config.token_expiry < timezone.now():
        refresh_token(config)

    from simple_salesforce import Salesforce
    return Salesforce(instance_url=config.instance_url, session_id=config.access_token)


def refresh_token(config: SalesforceConfig) -> None:
    """Refresh the stored OAuth access token in place."""
    response = requests.post(
        f"{config.instance_url}/services/oauth2/token",
        data={
            "grant_type": "refresh_token",
            "client_id": settings.SALESFORCE_CLIENT_ID,
            "client_secret": settings.SALESFORCE_CLIENT_SECRET,
            "refresh_token": config.refresh_token,
        },
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()

    config.access_token = data["access_token"]
    config.token_expiry = timezone.now() + timedelta(hours=1)
    config.save(update_fields=["access_token", "token_expiry"])
