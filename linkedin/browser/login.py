# linkedin/browser/login.py
import logging
import time

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from termcolor import colored

from linkedin.browser.nav import goto_page, human_type, resolve_locator
from linkedin.conf import (
    BROWSER_DEFAULT_TIMEOUT_MS,
    BROWSER_LOGIN_TIMEOUT_MS,
    BROWSER_SLOW_MO,
)

logger = logging.getLogger(__name__)

OTP_POLL_INTERVAL_S = 5   # how often to check the DB for a submitted OTP
OTP_WAIT_TIMEOUT_S = 300  # 5 minutes before giving up

OTP_INPUT_LOCATORS = [
    lambda p: p.locator('input[name="pin"]'),
    lambda p: p.locator('input[autocomplete="one-time-code"]'),
    lambda p: p.locator('input[id*="otp"]'),
    lambda p: p.locator('input[id*="pin"]'),
    lambda p: p.locator('input[type="text"]').first,
]

LINKEDIN_LOGIN_URL = "https://www.linkedin.com/login"
LINKEDIN_FEED_URL = "https://www.linkedin.com/feed/"

EMAIL_LOCATORS = [
    lambda p: p.get_by_role("textbox", name="Email or phone"),
    lambda p: p.get_by_label("Email or phone"),
    lambda p: p.locator('input[autocomplete="webauthn"]'),
    lambda p: p.locator('input[name="session_key"]'),
    lambda p: p.locator('input#username'),
    lambda p: p.locator('form input[type="text"]'),
]

PASSWORD_LOCATORS = [
    lambda p: p.locator('input[type="password"]'),
    lambda p: p.locator('input[autocomplete="current-password"]'),
    lambda p: p.get_by_role("textbox", name="Password"),
    lambda p: p.get_by_label("Password"),
    lambda p: p.locator('input[name="session_password"]'),
    lambda p: p.locator('input#password'),
]

SUBMIT_LOCATORS = [
    lambda p: p.locator("form").get_by_role("button", name="Sign in", exact=True),
    lambda p: p.get_by_role("button", name="Sign in", exact=True),
    lambda p: p.locator('form button[type="submit"]'),
    lambda p: p.locator('button[type="submit"]'),
]

COMPLY_LOCATORS = [
    lambda p: p.locator('button#content__button--primary--muted'),
    lambda p: p.get_by_role("button", name="Agree to comply", exact=True),
    lambda p: p.locator('button.content__button--primary'),
]

COMPLY_PROBE_TIMEOUT_MS = 5000


def dismiss_comply_gate(page, timeout_ms: int = COMPLY_PROBE_TIMEOUT_MS) -> bool:
    """Click LinkedIn's 'Agree to comply' interstitial if present. Return True if clicked."""
    for factory in COMPLY_LOCATORS:
        locator = factory(page).first
        try:
            locator.wait_for(state="visible", timeout=timeout_ms)
        except PlaywrightTimeoutError:
            continue
        logger.info(colored("Dismissing 'Agree to comply' interstitial", "yellow"))
        locator.click()
        return True
    return False


def _wait_for_otp(session: "AccountSession") -> str:
    """Signal otp_required status, then poll the DB until the user submits an OTP."""
    from linkedin.models import LinkedInProfile

    lp = session.linkedin_profile
    logger.warning(colored("LinkedIn OTP challenge detected – waiting for user to submit OTP", "yellow") + f" for {session}")

    lp.daemon_status = LinkedInProfile.DaemonStatus.OTP_REQUIRED
    lp.pending_otp = ""
    lp.save(update_fields=["daemon_status", "pending_otp"])

    waited = 0
    while waited < OTP_WAIT_TIMEOUT_S:
        time.sleep(OTP_POLL_INTERVAL_S)
        waited += OTP_POLL_INTERVAL_S
        lp.refresh_from_db(fields=["pending_otp"])
        if lp.pending_otp.strip():
            otp = lp.pending_otp.strip()
            logger.info(colored(f"OTP received: {otp}", "green") + f" for {session}")
            # Clear it so it can't be replayed
            lp.pending_otp = ""
            lp.save(update_fields=["pending_otp"])
            return otp

    raise RuntimeError(f"OTP not submitted within {OTP_WAIT_TIMEOUT_S}s for {session}")


