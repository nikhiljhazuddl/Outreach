"""Salesforce OAuth2 Web Server Flow.

Frontend pushes the user to ``get_authorization_url()`` → SF redirects back
to our callback with ``?code=…`` → we exchange the code for tokens via
``exchange_code()``.
"""
from __future__ import annotations

from urllib.parse import urlencode

import requests
from django.conf import settings

SF_LOGIN_HOST = "https://login.salesforce.com"


def get_authorization_url(redirect_uri: str, state: str | None = None) -> str:
    params = {
        "response_type": "code",
        "client_id": settings.SALESFORCE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "scope": "api refresh_token",
    }
    if state:
        params["state"] = state
    return f"{SF_LOGIN_HOST}/services/oauth2/authorize?{urlencode(params)}"


def exchange_code(code: str, redirect_uri: str) -> dict:
    """Exchange an authorization code for access/refresh tokens.

    Returns SF's raw response dict: ``access_token``, ``refresh_token``,
    ``instance_url``, ``id``, ``token_type``, ``signature``, ``issued_at``.
    """
    response = requests.post(
        f"{SF_LOGIN_HOST}/services/oauth2/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": settings.SALESFORCE_CLIENT_ID,
            "client_secret": settings.SALESFORCE_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()
