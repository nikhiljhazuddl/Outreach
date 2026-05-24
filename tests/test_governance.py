"""Phase 6: admin governance tests.

Covers the admin-only flows that weren't in scope for the earlier phases:
inviting new users, the org-wide dashboard endpoint, and the CSV export.
"""
import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from crm.models import Deal, Lead
from linkedin.enums import ProfileState
from linkedin.models import (
    ActionLog, Campaign, LinkedInProfile, Membership, Organization,
)


@pytest.fixture
def org(db):
    return Organization.objects.create(name="Acme", slug="acme")


@pytest.fixture
def admin(db, org):
    u = User.objects.create_user("admin", "admin@acme.com", "pw")
    Membership.objects.create(user=u, organization=org, role=Membership.Role.ADMIN)
    return u


@pytest.fixture
def operator(db, org):
    u = User.objects.create_user("op", "op@acme.com", "pw")
    Membership.objects.create(user=u, organization=org, role=Membership.Role.OPERATOR)
    return u


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


# ──────────────────────────── Invite ────────────────────────────────────


class TestInvite:
    def test_admin_can_invite(self, org, admin):
        resp = _client(admin).post(
            f"/api/organizations/{org.pk}/invite/",
            {"email": "newby@acme.com", "username": "newby", "role": "operator"},
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["username"] == "newby"
        assert resp.data["temporary_password"]
        assert User.objects.filter(username="newby").exists()
        assert Membership.objects.filter(
            user__username="newby", organization=org,
        ).exists()

    def test_operator_cannot_invite(self, org, operator):
        resp = _client(operator).post(
            f"/api/organizations/{org.pk}/invite/",
            {"email": "x@x.com", "username": "x"}, format="json",
        )
        assert resp.status_code == 403

    def test_duplicate_username_rejected(self, org, admin, operator):
        resp = _client(admin).post(
            f"/api/organizations/{org.pk}/invite/",
            {"email": "z@x.com", "username": "op"}, format="json",
        )
        assert resp.status_code == 400


# ─────────────────────── Membership role changes ────────────────────────


class TestMembershipMutation:
    def test_admin_can_change_role(self, org, admin, operator):
        membership = Membership.objects.get(user=operator, organization=org)
        resp = _client(admin).patch(
            f"/api/memberships/{membership.pk}/",
            {"role": "viewer"}, format="json",
        )
        assert resp.status_code == 200
        membership.refresh_from_db()
        assert membership.role == Membership.Role.VIEWER

    def test_operator_cannot_change_role(self, org, operator):
        membership = Membership.objects.get(user=operator, organization=org)
        resp = _client(operator).patch(
            f"/api/memberships/{membership.pk}/",
            {"role": "admin"}, format="json",
        )
        assert resp.status_code == 403


# ────────────────────────── Org dashboard ───────────────────────────────


class TestOrgDashboard:
    def test_aggregates_org_metrics(self, org, admin, operator):
        # Set up a populated profile + campaign + actions for the operator.
        profile = LinkedInProfile.objects.create(
            user=operator, organization=org,
            linkedin_username="op@li", linkedin_password="x", is_active=True,
        )
        campaign = Campaign.objects.create(name="Op outbound", organization=org, owner=operator)
        for _ in range(3):
            ActionLog.objects.create(
                linkedin_profile=profile, campaign=campaign,
                action_type=ActionLog.ActionType.CONNECT,
            )
        lead = Lead.objects.create(
            linkedin_url="https://www.linkedin.com/in/x/", public_identifier="x",
            organization=org,
        )
        Deal.objects.create(lead=lead, campaign=campaign, state=ProfileState.CONNECTED.value)

        resp = _client(admin).get(f"/api/dashboard/org/{org.pk}/")
        assert resp.status_code == 200
        totals = resp.data["totals_7d"]
        assert totals["connects_sent"] == 3
        assert totals["accepted"] == 1
        assert totals["operators"] == 1
        # Per-user row exists for the operator.
        usernames = [u["user"]["username"] for u in resp.data["per_user"]]
        assert "op" in usernames

    def test_operator_role_blocked(self, org, operator):
        resp = _client(operator).get(f"/api/dashboard/org/{org.pk}/")
        assert resp.status_code == 403


# ───────────────────────────── CSV export ───────────────────────────────


class TestCsvExport:
    def test_returns_csv(self, org, admin, operator):
        campaign = Campaign.objects.create(name="Export campaign", organization=org, owner=operator)
        lead = Lead.objects.create(
            linkedin_url="https://www.linkedin.com/in/exp/",
            public_identifier="exp", organization=org,
        )
        Deal.objects.create(lead=lead, campaign=campaign, state=ProfileState.QUALIFIED.value)

        resp = _client(admin).get(f"/api/exports/org/{org.pk}/deals.csv")
        assert resp.status_code == 200
        assert resp["Content-Type"].startswith("text/csv")
        body = b"".join(resp.streaming_content).decode()
        assert "deal_id,campaign,campaign_owner" in body
        assert "exp" in body
        assert "op" in body  # owner column

    def test_operator_blocked(self, org, operator):
        resp = _client(operator).get(f"/api/exports/org/{org.pk}/deals.csv")
        assert resp.status_code == 403
