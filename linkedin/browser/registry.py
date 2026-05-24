# linkedin/browser/registry.py
from __future__ import annotations

import logging
import threading

logger = logging.getLogger(__name__)

# Process-local cache of live browser sessions, keyed by LinkedInProfile.pk.
# Sessions hold Playwright resources (browser, context, page) that are NOT
# safe to share across processes — each Celery worker process gets its own
# cache. The lock guards the dict against concurrent first-touch within a
# worker that's configured for thread-pool concurrency.
_sessions: dict[int, "AccountSession"] = {}
_sessions_lock = threading.Lock()


def get_or_create_session(linkedin_profile) -> "AccountSession":
    from linkedin.browser.session import AccountSession

    pk = linkedin_profile.pk
    with _sessions_lock:
        if pk not in _sessions:
            _sessions[pk] = AccountSession(linkedin_profile)
            logger.debug("Created new account session for %s", linkedin_profile)
        return _sessions[pk]


def drop_session(linkedin_profile) -> None:
    """Remove a cached session (e.g. after a worker decides to recycle it).

    Caller is responsible for closing the AccountSession beforehand if it
    owns live Playwright resources.
    """
    with _sessions_lock:
        _sessions.pop(linkedin_profile.pk, None)


def get_first_active_profile():
    """Return the first active LinkedInProfile, or None."""
    from linkedin.models import LinkedInProfile

    return LinkedInProfile.objects.filter(is_active=True).select_related("user").first()


def resolve_profile(username: str | None = None):
    """Resolve a LinkedInProfile from an optional username, falling back to first active."""
    if username:
        from linkedin.models import LinkedInProfile

        return LinkedInProfile.objects.select_related("user").filter(
            user__username=username,
        ).first()
    return get_first_active_profile()


def cli_parser(description: str):
    """Bootstrap Django and return an ArgumentParser with ``--handle``.

    Call from ``if __name__ == "__main__"`` blocks. Sets up Django,
    configures logging, and returns a parser with ``--handle`` pre-added.
    After adding extra arguments, call ``cli_session(args)`` to get the session.
    """
    import argparse
    import os

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "linkedin.django_settings")

    import django
    django.setup()

    from linkedin.logging import configure_logging
    configure_logging(level=logging.DEBUG)

    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--handle", default=None, help="Django username (default: first active profile)")
    return parser


def cli_session(args) -> "AccountSession":
    """Resolve profile from parsed args, create session, set default campaign."""
    linkedin_profile = resolve_profile(args.handle)
    if not linkedin_profile:
        logger.error("No active LinkedInProfile found.")
        raise SystemExit(1)

    session = get_or_create_session(linkedin_profile)
    if not session.campaigns:
        logger.error("No campaigns found for %s.", linkedin_profile)
        raise SystemExit(1)
    session.campaign = session.campaigns[0]
    return session
