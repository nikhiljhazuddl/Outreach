"""Multi-user / per-org isolation tests.

Spec contract (per the implementation doc, §2.1): every API view must filter
by the requesting user. These tests pin down the queryset-scoping rules so
the contract can't silently regress.
"""
import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient

from crm.models import Deal, Lead
from linkedin.models import (
    Campaign,
    LinkedInProfile,
    Membership,
    Organization,
    Task,
)
from linkedin.tasks.scheduler import bind_linkedin_profile, enqueue_connect


# ───────────────────────────── Fixtures ────────────────────────────────


@pytest.fixture
def two_orgs(db):
    org_a = Organization.objects.create(name="Org A", slug="org-a")
    org_b = Organization.objects.create(name="Org B", slug="org-b")
    return org_a, org_b


@pytest.fixture
def org_users(two_orgs):
    org_a, org_b = two_orgs

    alice = User.objects.create_user("alice", "alice@example.com", "pw")
    bob = User.objects.create_user("bob", "bob@example.com", "pw")
    carol = User.objects.create_user("carol", "carol@example.com", "pw")  # different org

    Membership.objects.create(user=alice, organization=org_a, role=Membership.Role.OPERATOR)
    Membership.objects.create(user=bob, organization=org_a, role=Membership.Role.ADMIN)
    Membership.objects.create(user=carol, organization=org_b, role=Membership.Role.OPERATOR)

    return {"alice": alice, "bob": bob, "carol": carol, "org_a": org_a, "org_b": org_b}


@pytest.fixture
def populated(org_users):
    """Each user gets a campaign, a LinkedIn profile, a lead, a deal."""
    out = {}
    for name in ("alice", "bob", "carol"):
        user = org_users[name]
        org = org_users["org_a"] if name in ("alice", "bob") else org_users["org_b"]

        profile = LinkedInProfile.objects.create(
            user=user,
            organization=org,
            linkedin_username=f"{name}@li",
            linkedin_password="x",
        )
        campaign = Campaign.objects.create(
            name=f"{name}'s campaign", organization=org, owner=user,
        )
        lead = Lead.objects.create(
            linkedin_url=f"https://www.linkedin.com/in/{name}-lead/",
            public_identifier=f"{name}-lead",
            organization=org,
        )
        deal = Deal.objects.create(lead=lead, campaign=campaign)
        out[name] = {"profile": profile, "campaign": campaign, "lead": lead, "deal": deal}
    return out


def _client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


# ───────────────────────────── Model layer ─────────────────────────────


class TestModels:
    def test_membership_unique_per_org(self, org_users):
        with pytest.raises(Exception):
            Membership.objects.create(
                user=org_users["alice"],
                organization=org_users["org_a"],
                role=Membership.Role.VIEWER,
            )

    def test_organization_default_exists_from_data_migration(self, db):
        # The 0009 data migration must have left a Default org behind for
        # any pre-existing single-user install.
        assert Organization.objects.filter(slug="default").exists()


# ─────────────────────────── Scheduler scoping ─────────────────────────


class TestSchedulerScoping:
    def test_enqueue_scopes_to_bound_profile(self, populated):
        alice_profile = populated["alice"]["profile"]
        bob_profile = populated["bob"]["profile"]
        campaign_id = populated["alice"]["campaign"].pk

        with bind_linkedin_profile(alice_profile):
            enqueue_connect(campaign_id, delay_seconds=0)

        task = Task.objects.get(payload__campaign_id=campaign_id)
        assert task.linkedin_profile_id == alice_profile.pk
        assert task.linkedin_profile_id != bob_profile.pk

    def test_dedup_does_not_collide_across_profiles(self, populated):
        """Same (task_type, payload) is allowed for two different profiles."""
        a_profile = populated["alice"]["profile"]
        b_profile = populated["bob"]["profile"]
        campaign_id = populated["alice"]["campaign"].pk

        with bind_linkedin_profile(a_profile):
            enqueue_connect(campaign_id, delay_seconds=0)
        with bind_linkedin_profile(b_profile):
            enqueue_connect(campaign_id, delay_seconds=0)

        assert Task.objects.filter(payload__campaign_id=campaign_id).count() == 2


# ─────────────────────────── API permission/scoping ────────────────────


