"""Sync engine + collision detection + Celery polling.

The Salesforce API is mocked at the `simple_salesforce.Salesforce` level —
we never touch SF. Tests focus on the routing/state-mutation behavior:
ownership routing, idempotency, anti-collision, and that the SF Beat task
fans out to active configs only.
"""
from datetime import timedelta
from unittest.mock import patch, MagicMock

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from crm.models import Deal, Lead
from linkedin.enums import ProfileState
from linkedin.models import (
    Campaign, LinkedInProfile, Membership, Organization, Task,
)
from salesforce_sync.celery_tasks import poll_all_salesforce_orgs
from salesforce_sync.models import (
    OwnershipMapping, SalesforceConfig, SalesforceRecord, SyncLog,
)
from salesforce_sync.sync import run_sf_sync


@pytest.fixture
def org(db):
    return Organization.objects.create(name="Acme", slug="acme")


@pytest.fixture
def alice(db, org):
    u = User.objects.create_user("alice", "alice@acme.com", "pw")
    Membership.objects.create(user=u, organization=org, role=Membership.Role.OPERATOR)
    return u


@pytest.fixture
def alice_profile(alice, org):
    return LinkedInProfile.objects.create(
        user=alice, organization=org,
        linkedin_username="alice@li", linkedin_password="x", is_active=True,
    )


@pytest.fixture
def alice_campaign(alice, org):
    return Campaign.objects.create(name="Alice's outbound", organization=org, owner=alice)


@pytest.fixture
def sf_config(org):
    return SalesforceConfig.objects.create(
        organization=org,
        instance_url="https://acme.my.salesforce.com",
        access_token="AT",
        refresh_token="RT",
        token_expiry=timezone.now() + timedelta(hours=1),
    )


def _sf_lead_record(record_id, owner_id, owner_email, linkedin_url, owner_name="Owner"):
    return {
        "Id": record_id,
        "OwnerId": owner_id,
        "Owner": {"Name": owner_name, "Email": owner_email},
        "LinkedIn_Profile_URL__c": linkedin_url,
        "FirstName": "F", "LastName": "L", "Company": "Co", "Title": "VP",
    }


def _patch_sf_with(records_by_type):
    """Return a context manager that fakes simple_salesforce.Salesforce.query_all."""
    mock_sf = MagicMock()
    def _query_all(soql):
        if "FROM Lead" in soql:
            return {"records": records_by_type.get("Lead", [])}
        if "FROM Contact" in soql:
            return {"records": records_by_type.get("Contact", [])}
        return {"records": []}
    mock_sf.query_all.side_effect = _query_all
    return patch("salesforce_sync.sync.get_sf_client", return_value=mock_sf)


# ───────────────────────────── Engine ──────────────────────────────────


