"""Celery wrappers around the daemon's task-handler dispatch.

Design: the existing handlers in `linkedin/tasks/` (handle_connect,
handle_check_pending, handle_follow_up) are battle-tested. We do NOT rewrite
them. We wrap a single iteration of the daemon's loop in a Celery task that's
scoped to one LinkedInProfile, so the platform can run many users in parallel
without spinning up N daemon processes.

Three tasks:

* ``run_user_task_cycle(profile_id)`` — one cycle for one profile. Claim
  next ready task, dispatch the handler, mark completed/failed. If no task
  is ready, reconcile and return so Beat re-dispatches us later.
* ``schedule_all_active_profiles()`` — Beat fires this periodically. Fans
  out to one ``run_user_task_cycle`` per active profile that isn't already
  running.
* ``health_check()`` — Beat fires this periodically. Marks profiles as
  ``error`` if their last heartbeat is older than the staleness threshold.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from linkedin.daemon import _HANDLERS, _build_qualifiers, seconds_until_active
from linkedin.conf import CAMPAIGN_CONFIG
from linkedin.exceptions import AuthenticationError
from linkedin.models import Campaign, LinkedInProfile, Task
from linkedin.tasks.scheduler import bind_linkedin_profile, reconcile

logger = logging.getLogger(__name__)

# Profiles with no heartbeat for this many seconds are presumed crashed.
HEARTBEAT_STALE_SECONDS = 600  # 10 minutes


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def run_user_task_cycle(self, linkedin_profile_id: int) -> str | None:
    """Run one task-handler cycle for the given LinkedInProfile.

    Returns a short status string (mostly for tests / Flower visibility).
    Idempotent: if no task is ready, reconciles + returns.
    """
    from linkedin.browser.registry import get_or_create_session

    try:
        profile = LinkedInProfile.objects.get(pk=linkedin_profile_id)
    except LinkedInProfile.DoesNotExist:
        logger.warning("Profile %s missing — skipping", linkedin_profile_id)
        return "missing"

    if not profile.is_active or not profile.legal_accepted:
        logger.info("Profile %s inactive/unaccepted — skipping", profile)
        return "inactive"

    wait = seconds_until_active()
    if wait > 0:
        logger.info("Profile %s outside active hours — skipping cycle", profile)
        return "outside_active_hours"

    profile.daemon_status = LinkedInProfile.DaemonStatus.RUNNING
    profile.last_heartbeat = timezone.now()
    profile.save(update_fields=["daemon_status", "last_heartbeat"])

    try:
        session = get_or_create_session(profile)

        # Pick the campaign just like the daemon does: first non-freemium,
        # falling back to the first campaign overall.
        campaigns = list(session.campaigns)
        if not campaigns:
            logger.info("Profile %s has no campaigns — skipping", profile)
            return "no_campaigns"
        session.campaign = next(
            (c for c in campaigns if not c.is_freemium), campaigns[0],
        )

        qualifiers = _build_qualifiers(campaigns, CAMPAIGN_CONFIG)

        task = (
            Task.objects.filter(linkedin_profile=profile)
            .claim_next()
        )
        if task is None:
            reconcile(session)
            task = (
                Task.objects.filter(linkedin_profile=profile)
                .claim_next()
            )

        if task is None:
            logger.info("Profile %s queue empty after reconcile", profile)
            return "idle"

        # Per-task: switch session to the task's campaign before dispatch.
        campaign = Campaign.objects.filter(
            pk=task.payload.get("campaign_id"),
        ).first()
        if campaign is None:
            logger.error(
                "Task %s references missing campaign_id=%s",
                task.pk, task.payload.get("campaign_id"),
            )
            task.mark_failed()
            return "bad_campaign"
        session.campaign = campaign

        handler = _HANDLERS.get(task.task_type)
        if handler is None:
            logger.error("Unknown task type: %s", task.task_type)
            task.mark_failed()
            return "unknown_task_type"

        task.mark_running()
        try:
            with bind_linkedin_profile(profile):
                handler(task, session, qualifiers)
        except AuthenticationError:
            logger.warning("Session expired for %s — re-authenticating", profile)
            try:
                session.reauthenticate()
            except Exception:
                logger.exception("Re-auth failed for %s", profile)
            task.mark_failed()
            return "auth_failed"
        except Exception:
            logger.exception("Task %s failed", task)
            task.mark_failed()
            return "handler_failed"

        task.mark_completed()
        return "completed"

    except Exception as exc:
        profile.daemon_status = LinkedInProfile.DaemonStatus.ERROR
        profile.save(update_fields=["daemon_status"])
        logger.exception("Cycle errored for %s", profile)
        raise self.retry(exc=exc)

    finally:
        profile.refresh_from_db(fields=["daemon_status"])
        # Reset any transient status back to idle so the next cycle is dispatched.
        # RUNNING and OTP_REQUIRED are both "in-progress" states that must clear.
        if profile.daemon_status in (
            LinkedInProfile.DaemonStatus.RUNNING,
            LinkedInProfile.DaemonStatus.OTP_REQUIRED,
        ):
            profile.daemon_status = LinkedInProfile.DaemonStatus.IDLE
        profile.last_heartbeat = timezone.now()
        profile.save(update_fields=["daemon_status", "last_heartbeat"])


@shared_task
def schedule_all_active_profiles() -> int:
    """Beat-driven dispatcher: enqueue one ``run_user_task_cycle`` per
    active profile that's idle. Profiles already RUNNING get skipped so
    we don't double-dispatch a single browser session.

    Returns the number of cycles dispatched (for tests / metrics).
    """
    # Also recover profiles stuck in RUNNING/OTP_REQUIRED with a stale
    # heartbeat (> 5 min) — they crashed mid-cycle and need a new dispatch.
    stale_cutoff = timezone.now() - timedelta(minutes=3)
    LinkedInProfile.objects.filter(
        is_active=True,
        daemon_status__in=[
            LinkedInProfile.DaemonStatus.RUNNING,
            LinkedInProfile.DaemonStatus.OTP_REQUIRED,
        ],
        last_heartbeat__lt=stale_cutoff,
    ).update(daemon_status=LinkedInProfile.DaemonStatus.IDLE)

    active = LinkedInProfile.objects.filter(
        is_active=True,
        legal_accepted=True,
        daemon_status__in=[
            LinkedInProfile.DaemonStatus.IDLE,
            LinkedInProfile.DaemonStatus.ERROR,
        ],
    )
    dispatched = 0
    for profile in active:
        run_user_task_cycle.delay(profile.pk)
        dispatched += 1
    return dispatched


@shared_task
def health_check() -> int:
    """Mark profiles whose heartbeat is older than the staleness threshold
    as ``error``. The next ``schedule_all_active_profiles`` cycle will pick
    them up (errored is still eligible for re-dispatch) and the worker will
    re-establish the session.

    Returns the number of profiles flagged.
    """
    threshold = timezone.now() - timedelta(seconds=HEARTBEAT_STALE_SECONDS)
    return LinkedInProfile.objects.filter(
        daemon_status=LinkedInProfile.DaemonStatus.RUNNING,
        last_heartbeat__lt=threshold,
    ).update(daemon_status=LinkedInProfile.DaemonStatus.ERROR)