class TestCampaignAPI:
    def test_operator_sees_only_own_campaigns(self, populated, org_users):
        resp = _client(org_users["alice"]).get("/api/campaigns/")
        assert resp.status_code == 200
        names = {c["name"] for c in resp.data["results"]}
        assert "alice's campaign" in names
        assert "bob's campaign" not in names
        assert "carol's campaign" not in names

    def test_admin_sees_all_campaigns_in_org(self, populated, org_users):
        resp = _client(org_users["bob"]).get("/api/campaigns/")
        names = {c["name"] for c in resp.data["results"]}
        assert "alice's campaign" in names
        assert "bob's campaign" in names
        assert "carol's campaign" not in names  # different org

    def test_cross_org_user_sees_nothing(self, populated, org_users):
        resp = _client(org_users["carol"]).get("/api/campaigns/")
        names = {c["name"] for c in resp.data["results"]}
        assert names == {"carol's campaign"}


class TestDealAPI:
    def test_operator_only_sees_own_deals(self, populated, org_users):
        resp = _client(org_users["alice"]).get("/api/deals/")
        ids = {d["id"] for d in resp.data["results"]}
        assert populated["alice"]["deal"].pk in ids
        assert populated["bob"]["deal"].pk not in ids


class TestLeadAPI:
    def test_lead_visibility_follows_deals(self, populated, org_users):
        resp = _client(org_users["alice"]).get("/api/leads/")
        urls = {l["linkedin_url"] for l in resp.data["results"]}
        assert populated["alice"]["lead"].linkedin_url in urls
        assert populated["bob"]["lead"].linkedin_url not in urls


class TestProfileAPI:
    def test_operator_sees_only_own_profile(self, populated, org_users):
        resp = _client(org_users["alice"]).get("/api/linkedin-profiles/")
        usernames = {p["user_username"] for p in resp.data["results"]}
        assert usernames == {"alice"}

    def test_start_pause_owner_only(self, populated, org_users):
        bob_profile = populated["bob"]["profile"]
        resp = _client(org_users["alice"]).post(f"/api/linkedin-profiles/{bob_profile.pk}/start/")
        assert resp.status_code == 403

    def test_start_toggles_daemon_status(self, populated, org_users):
        alice_profile = populated["alice"]["profile"]
        alice_profile.is_active = False
        alice_profile.save(update_fields=["is_active"])
        resp = _client(org_users["alice"]).post(f"/api/linkedin-profiles/{alice_profile.pk}/start/")
        assert resp.status_code == 200
        alice_profile.refresh_from_db()
        assert alice_profile.is_active is True

    def test_password_is_write_only(self, populated, org_users):
        resp = _client(org_users["alice"]).get("/api/linkedin-profiles/")
        for p in resp.data["results"]:
            assert "linkedin_password" not in p


class TestDashboard:
    def test_user_sees_own_data(self, populated, org_users):
        resp = _client(org_users["alice"]).get("/api/dashboard/")
        assert resp.status_code == 200
        assert resp.data["user"]["username"] == "alice"
        assert resp.data["campaigns"]["count"] == 1

    def test_user_id_query_param_requires_privilege(self, populated, org_users):
        # alice (operator) cannot view bob's dashboard.
        alice_id = org_users["alice"].pk
        bob_id = org_users["bob"].pk
        resp = _client(org_users["alice"]).get(f"/api/dashboard/?user_id={bob_id}")
        assert resp.status_code == 403

        # bob (admin) can view alice's dashboard.
        resp = _client(org_users["bob"]).get(f"/api/dashboard/?user_id={alice_id}")
        assert resp.status_code == 200
        assert resp.data["user"]["username"] == "alice"

    def test_cross_org_dashboard_blocked(self, populated, org_users):
        # bob (admin in org A) cannot view carol's dashboard (org B).
        carol_id = org_users["carol"].pk
        resp = _client(org_users["bob"]).get(f"/api/dashboard/?user_id={carol_id}")
        assert resp.status_code == 403


class TestAuth:
    def test_unauthenticated_blocked(self, populated):
        resp = APIClient().get("/api/campaigns/")
        assert resp.status_code in (401, 403)

    def test_jwt_token_obtain(self, org_users):
        resp = APIClient().post("/api/auth/token/", {"username": "alice", "password": "pw"}, format="json")
        assert resp.status_code == 200
        assert "access" in resp.data
        assert "refresh" in resp.data