class TestRunSfSync:
    def test_imports_lead_routes_to_correct_profile(
        self, sf_config, org, alice, alice_profile, alice_campaign,
    ):
        records = {"Lead": [
            _sf_lead_record("00Q001", "005alice", "alice@acme.com", "https://www.linkedin.com/in/jane-doe/"),
        ]}
        with _patch_sf_with(records):
            log = run_sf_sync(org.pk)

        assert log.status == SyncLog.Status.COMPLETED
        assert log.records_found == 1
        assert log.records_created == 1

        lead = Lead.objects.get(public_identifier="jane-doe")
        assert lead.organization == org

        deal = Deal.objects.get(lead=lead, campaign=alice_campaign)
        assert deal.state == ProfileState.READY_TO_CONNECT.value

        # Connect task should land on Alice's profile via the scheduler hook.
        # NOTE: on_deal_state_entered only enqueues for PENDING/CONNECTED states,
        # not READY_TO_CONNECT — that's handled by the connect-loop seed in
        # reconcile. The state mutation itself is the contract.

    def test_records_sfrecord_audit(
        self, sf_config, org, alice, alice_profile, alice_campaign,
    ):
        records = {"Lead": [
            _sf_lead_record("00Q002", "005alice", "alice@acme.com", "https://www.linkedin.com/in/bob/"),
        ]}
        with _patch_sf_with(records):
            run_sf_sync(org.pk)

        rec = SalesforceRecord.objects.get(sf_record_id="00Q002")
        assert rec.linkedin_url == "https://www.linkedin.com/in/bob/"
        assert rec.automation_triggered is True
        assert rec.deal is not None

    def test_idempotent_second_run(
        self, sf_config, org, alice, alice_profile, alice_campaign,
    ):
        records = {"Lead": [
            _sf_lead_record("00Q003", "005alice", "alice@acme.com", "https://www.linkedin.com/in/idem/"),
        ]}
        with _patch_sf_with(records):
            run_sf_sync(org.pk)
            run_sf_sync(org.pk)

        assert Deal.objects.filter(lead__public_identifier="idem").count() == 1
        assert SalesforceRecord.objects.filter(sf_record_id="00Q003").count() == 1

    def test_unmapped_owner_skips(self, sf_config, org, alice_profile, alice_campaign):
        # No mapping, no email match → record is found but no deal created.
        records = {"Lead": [
            _sf_lead_record("00Q004", "005unknown", "stranger@elsewhere.com",
                            "https://www.linkedin.com/in/skipme/"),
        ]}
        with _patch_sf_with(records):
            log = run_sf_sync(org.pk)
        assert log.records_found == 1
        assert log.records_created == 0
        assert not Deal.objects.filter(lead__public_identifier="skipme").exists()

    def test_collision_blocks_second_operator(
        self, sf_config, org, alice, alice_profile, alice_campaign,
    ):
        # Pre-create a deal on alice's campaign already in PENDING — represents
        # another operator's in-flight outreach in the same org.
        existing_lead = Lead.objects.create(
            linkedin_url="https://www.linkedin.com/in/shared/",
            public_identifier="shared", organization=org,
        )
        Deal.objects.create(
            lead=existing_lead, campaign=alice_campaign,
            state=ProfileState.PENDING.value,
        )

        # Now bring in bob as a second operator whose SF record points to the
        # same lead — collision check should kick in.
        bob = User.objects.create_user("bob", "bob@acme.com", "pw")
        Membership.objects.create(user=bob, organization=org, role=Membership.Role.OPERATOR)
        bob_profile = LinkedInProfile.objects.create(
            user=bob, organization=org,
            linkedin_username="bob@li", linkedin_password="x", is_active=True,
        )
        bob_campaign = Campaign.objects.create(
            name="Bob's outbound", organization=org, owner=bob,
        )

        records = {"Lead": [
            _sf_lead_record("00Q005", "005bob", "bob@acme.com",
                            "https://www.linkedin.com/in/shared/"),
        ]}
        with _patch_sf_with(records):
            run_sf_sync(org.pk)

        # Bob does NOT get a deal on this lead.
        assert not Deal.objects.filter(lead=existing_lead, campaign=bob_campaign).exists()
        rec = SalesforceRecord.objects.get(sf_record_id="00Q005")
        assert rec.automation_triggered is False


# ──────────────────── Post-discovery dual outreach ─────────────────────


def _patch_sf_with_tasks(task_records, linkedin_url_by_who_id):
    """Fake get_sf_client for disco Task tests.

    Lead/Contact polling returns empty so _process_record is never called.
    sf.query() handles _get_linkedin_url_for_sf_id lookups via who_id.
    """
    mock_sf = MagicMock()

    def _query_all(soql):
        if "FROM Task" in soql:
            return {"records": task_records}
        return {"records": []}

    def _query(soql):
        # _get_linkedin_url_for_sf_id queries Lead then Contact by Id.
        for who_id, url in linkedin_url_by_who_id.items():
            if f"'{who_id}'" in soql:
                return {"records": [{"Id": who_id, "LinkedIn_Profile_URL__c": url}]}
        return {"records": []}

    mock_sf.query_all.side_effect = _query_all
    mock_sf.query.side_effect = _query
    return patch("salesforce_sync.sync.get_sf_client", return_value=mock_sf)