def _handle_checkpoint(session: "AccountSession"):
    """Detect OTP input on the challenge page and submit the code from DB."""
    page = session.page
    otp = _wait_for_otp(session)

    # Try to find an OTP input field and fill it
    otp_input = None
    for factory in OTP_INPUT_LOCATORS:
        locator = factory(page).first
        try:
            locator.wait_for(state="visible", timeout=3000)
            otp_input = locator
            break
        except PlaywrightTimeoutError:
            continue

    if otp_input:
        human_type(otp_input, otp)
        # Submit — look for a submit button
        for btn_locator in [
            lambda p: p.locator('button[type="submit"]'),
            lambda p: p.get_by_role("button", name="Submit"),
            lambda p: p.get_by_role("button", name="Verify"),
        ]:
            btn = btn_locator(page).first
            try:
                btn.wait_for(state="visible", timeout=2000)
                btn.click()
                break
            except PlaywrightTimeoutError:
                continue
    else:
        logger.warning("Could not find OTP input field – page may have changed")


def playwright_login(session: "AccountSession"):
    page = session.page
    lp = session.linkedin_profile
    logger.info(colored("Fresh login sequence starting", "cyan") + f" for {session}")

    goto_page(
        session,
        action=lambda: page.goto(LINKEDIN_LOGIN_URL),
        expected_url_pattern="/login",
        error_message="Failed to load login page",
    )

    human_type(resolve_locator(page, EMAIL_LOCATORS), lp.linkedin_username)
    session.wait()
    human_type(resolve_locator(page, PASSWORD_LOCATORS), lp.linkedin_password)
    session.wait()

    submit = resolve_locator(page, SUBMIT_LOCATORS)
    submit.click()
    dismiss_comply_gate(page)

    # Wait briefly to see where we land
    try:
        page.wait_for_url("**/feed**", timeout=BROWSER_LOGIN_TIMEOUT_MS)
    except PlaywrightTimeoutError:
        current = page.url
        if "/checkpoint/challenge" in current or "/checkpoint/lg" in current:
            _handle_checkpoint(session)
            # After OTP submission, wait for feed redirect
            page.wait_for_url("**/feed**", timeout=BROWSER_LOGIN_TIMEOUT_MS)
        else:
            raise RuntimeError(f"Login failed – no redirect to feed → expected '/feed' | got '{current}'")


def launch_browser(storage_state=None):
    logger.debug("Launching Playwright")
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(headless=False, slow_mo=BROWSER_SLOW_MO)
    context = browser.new_context(storage_state=storage_state)
    context.set_default_timeout(BROWSER_DEFAULT_TIMEOUT_MS)
    context.set_default_navigation_timeout(BROWSER_DEFAULT_TIMEOUT_MS)
    Stealth().apply_stealth_sync(context)
    page = context.new_page()
    return page, context, browser, playwright


def _save_cookies(session):
    """Persist Playwright storage state (cookies) to the DB."""
    state = session.context.storage_state()
    session.linkedin_profile.cookie_data = state
    session.linkedin_profile.save(update_fields=["cookie_data"])


def start_browser_session(session: "AccountSession"):
    logger.debug("Configuring browser for %s", session)

    session.linkedin_profile.refresh_from_db(fields=["cookie_data"])
    cookie_data = session.linkedin_profile.cookie_data

    storage_state = cookie_data if cookie_data else None
    if storage_state:
        logger.info("Loading saved session for %s", session)

    session.page, session.context, session.browser, session.playwright = launch_browser(storage_state=storage_state)

    if not storage_state:
        playwright_login(session)
        _save_cookies(session)
        logger.info(colored("Login successful – session saved", "green", attrs=["bold"]))
    else:
        session.page.goto(LINKEDIN_FEED_URL)
        dismiss_comply_gate(session.page)
        goto_page(
            session,
            action=lambda: None,
            expected_url_pattern="/feed",
            timeout=BROWSER_DEFAULT_TIMEOUT_MS,
            error_message="Saved session invalid",
        )

    # "domcontentloaded" — "load" waits for every subresource (analytics
    # beacons, lazy media) and on LinkedIn that event may never fire,
    # hanging the daemon for the duration of the BROWSER_DEFAULT_TIMEOUT.
    session.page.wait_for_load_state("domcontentloaded")
    logger.info(colored("Browser ready", "green", attrs=["bold"]))


if __name__ == "__main__":
    from linkedin.browser.registry import cli_parser, cli_session

    parser = cli_parser("Start a LinkedIn browser session")
    args = parser.parse_args()
    session = cli_session(args)
    session.ensure_browser()

    start_browser_session(session=session)
    logger.info("Logged in! Close browser manually.")
    session.page.pause()
