"""Celery task wrapper tests.

We don't start a real Celery worker — the tasks are plain functions, so we
call them directly. Browser / handler dispatch is mocked: the goal is to
pin down the wrapper logic (profile scoping, heartbeat, status transitions,
dispatch fan-out) without dragging in Playwright.
"""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from linkedin import celery_tasks
from linkedin.celery_tasks import (
    HEARTBEAT_STALE_SECONDS,
    health_check,
    run_user_task_cycle,
    schedule_all_active_profiles,
)
from linkedin.models import (
    Campaign,
    LinkedInProfile,
    Organization,
    Task,
)


# ───────────────────────────── Fixtures ────────────────────────────────


@pytest.fixture
def org(db):
    return Organization.objects.create(name="Test Org", slug="test-org")


@pytest.fixture
def user(db):
    return User.objects.create_user("worker-user", "worker@example.com", "pw")


@pytest.fixture
def profile(db, user, org):
    return LinkedInProfile.objects.create(
        user=user,
        organization=org,
        linkedin_username="worker@li",
        linkedin_password="x",
        is_active=True,
        legal_accepted=True,
    )


@pytest.fixture
def campaign(db, user, org):
    c = Campaign.objects.create(name="Worker Campaign", organization=org, owner=user)
    c.users.add(user)
    return c


@pytest.fixture
def patched_session(profile, campaign):
    """Replace get_or_create_session with a stub so no Playwright launches."""

    class _StubSession:
        def __init__(self):
            self.linkedin_profile = profile
            self.campaigns = [campaign]
            self.campaign = None

        def ensure_browser(self):
            pass

        def reauthenticate(self):
            pass

    stub = _StubSession()
    with patch("linkedin.browser.registry.get_or_create_session", return_value=stub):
        yield stub


@pytest.fixture(autouse=True)
def _skip_active_hours_check():
    with patch.object(celery_tasks, "seconds_until_active", return_value=0):
        yield


@pytest.fixture(autouse=True)
def _skip_qualifier_build():
    """_build_qualifiers loads sklearn models — bypass it for these tests."""
    with patch.object(celery_tasks, "_build_qualifiers", return_value={}):
        yield


# ─────────────────────────── run_user_task_cycle ───────────────────────


class TestRunUserTaskCycle:
    def test_inactive_profile_returns_inactive(self, profile, patched_session):
        profile.is_active = False
        profile.save(update_fields=["is_active"])
        assert run_user_task_cycle(profile.pk) == "inactive"

    def test_missing_profile_returns_missing(self, db):
        assert run_user_task_cycle(99999) == "missing"

    def test_idle_when_no_tasks(self, profile, patched_session):
        # reconcile will seed a connect task, then claim_next picks it up.
        # To exercise the "still idle" branch, patch reconcile to no-op.
        with patch.object(celery_tasks, "reconcile"):
            assert run_user_task_cycle(profile.pk) == "idle"
        profile.refresh_from_db()
        assert profile.daemon_status == LinkedInProfile.DaemonStatus.IDLE
        assert profile.last_heartbeat is not None

    def test_dispatches_handler_and_marks_completed(self, profile, campaign, patched_session):
        task = Task.objects.create(
            task_type=Task.TaskType.CONNECT,
            scheduled_at=timezone.now(),
            payload={"campaign_id": campaign.pk},
            linkedin_profile=profile,
        )
        # Stub the connect handler to a no-op so we don't drive Playwright.
        called = {}

        def fake_handler(task_arg, session, qualifiers):
            called["task"] = task_arg
            called["session"] = session

        with patch.dict(
            celery_tasks._HANDLERS,
            {Task.TaskType.CONNECT: fake_handler},
            clear=False,
        ):
            result = run_user_task_cycle(profile.pk)

        assert result == "completed"
        task.refresh_from_db()
        assert task.status == Task.Status.COMPLETED
        assert called["task"].pk == task.pk

    def test_handler_failure_marks_task_failed(self, profile, campaign, patched_session):
        task = Task.objects.create(
            task_type=Task.TaskType.CONNECT,
            scheduled_at=timezone.now(),
            payload={"campaign_id": campaign.pk},
            linkedin_profile=profile,
        )

        def boom(*a, **kw):
            raise RuntimeError("handler exploded")

        with patch.dict(
            celery_tasks._HANDLERS,
            {Task.TaskType.CONNECT: boom},
            clear=False,
        ):
            result = run_user_task_cycle(profile.pk)

        assert result == "handler_failed"
        task.refresh_from_db()
        assert task.status == Task.Status.FAILED

    def test_only_claims_own_tasks(self, profile, campaign, patched_session, db, org):
        """A task bound to another profile must not be picked up."""
        other_user = User.objects.create_user("other", "other@example.com", "pw")
        other_profile = LinkedInProfile.objects.create(
            user=other_user, organization=org,
            linkedin_username="other@li", linkedin_password="x",
            is_active=True, legal_accepted=True,
        )
        other_task = Task.objects.create(
            task_type=Task.TaskType.CONNECT,
            scheduled_at=timezone.now(),
            payload={"campaign_id": campaign.pk},
            linkedin_profile=other_profile,
        )
        with patch.object(celery_tasks, "reconcile"):
            result = run_user_task_cycle(profile.pk)

        assert result == "idle"
        other_task.refresh_from_db()
        assert other_task.status == Task.Status.PENDING


# ─────────────────────────── schedule_all_active_profiles ──────────────


class TestScheduleAll:
    def test_dispatches_one_per_active_profile(self, db, org):
        for n in range(3):
            user = User.objects.create_user(f"u{n}", f"u{n}@x.com", "pw")
            LinkedInProfile.objects.create(
                user=user, organization=org,
                linkedin_username=f"u{n}@li", linkedin_password="x",
                is_active=True, legal_accepted=True,
            )
        # Inactive profile must be skipped.
        u_inactive = User.objects.create_user("inactive", "i@x.com", "pw")
        LinkedInProfile.objects.create(
            user=u_inactive, organization=org,
            linkedin_username="i@li", linkedin_password="x",
            is_active=False, legal_accepted=True,
        )

        with patch.object(celery_tasks.run_user_task_cycle, "delay") as delay:
            dispatched = schedule_all_active_profiles()
            assert dispatched == 3
            assert delay.call_count == 3

    def test_skips_currently_running_profile(self, profile):
        profile.daemon_status = LinkedInProfile.DaemonStatus.RUNNING
        profile.save(update_fields=["daemon_status"])
        with patch.object(celery_tasks.run_user_task_cycle, "delay") as delay:
            assert schedule_all_active_profiles() == 0
            delay.assert_not_called()


# ───────────────────────────── health_check ────────────────────────────


class TestHealthCheck:
    def test_marks_stale_running_profile_as_error(self, profile):
        profile.daemon_status = LinkedInProfile.DaemonStatus.RUNNING
        profile.last_heartbeat = timezone.now() - timedelta(seconds=HEARTBEAT_STALE_SECONDS + 60)
        profile.save(update_fields=["daemon_status", "last_heartbeat"])

        flagged = health_check()
        profile.refresh_from_db()
        assert flagged == 1
        assert profile.daemon_status == LinkedInProfile.DaemonStatus.ERROR

    def test_does_not_touch_fresh_heartbeat(self, profile):
        profile.daemon_status = LinkedInProfile.DaemonStatus.RUNNING
        profile.last_heartbeat = timezone.now()
        profile.save(update_fields=["daemon_status", "last_heartbeat"])
        assert health_check() == 0
        profile.refresh_from_db()
        assert profile.daemon_status == LinkedInProfile.DaemonStatus.RUNNING