class TestDiscoOutreach:
    """Type 2: completed discovery task → dual-account connection requests."""

    @pytest.fixture
    def bob(self, db, org):
        u = User.objects.create_user("bob", "bob@acme.com", "pw")
        Membership.objects.create(user=u, organization=org, role=Membership.Role.ADMIN)
        return u

    @pytest.fixture
    def bob_profile(self, bob, org):
        return LinkedInProfile.objects.create(
            user=bob, organization=org,
            linkedin_username="bob@li", linkedin_password="x", is_active=True,
        )

    @pytest.fixture
    def org_with_admin(self, org, bob_profile):
        org.admin_outreach_profile = bob_profile
        org.save()
        return org

    def test_disco_task_creates_two_deals(
        self, sf_config, org_with_admin, alice, alice_profile, alice_campaign, bob_profile,
    ):
        """A completed disco SF Task creates owner + admin deals sharing disco_pair_id."""
        sf_task = {
            "Id": "00T001",
            "OwnerId": "005alice",
            "Owner": {"Name": "Alice", "Email": "alice@acme.com"},
            "WhoId": "003contact01",
            "WhatId": None,
        }

        with _patch_sf_with_tasks([sf_task], {"003contact01": "https://www.linkedin.com/in/disco-lead/"}):
            log = run_sf_sync(org_with_admin.pk)

        assert log.status == SyncLog.Status.COMPLETED

        lead = Lead.objects.get(public_identifier="disco-lead")
        deals = Deal.objects.filter(lead=lead)
        assert deals.count() == 2

        pair_ids = set(d.disco_pair_id for d in deals)
        assert len(pair_ids) == 1
        assert None not in pair_ids

        campaigns = {d.campaign for d in deals}
        owners = {d.campaign.owner for d in deals}
        assert alice in owners
        assert bob_profile.user in owners

        # Both are post_disco campaigns.
        for d in deals:
            assert d.campaign.outreach_type == Campaign.OutreachType.POST_DISCO

    def test_disco_task_idempotent(
        self, sf_config, org_with_admin, alice, alice_profile, alice_campaign, bob_profile,
    ):
        """Running the sync twice for the same Task creates no extra deals."""
        sf_task = {
            "Id": "00T002",
            "OwnerId": "005alice",
            "Owner": {"Name": "Alice", "Email": "alice@acme.com"},
            "WhoId": "003idm01",
            "WhatId": None,
        }
        with _patch_sf_with_tasks([sf_task], {"003idm01": "https://www.linkedin.com/in/idm-lead/"}):
            run_sf_sync(org_with_admin.pk)
            run_sf_sync(org_with_admin.pk)

        lead = Lead.objects.get(public_identifier="idm-lead")
        assert Deal.objects.filter(lead=lead).count() == 2

    def test_disco_pair_bypasses_cold_collision_check(
        self, sf_config, org_with_admin, alice, alice_profile, alice_campaign, bob_profile,
    ):
        """The admin + owner disco deals don't block each other via collision check."""
        # Pre-existing cold deal for alice on same lead must NOT block the disco pair.
        existing_lead = Lead.objects.create(
            linkedin_url="https://www.linkedin.com/in/was-cold/",
            public_identifier="was-cold", organization=org_with_admin,
        )
        Deal.objects.create(
            lead=existing_lead, campaign=alice_campaign,
            state=ProfileState.COMPLETED.value,
        )

        sf_task = {
            "Id": "00T003",
            "OwnerId": "005alice",
            "Owner": {"Name": "Alice", "Email": "alice@acme.com"},
            "WhoId": "003cold01",
            "WhatId": None,
        }

        with _patch_sf_with_tasks([sf_task], {"003cold01": "https://www.linkedin.com/in/was-cold/"}):
            run_sf_sync(org_with_admin.pk)

        # Cold deal still there + two new disco deals.
        all_deals = Deal.objects.filter(lead=existing_lead)
        post_disco = [d for d in all_deals if d.disco_pair_id is not None]
        assert len(post_disco) == 2

    def test_no_admin_profile_creates_owner_deal_only(
        self, sf_config, sf_config_no_admin, org, alice, alice_profile, alice_campaign,
    ):
        """Without admin_outreach_profile, only the owner deal is created."""
        sf_task = {
            "Id": "00T004",
            "OwnerId": "005alice",
            "Owner": {"Name": "Alice", "Email": "alice@acme.com"},
            "WhoId": "003single01",
            "WhatId": None,
        }

        with _patch_sf_with_tasks([sf_task], {"003single01": "https://www.linkedin.com/in/single/"}):
            run_sf_sync(org.pk)

        lead = Lead.objects.get(public_identifier="single")
        deals = Deal.objects.filter(lead=lead, disco_pair_id__isnull=False)
        assert deals.count() == 1
        assert deals.first().campaign.owner == alice

    @pytest.fixture
    def sf_config_no_admin(self, db, org):
        """sf_config without admin_outreach_profile on org (org.admin_outreach_profile is None)."""
        from datetime import timedelta
        return SalesforceConfig.objects.filter(organization=org).first() or \
            SalesforceConfig.objects.create(
                organization=org,
                instance_url="https://acme.my.salesforce.com",
                access_token="AT", refresh_token="RT",
                token_expiry=timezone.now() + timedelta(hours=1),
            )


# ─────────────────────────── Beat fan-out ──────────────────────────────


class TestBeatFanout:
    def test_polls_only_active_configs(self, db):
        org1 = Organization.objects.create(name="O1", slug="o1")
        org2 = Organization.objects.create(name="O2", slug="o2")
        SalesforceConfig.objects.create(
            organization=org1, instance_url="https://x", access_token="a",
            refresh_token="r", token_expiry=timezone.now() + timedelta(hours=1),
            is_active=True,
        )
        SalesforceConfig.objects.create(
            organization=org2, instance_url="https://x", access_token="a",
            refresh_token="r", token_expiry=timezone.now() + timedelta(hours=1),
            is_active=False,
        )

        with patch("salesforce_sync.sync.run_sf_sync") as run:
            assert poll_all_salesforce_orgs() == 1
            run.assert_called_once_with(org1.pk)
