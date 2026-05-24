"""Salesforce integration tests.

OAuth exchange + SF API calls are mocked — we don't talk to login.salesforce.com.
The goal is to pin down ownership-resolution, admin-only access, and the
OAuth callback wiring; the actual sync engine is exercised in Phase 5 tests.
"""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework.test import APIClient

from linkedin.models import LinkedInProfile, Membership, Organization
from salesforce_sync.client import refresh_token
from salesforce_sync.mapping import resolve_owner_to_profile
from salesforce_sync.models import (
    OwnershipMapping, SalesforceConfig,
)


@pytest.fixture
def org(db):
    return Organization.objects.create(name="Acme", slug="acme")


@pytest.fixture
def admin_user(db, org):
    u = User.objects.create_user("admin", "admin@acme.com", "pw")
    Membership.objects.create(user=u, organization=org, role=Membership.Role.ADMIN)
    return u


@pytest.fixture
def operator_user(db, org):
    u = User.objects.create_user("op", "op@acme.com", "pw")
    Membership.objects.create(user=u, organization=org, role=Membership.Role.OPERATOR)
    return u


@pytest.fixture
def op_profile(operator_user, org):
    return LinkedInProfile.objects.create(
        user=operator_user, organization=org,
        linkedin_username="op@li", linkedin_password="x", is_active=True,
    )


@pytest.fixture
def sf_settings(settings):
    settings.SALESFORCE_CLIENT_ID = "test_client"
    settings.SALESFORCE_CLIENT_SECRET = "test_secret"
    settings.SALESFORCE_REDIRECT_URI = "http://localhost:3000/sf/callback"
    return settings


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


# ───────────────────────── Mapping resolution ──────────────────────────


class TestMapping:
    def test_returns_none_without_match(self, db, org):
        assert resolve_owner_to_profile(org, "005000000000000", "Nobody", "no@nobody.com") is None

    def test_explicit_mapping_wins(self, db, org, op_profile):
        OwnershipMapping.objects.create(
            organization=org,
            sf_user_id="005AAA",
            sf_user_email="other@elsewhere.com",  # would not match op_profile.email
            linkedin_profile=op_profile,
        )
        result = resolve_owner_to_profile(org, "005AAA", "Other", "other@elsewhere.com")
        assert result == op_profile

    def test_email_match_auto_creates(self, db, org, op_profile, operator_user):
        # op_profile.user.email == "op@acme.com"
        result = resolve_owner_to_profile(org, "005BBB", "Op Name", "op@acme.com")
        assert result == op_profile
        # Mapping should now exist for next time.
        assert OwnershipMapping.objects.filter(
            organization=org, sf_user_id="005BBB",
        ).exists()

    def test_email_match_case_insensitive(self, db, org, op_profile):
        assert resolve_owner_to_profile(org, "005CCC", "", "OP@ACME.COM") == op_profile


# ─────────────────────────── OAuth API endpoints ───────────────────────


class TestOAuthAPI:
    def test_authorize_requires_admin(self, sf_settings, org, operator_user):
        resp = _client(operator_user).get("/api/salesforce/oauth/authorize/")
        assert resp.status_code == 403

    def test_authorize_returns_url(self, sf_settings, org, admin_user):
        resp = _client(admin_user).get(
            "/api/salesforce/oauth/authorize/",
            {"redirect_uri": "http://localhost:3000/cb"},
        )
        assert resp.status_code == 200
        url = resp.data["authorization_url"]
        assert "login.salesforce.com/services/oauth2/authorize" in url
        assert "client_id=test_client" in url
        assert "redirect_uri=http%3A%2F%2Flocalhost%3A3000%2Fcb" in url

    def test_callback_persists_config(self, sf_settings, org, admin_user):
        fake_tokens = {
            "access_token": "AT_xyz",
            "refresh_token": "RT_xyz",
            "instance_url": "https://acme.my.salesforce.com",
        }
        with patch("salesforce_sync.oauth.exchange_code", return_value=fake_tokens):
            resp = _client(admin_user).post(
                "/api/salesforce/oauth/callback/",
                {"code": "AUTHCODE", "redirect_uri": "http://localhost:3000/cb"},
                format="json",
            )
        assert resp.status_code == 201
        cfg = SalesforceConfig.objects.get(organization=org)
        assert cfg.access_token == "AT_xyz"
        assert cfg.refresh_token == "RT_xyz"
        assert cfg.instance_url == "https://acme.my.salesforce.com"
        assert cfg.is_active is True

    def test_config_endpoint_hides_tokens(self, sf_settings, org, admin_user):
        SalesforceConfig.objects.create(
            organization=org,
            instance_url="https://acme.my.salesforce.com",
            access_token="SECRET_AT",
            refresh_token="SECRET_RT",
            token_expiry=timezone.now() + timedelta(hours=1),
        )
        resp = _client(admin_user).get("/api/salesforce/config/")
        assert resp.status_code == 200
        body = resp.json()
        assert body["connected"] is True
        assert "access_token" not in body
        assert "refresh_token" not in body

    def test_disconnect_marks_inactive(self, sf_settings, org, admin_user):
        SalesforceConfig.objects.create(
            organization=org,
            instance_url="https://x", access_token="a", refresh_token="r",
            token_expiry=timezone.now() + timedelta(hours=1),
        )
        resp = _client(admin_user).delete("/api/salesforce/config/")
        assert resp.status_code == 204
        assert SalesforceConfig.objects.get(organization=org).is_active is False


# ────────────────────────── Token refresh ──────────────────────────────


class TestTokenRefresh:
    def test_refresh_updates_access_token(self, sf_settings, org):
        config = SalesforceConfig.objects.create(
            organization=org,
            instance_url="https://acme.my.salesforce.com",
            access_token="OLD",
            refresh_token="RT",
            token_expiry=timezone.now() - timedelta(minutes=5),
        )

        class _FakeResp:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return {"access_token": "NEW"}

        with patch("salesforce_sync.client.requests.post", return_value=_FakeResp()):
            refresh_token(config)

        config.refresh_from_db()
        assert config.access_token == "NEW"
        assert config.token_expiry > timezone.now()


# ───────────────────────── Mapping API scoping ─────────────────────────


class TestMappingAPI:
    def test_operator_can_list_only_own_org_mappings(self, db, org, operator_user, op_profile):
        other_org = Organization.objects.create(name="Other", slug="other")
        other_user = User.objects.create_user("o", "o@x.com", "pw")
        other_profile = LinkedInProfile.objects.create(
            user=other_user, organization=other_org,
            linkedin_username="o@li", linkedin_password="x", is_active=True,
        )
        # Mapping in operator_user's org
        OwnershipMapping.objects.create(
            organization=org, sf_user_id="005A",
            linkedin_profile=op_profile,
        )
        # Mapping in a different org
        OwnershipMapping.objects.create(
            organization=other_org, sf_user_id="005B",
            linkedin_profile=other_profile,
        )
        resp = _client(operator_user).get("/api/salesforce/mappings/")
        ids = {m["sf_user_id"] for m in resp.data["results"]}
        assert ids == {"005A"}
