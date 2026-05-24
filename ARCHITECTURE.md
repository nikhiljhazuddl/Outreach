# Architecture

Detailed module documentation for OpenOutreach. See `CLAUDE.md` for rules and quick reference.

## Entry Flow

`manage.py` — stock Django management entrypoint. Bare `python manage.py` (no args) defaults to `rundaemon`.

### `rundaemon` management command (`management/commands/rundaemon.py`)

Startup sequence:
1. **Configure logging** — DEBUG level, suppresses noisy third-party loggers (urllib3, httpx, pydantic_ai, openai, playwright, etc.).
2. **Ensure DB** — `migrate --no-input` + `setup_crm` (idempotent).
3. **Onboard** — checks `missing_keys()`; if incomplete: uses `--onboard <config.json>` (non-interactive), falls back to interactive wizard (TTY), or exits with clear error (no TTY).
4. **Validate** — `LLM_API_KEY`, active `LinkedInProfile`, at least one campaign.
5. **Session** — `get_or_create_session(profile)`, sets default campaign (first non-freemium).
6. **Newsletter** — GDPR override + `ensure_newsletter_subscription()` (marker-guarded, runs once).
7. **Run** — `run_daemon(session)`.

Docker `start` script handles only Xvfb/VNC setup, then `exec python manage.py rundaemon "$@"`.

### Other management commands

- `onboard` — standalone onboarding (interactive or `--non-interactive` with `--config-file` / individual flags).
- `setup_crm` — idempotent CRM bootstrap (default Site).
- `add_seeds` — add seed LinkedIn profile URLs to a campaign.

## Onboarding (`onboarding.py`)

`OnboardConfig` — pure dataclass with all onboarding fields. Two constructors:
- `OnboardConfig.from_json(path)` — from JSON file (cloud / non-interactive).
- `collect_from_wizard()` — interactive questionary wizard (needs TTY), only asks for `missing_keys()`.

Single write path: `apply(config)` — idempotent, creates missing Campaign, LinkedInProfile, env vars, and legal acceptance. Four components:

1. **Campaign** — name, product docs, objective, booking link, seed URLs. Creates `Campaign` with M2M user membership.
2. **LinkedInProfile** — email, password, newsletter, rate limits. Django username from email slug.
3. **LLM config** — `LLM_PROVIDER`, `LLM_API_KEY`, `AI_MODEL`, `LLM_API_BASE` → writes to `SiteConfig` singleton in DB.
4. **Legal notice** — per-account acceptance stored as `LinkedInProfile.legal_accepted`.

## Profile State Machine

`enums.py:ProfileState` (TextChoices) values ARE CRM stage names: QUALIFIED, READY_TO_CONNECT, PENDING, CONNECTED, COMPLETED, FAILED. Pre-Deal states: url_only (Lead row exists but `embedding` is null), enriched (has `embedding`). `Lead.disqualified=True` = permanent account-level exclusion. LLM rejections = FAILED Deals with wrong_fit outcome (campaign-scoped).

`crm/models/deal.py:Outcome` (TextChoices): converted, not_interested, wrong_fit, no_budget, has_solution, bad_timing, unresponsive, unknown. Used by `Deal.outcome`.

## Task Queue

Persistent queue backed by `Task` model. Worker loop in `daemon.py`: `seconds_until_active()` guard pauses outside active hours/rest days → pop oldest due task → set campaign on session → RUNNING → dispatch via `_HANDLERS` dict → COMPLETED/FAILED. Failures captured by `failure_diagnostics()` context manager.

Task creation is centralized in `linkedin/tasks/scheduler.py`. No other module inserts Task rows. The module exposes three layers: (1) low-level `enqueue_connect`/`enqueue_check_pending`/`enqueue_follow_up` with per-call dedup against existing PENDING rows, (2) a state-transition hook `on_deal_state_entered(deal)` fired by `set_profile_state()` that picks the right task for the new state, and (3) `reconcile(session)` which walks CRM state and recreates missing tasks.

The daemon calls `reconcile()` whenever the queue has no ready task — startup and every idle cycle. This is the retry mechanism: a handler that crashes mid-execution leaves a FAILED task with no successor, and the next idle cycle re-creates it from the Deal's state. `AuthenticationError` (401) triggers `session.reauthenticate()` then marks the task FAILED; reconcile picks it up.

Three task types (handlers in `linkedin/tasks/`, signature: `handle_*(task, session, qualifiers)`):

1. **`handle_connect`** — Unified via `ConnectStrategy` dataclass. Regular: `find_candidate()` from `pools.py`; freemium: `find_freemium_candidate()`. Unreachable detection after `MAX_CONNECT_ATTEMPTS` (3).
2. **`handle_check_pending`** — Per-profile. Exponential backoff with jitter. On acceptance → enqueues `follow_up`.
3. **`handle_follow_up`** — Per-profile. Calls `run_follow_up_agent()` which returns a `FollowUpDecision` (structured output: `send_message`/`mark_completed`/`wait`). Handler executes the decision deterministically.

## Qualification ML Pipeline

GPR (sklearn, ConstantKernel * RBF) inside Pipeline(StandardScaler, GPR) with BALD active learning:

1. **Balance-driven selection** — n_negatives > n_positives → exploit (highest P); otherwise → explore (highest BALD).
2. **LLM decision** — All decisions via LLM (`qualify_lead.j2`). GP only for candidate selection and confidence gate.
3. **READY_TO_CONNECT gate** — P(f > 0.5) above `min_ready_to_connect_prob` (0.9) promotes QUALIFIED → READY_TO_CONNECT.

384-dim FastEmbed embeddings stored directly on Lead model, per-campaign GP models at ``Campaign.model_blob` (BinaryField, joblib-dumped with `compress=3`)`. Cold start returns None until >=2 labels of both classes.

## Django Apps

Three apps in `INSTALLED_APPS`:

- **`linkedin`** — Main app: Organization, Membership, Campaign, LinkedInProfile, SearchKeyword, ActionLog, Task models. All automation logic + multi-tenant API layer.
- **`crm`** — Lead (with embedding) and Deal models (in `crm/models/lead.py` and `crm/models/deal.py`). Also defines `Outcome` enum.
- **`chat`** — `ChatMessage` model (GenericForeignKey to any object, content, owner, answer_to threading, topic).

Additional third-party apps registered for the multi-user platform: `rest_framework`, `rest_framework_simplejwt`, `corsheaders`, `django_filters`, `django_celery_beat`.

## Multi-Tenancy (Phase 1)

The platform is multi-tenant: every operator runs as a fully independent outbound identity. Per-user isolation is enforced at two layers — queryset scoping in every DRF ViewSet AND object-level permission classes.

- **`Organization`** — top-level tenant. Owns campaigns, LinkedIn profiles, leads. Per-org LLM overrides (provider/key/model/base) fall back to `SiteConfig` when empty.
- **`Membership`** — `User × Organization` join with `Role` (admin/manager/operator/viewer). Unique on `(user, organization)`. An operator sees only their own data; admins/managers see everything in their org (read-only for managers, full control for admins).
- **`Campaign.owner`** — first-party operator FK to User; `Campaign.users` M2M is shared access. The owner is who the campaign "runs as".
- **`Campaign.organization`**, **`LinkedInProfile.organization`**, **`Lead.organization`** — all FK to Organization, nullable for backward compat. Existing single-user installs are mapped to a "Default" org by the `0009_seed_default_organization` data migration (also promotes existing superusers to admin Memberships).
- **`LinkedInProfile`** — extended with `is_active` (renamed from `active`), `daemon_status` (idle/running/paused/error), `last_heartbeat`. The 1:1 binding to User is preserved — a LinkedIn account is owned by exactly one platform user, and automation always sends from the correct identity.
- **`Task.linkedin_profile`** — FK so every Task row is bound to a specific LinkedIn account. The scheduler's contextvar `bind_linkedin_profile(profile)` (set by the daemon/worker per cycle) is read by `_insert_task` to stamp the FK; the dedup filter is also profile-scoped so two users with the same `(task_type, payload)` don't collide.

## HTTP API (Phase 1)

DRF + JWT API mounted at `/api/`. Routed by `linkedin/api_urls.py`; viewsets in `linkedin/api_views/`; serializers in `linkedin/serializers/`; permission classes + scoping helpers in `linkedin/permissions.py` and `linkedin/api_views/_scoping.py`.

- **Auth**: `POST /api/auth/token/` (obtain pair), `POST /api/auth/token/refresh/` — `rest_framework_simplejwt`. SessionAuthentication kept alongside so Django Admin and the browsable API work.
- **Endpoints**: `users/`, `organizations/`, `memberships/`, `campaigns/`, `linkedin-profiles/` (+ `/{id}/start/`, `/{id}/pause/`), `leads/` (RO), `deals/` (RO), `tasks/` (RO), `dashboard/`.
- **Per-user scoping**: every ViewSet's `get_queryset` filters by the requesting user via helpers in `_scoping.py` (`visible_campaigns`, `visible_orgs`) and `permissions.py` (`user_orgs`, `is_privileged`). Operators see only their own resources; admins/managers see all resources in their org. Cross-org access is impossible regardless of role.
- **`DashboardView`** at `/api/dashboard/` — returns per-user metrics: 7-day connect/follow-up counts, pipeline state breakdown, outcome breakdown, daemon status, campaign list. Admins/managers can pass `?user_id=X` to view a teammate's dashboard (same org only).
- **Permission classes**: `IsOrgMember` (default), `IsOrgAdmin` (admin-only mutations), `IsOwnerOrPrivileged` (owner full access, manager/admin read-only). Object-level checks back up queryset filtering.

## Per-Profile Task Scoping

`linkedin/tasks/scheduler.py` exposes `bind_linkedin_profile(profile)` — a contextvar context manager set by the daemon and the Celery worker around each task cycle. `_insert_task` reads the contextvar and stamps `linkedin_profile` on every created Task. `reconcile(session)` wraps its work in `bind_linkedin_profile(session.linkedin_profile)` and filters stale-running recovery to the bound profile so two parallel workers don't recover each other's tasks.

`daemon.run_daemon(session)` claims tasks via `Task.objects.filter(linkedin_profile=session.linkedin_profile).claim_next()` — the daemon is single-profile by construction. The Celery worker (`run_user_task_cycle` in `linkedin/celery_tasks.py`) wraps the same handler dispatch in a single function invocation, so the platform runs N profiles in parallel by scaling worker processes instead of running N daemons.

## Celery Workers (Phase 2)

The multi-user platform replaces the daemon's `while True` loop with Celery tasks that each run one cycle of one profile's handler dispatch. The existing handler functions (`handle_connect`, `handle_check_pending`, `handle_follow_up`) and `reconcile` are reused unchanged.

- **`linkedin/celery_app.py`** — Celery instance, autodiscovers `linkedin/celery_tasks.py` (NOT `linkedin/tasks/` — that package is the daemon's handler dispatch). `app.config_from_object("django.conf:settings", namespace="CELERY")` pulls `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` / `CELERY_BEAT_SCHEDULER` from Django settings.
- **`linkedin/celery_tasks.run_user_task_cycle(profile_id)`** — One cycle for one LinkedInProfile. Bails on inactive/missing profile or outside active hours. Updates `daemon_status=RUNNING` + `last_heartbeat`, gets/creates the browser session, selects the campaign (first non-freemium), claims the next pending task for this profile (or `reconcile`s + retries), dispatches via `_HANDLERS` wrapped in `bind_linkedin_profile`. `AuthenticationError` triggers `session.reauthenticate()`; other handler errors mark the task FAILED and let the next reconcile re-create it. Always resets `daemon_status=IDLE` + refreshes heartbeat in `finally`.
- **`linkedin/celery_tasks.schedule_all_active_profiles()`** — Beat-driven dispatcher (every 2 min). Enumerates `LinkedInProfile` rows where `is_active=True`, `legal_accepted=True`, and `daemon_status in (idle, error)`, and dispatches one `run_user_task_cycle` per profile. Skips profiles in RUNNING so we don't double-dispatch.
- **`linkedin/celery_tasks.health_check()`** — Beat-driven (every 5 min). Marks profiles as `error` if their `last_heartbeat` is older than `HEARTBEAT_STALE_SECONDS` (600s). Errored profiles are still eligible for `schedule_all_active_profiles` dispatch — the next cycle re-establishes the session.
- **`management/commands/setup_celery_beat.py`** — Idempotent. Creates `IntervalSchedule` + `PeriodicTask` rows for the two Beat-driven tasks above. Run from the API container's entrypoint (`/start-api`).
- **Browser registry threading** — `linkedin/browser/registry.py` is process-local (each Celery worker process gets its own `_sessions` dict). Guarded by `threading.Lock` for thread-safe first-touch. `drop_session(profile)` removes a cached session.
- **Concurrency model** — Workers run `--concurrency=1` because Playwright sync isn't thread-safe. Parallelism = process scaling (`docker compose up --scale celery-worker=N`). One worker process handles one profile at a time; profiles are multiplexed by Beat dispatching cycles in round-robin fashion.

## Docker Topology (Phase 2)

`docker-compose.yml` (project root) is the multi-user stack:

- **`db`** — Postgres 16 alpine. Volume-mounted at `pgdata:/var/lib/postgresql/data`. Healthcheck via `pg_isready`.
- **`redis`** — Redis 7 alpine, used as Celery broker (`/1`) + result backend (`/2`).
- **`api`** — gunicorn serving `linkedin.wsgi:application`. Entrypoint `/start-api`: applies migrations → `setup_crm` → `setup_celery_beat` → exec gunicorn. Port 8000.
- **`celery-worker`** — Celery worker (`--concurrency=1`). Entrypoint `/start-celery-worker` starts Xvfb (for Playwright) then exec celery. Scale with `--scale celery-worker=N`.
- **`celery-beat`** — Celery Beat scheduler reading from `django_celery_beat.schedulers:DatabaseScheduler`. Entrypoint `/start-celery-beat`.

Legacy single-operator stack (`local.yml`) remains for the daemon-only mode. The multi-service stack uses `BUILD_ENV=production` so the Postgres driver is installed (`requirements/production.txt` adds `psycopg[binary]`).

## Frontend (Phase 3)

React 18 + Vite + Tailwind SPA under `frontend/`. Brand tokens (Zuddl purple palette + Plus Jakarta Sans/Inter fonts) live in `tailwind.config.js`. Built into a static bundle by `frontend/Dockerfile` and served by nginx with SPA fallback (`try_files $uri /index.html`) plus a proxy from `/api/` to the `api` service.

- **`src/main.jsx`** — root: React Query + BrowserRouter + AuthProvider.
- **`src/api/client.js`** — axios instance with JWT bearer interceptor. Access + refresh tokens persisted in localStorage. On 401, transparently calls `/api/auth/token/refresh/` and retries the original request; on refresh failure, clears tokens and redirects to `/login`.
- **`src/auth/AuthContext.jsx`** — context with `user`, `loading`, `login(username, password)`, `logout()`. Bootstraps from `/users/me/` if a token is present.
- **`src/auth/ProtectedRoute.jsx`** — gate that redirects unauthenticated users to `/login` (preserving `location.state.from` for post-login redirect).
- **`src/components/Layout.jsx`** — sidebar + main outlet. Shows admin nav only when the user has an admin/manager membership (queries `/memberships/`).
- **`src/components/Sidebar.jsx`** — dark-purple nav, Zuddl logotype, sectioned by role visibility.
- **`src/components/{Topbar,MetricCard,DataTable,StatusBadge,EmptyState,LoadingSpinner}.jsx`** — shared UI primitives.
- **Pages**: `Login`, `AcceptInvite` (placeholder until Phase 6), `Onboarding` (3-step wizard: LinkedIn → campaign → launch), `Dashboard` (metric cards + pipeline bar chart, polls every 30s), `Campaigns` / `CampaignCreate` / `CampaignDetail` (tabs: Pipeline / Leads / Settings), `Leads` / `LeadDetail`, `Settings` (tabs: LinkedIn / Rate limits / Profile — includes start/pause buttons that POST to the `LinkedInProfile` action endpoints), `SalesforceSetup` (placeholder until Phase 4), `TeamMembers` (Membership list), `OrgDashboard` (aggregates per-user dashboards via `/dashboard/?user_id=N`).

UX principles followed: cards on `#F7F3FF` background, white panels with `#E4E7EC` borders, purple as accent (not background), big metric numbers in Plus Jakarta Sans bold, role-based nav hiding (operators don't see Admin section).

## CRM Data Model

- **SiteConfig** (`linkedin/models.py`) — Singleton (pk=1). `llm_provider` (TextChoices: openai/anthropic/google/groq/mistral/cohere/openai_compatible), `llm_api_key`, `ai_model`, `llm_api_base`. Accessed via `SiteConfig.load()`; `linkedin/llm.py:get_llm_model()` is the single factory that turns it into a `pydantic_ai.models.Model`.
- **Campaign** (`linkedin/models.py`) — `name` (unique), `users` (M2M to User), `product_docs`, `campaign_objective`, `booking_link`, `is_freemium`, `action_fraction`, `seed_public_ids` (JSONField).
- **LinkedInProfile** (`linkedin/models.py`) — 1:1 with User. `self_lead` FK to Lead (nullable, set on first self-profile discovery). Credentials, rate limits (`connect_daily_limit`, `connect_weekly_limit`, `follow_up_daily_limit`). Methods: `can_execute`/`record_action`/`mark_exhausted`. In-memory `_exhausted` dict for daily rate limit caching.
- **SearchKeyword** (`linkedin/models.py`) — FK to Campaign. `keyword`, `used`, `used_at`. Unique on `(campaign, keyword)`.
- **ActionLog** (`linkedin/models.py`) — FK to LinkedInProfile + Campaign. `action_type` (connect/follow_up), `created_at`. Composite index on `(linkedin_profile, action_type, created_at)`.
- **Lead** (`crm/models/lead.py`) — Per LinkedIn URL (`linkedin_url` = unique). `public_identifier` (derived from URL, unique). `urn` = unique CharField (LinkedIn entity URN, cached on first scrape). `embedding` = 384-dim float32 BinaryField (nullable). `disqualified` = permanent exclusion. The parsed profile dict, person name, and company name are **not stored** — they live only in memory for the lifetime of a scrape dict. Callers that need them re-scrape via `lead.get_profile(session)`. `embedding_array` property for numpy access. `embed_from_profile(profile)` computes + persists the embedding from an in-hand dict (skips the scrape). `get_labeled_arrays(campaign)` classmethod returns (X, y) for GP warm start. Labels: non-FAILED state → 1, FAILED+wrong_fit → 0, other FAILED → skipped.
- **Deal** (`crm/models/deal.py`) — Per campaign (campaign-scoped via FK). `state` = CharField (ProfileState choices). `outcome` = CharField (Outcome choices: converted/not_interested/wrong_fit/no_budget/has_solution/bad_timing/unresponsive/unknown). `reason` = qualification reason (free text). `connect_attempts` = retry count. `backoff_hours` = check_pending backoff. `profile_summary` / `chat_summary` = JSONField fact lists (lazy, mem0-style, campaign-scoped). `creation_date`, `update_date`.
- **Task** (`linkedin/models.py`) — `task_type` (connect/check_pending/follow_up), `status` (pending/running/completed/failed), `scheduled_at`, `payload` (JSONField), `error`, `started_at`, `completed_at`. Composite index on `(status, scheduled_at)`.
- **ChatMessage** (`chat/models.py`) — GenericForeignKey to any object. `content`, `owner`, `answer_to` (self FK), `topic` (self FK), `recipients`, `to` (M2M to User).

## Key Modules

- **`daemon.py`** — Worker loop with active-hours guard (`ENABLE_ACTIVE_HOURS` flag, `seconds_until_active()`), `_build_qualifiers()`, freemium import, `_CloudPromoRotator`. Calls `scheduler.reconcile()` when the queue has no ready task.
- **`diagnostics.py`** — `failure_diagnostics()` context manager, `capture_failure()` saves page HTML/screenshot/traceback to `/tmp/openoutreach-diagnostics/`.
- **`tasks/scheduler.py`** — Single owner of Task row creation. Low-level `enqueue_*`, state-transition hook `on_deal_state_entered`, and `reconcile()`.
- **`tasks/connect.py`** — `handle_connect`, `ConnectStrategy`.
- **`tasks/check_pending.py`** — `handle_check_pending`, exponential backoff.
- **`tasks/follow_up.py`** — `handle_follow_up`, rate limiting.
- **`pipeline/qualify.py`** — `run_qualification()`, `fetch_qualification_candidates()`.
- **`pipeline/search.py`** — `run_search()`, keyword management.
- **`pipeline/search_keywords.py`** — `generate_search_keywords()` via LLM.
- **`pipeline/ready_pool.py`** — GP confidence gate, `promote_to_ready()`.
- **`pipeline/pools.py`** — Composable generators: `search_source` → `qualify_source` → `ready_source`.
- **`pipeline/freemium_pool.py`** — Seed priority + undiscovered pool, ranked by qualifier.
- **`ml/qualifier.py`** — `Qualifier` protocol, `BayesianQualifier`, `KitQualifier`, `qualify_with_llm()`.
- **`ml/embeddings.py`** — FastEmbed utilities, `embed_text()`, `embed_texts()`.
- **`ml/profile_text.py`** — `build_profile_text()`.
- **`ml/hub.py`** — HuggingFace kit loader (`fetch_kit()`).
- **`browser/session.py`** — `AccountSession`: linkedin_profile, page, context, browser, playwright. `campaigns` cached_property (list, via Campaign.users M2M). `ensure_browser()` launches/recovers browser. `self_profile` cached_property (re-discovers via Voyager on first access per session — no DB cache; one extra scrape per daemon restart). Cookie expiry check via `_maybe_refresh_cookies()`. `reauthenticate()` forces fresh login (close browser, clear saved cookies, re-launch).
- **`browser/registry.py`** — `get_or_create_session()`, `get_first_active_profile()`, `resolve_profile()`, `cli_parser()`/`cli_session()` (shared CLI bootstrap for `__main__` scripts).
- **`browser/login.py`** — `start_browser_session()` — browser launch + LinkedIn login.
- **`browser/nav.py`** — Navigation, auto-discovery, `goto_page()`.
- **`db/leads.py`** — Lead CRUD, `get_leads_for_qualification()`, `disqualify_lead()`, `_cache_urn_from_profile()`.
- **`db/deals.py`** — Deal/state ops, `set_profile_state()`, `increment_connect_attempts()`, `create_freemium_deal()`.
- **`db/chat.py`** — `sync_conversation()`, `_sync_from_api()`, folds newly-synced messages into `Deal.chat_summary` via `update_chat_summary`.
- **`db/summaries.py`** — Single mem0-style LLM boundary. `materialize_profile_summary_if_missing(deal, session)` fires on first follow-up touch (one Voyager re-scrape per `(lead, campaign)` lifetime); `update_chat_summary(deal, new_messages)` folds newly-synced ChatMessages incrementally via `reconcile_facts`, which routes new facts through mem0's UPDATE prompt to apply ADD/UPDATE/DELETE/NONE events (mirrors `mem0/memory/main.py::Memory._add_to_vector_store` lines 594-700, with vector-store ops replaced by an in-memory dict because `Deal.chat_summary` is a flat list). `_format_messages_for_extraction` filters to incoming messages only, so `chat_summary` holds facts about the lead and a one-sided outgoing burst is a noop. `extract_facts(text, context)` runs `pydantic_ai.Agent(get_llm_model(), output_type=FactList)` against the vendored `_FACT_EXTRACTION_PROMPT`. mem0's `DEFAULT_UPDATE_MEMORY_PROMPT` and `get_update_memory_messages` live under `linkedin/vendor/mem0/configs/prompts.py` (mirrors upstream path so future syncs are a clean diff; pinned commit recorded in the file header).
- **`url_utils.py`** — `url_to_public_id()`, `public_id_to_url()` — LinkedIn URL ↔ public identifier conversion. Pure utility, no DB dependency.
- **`conf.py`** — Config constants, `CAMPAIGN_CONFIG`. LLM construction lives in `llm.py`.
- **`llm.py`** — `get_llm_model()` factory + `run_agent_sync(coro)` sync boundary. `get_llm_model()` reads `SiteConfig` and dispatches via per-provider builders (OpenAI / Anthropic / Google / Groq / Mistral / Cohere / openai_compatible) to the right `pydantic_ai.models.Model`. Call sites build `Agent(get_llm_model(), ...)` and invoke `run_agent_sync(agent.run(prompt))` — never `Agent.run_sync`, whose anyio portal leaves the caller's thread running-loop slot populated and poisons subsequent sync Playwright calls (`"using Playwright Sync API inside the asyncio loop"`). `run_agent_sync` drives the coroutine to completion on a short-lived worker thread with its own event loop; per-thread asyncio slots are independent, so the caller's thread stays clean regardless of what anyio / pytest-anyio / Jupyter / etc. did to it.
- **`exceptions.py`** — `AuthenticationError`, `TerminalStateError`, `SkipProfile`, `ReachedConnectionLimit`.
- **`onboarding.py`** — Interactive setup.
- **`agents/follow_up.py`** — Follow-up agent. Single LLM call with structured output (`FollowUpDecision`). Conversation is read in Python and injected into the prompt. No tool-calling loop.
- **`actions/`** — `connect.py` (`send_connection_request`), `status.py` (`get_connection_status`), `message.py` (`send_raw_message`), `profile.py` (profile extraction), `search.py` (LinkedIn search), `conversations.py` (`get_conversation`).
- **`api/client.py`** — `PlaywrightLinkedinAPI`: browser-context fetch (runs JS `fetch()` inside Playwright page for authentic headers). `timeout_ms` constructor param (default 30s). `get_profile()` with tenacity retry.
- **`api/voyager.py`** — `LinkedInProfile` dataclass (url, urn, full_name, headline, positions, educations, country_code, supported_locales, connection_distance/degree). `parse_linkedin_voyager_response()`.
- **`api/newsletter.py`** — `subscribe_to_newsletter()` via Brevo form, `ensure_newsletter_subscription()`. No config parsing — subscribe_newsletter is a BooleanField.
- **`api/messaging/send.py`** — Send messages via Voyager messaging API.
- **`api/messaging/conversations.py`** — Fetch conversations/messages.
- **`api/messaging/utils.py`** — Shared helpers: `encode_urn()`, `check_response()`.
- **`setup/freemium.py`** — `import_freemium_campaign()`, `seed_profiles()`.
- **`setup/gdpr.py`** — `apply_gdpr_newsletter_override()`.
- **`setup/self_profile.py`** — `discover_self_profile()` — fetches self profile via Voyager API, sets `linkedin_profile.self_lead`.
- **`setup/seeds.py`** — User-provided seed profiles: parse URLs, create Leads + QUALIFIED Deals.
- **`management/setup_crm.py`** — Idempotent CRM bootstrap (Site creation).
- **`admin.py`** — Django Admin: SiteConfig, Campaign, LinkedInProfile, SearchKeyword, ActionLog, Task, ChatMessage.
- **`django_settings.py`** — Django settings. DB via `dj_database_url` — honors `DATABASE_URL` env var (Postgres in Docker / production), falls back to SQLite at `data/db.sqlite3` for local dev. CORS allowed origins from `CORS_ALLOWED_ORIGINS` env var (defaults include `localhost:3000` / `localhost:5173`). REST_FRAMEWORK + SIMPLE_JWT + Celery settings (broker / result backend / DatabaseScheduler) all configured here. Apps: crm, chat, linkedin + rest_framework, rest_framework_simplejwt, corsheaders, django_filters, django_celery_beat.
- **`wsgi.py`** — gunicorn WSGI entrypoint (`linkedin.wsgi:application`). Used by the API service in Docker.
- **`api_urls.py`** — DRF URL routing, mounted at `/api/` from `urls.py`. JWT obtain/refresh + `DashboardView` + DefaultRouter for all ViewSets.
- **`api_views/`** — DRF ViewSets per resource. Every ViewSet's `get_queryset` filters by requesting user via `_scoping.py` helpers. `DashboardView` is a custom APIView (not a ViewSet) for per-user metrics aggregation.
- **`serializers/`** — DRF model serializers. `LinkedInProfileSerializer.linkedin_password` is write-only so reads never expose credentials.
- **`permissions.py`** — `IsOrgMember`, `IsOrgAdmin`, `IsOwnerOrPrivileged` permission classes + helpers (`get_user_role`, `user_orgs`, `is_privileged`) used by both permission checks and queryset scoping.


## Configuration

- **`SiteConfig`** (DB singleton) — `llm_provider` (required, defaults to `openai`; choices: `openai`/`anthropic`/`google`/`groq`/`mistral`/`cohere`/`openai_compatible`), `llm_api_key` (required), `ai_model` (required), `llm_api_base` (required only for `openai_compatible`). Editable via Django Admin.
- **`conf.py` schedule** — `ENABLE_ACTIVE_HOURS` (`True`), `ACTIVE_START_HOUR` (9), `ACTIVE_END_HOUR` (19), `ACTIVE_TIMEZONE` (system-local IANA name, falls back to "UTC"), `REST_DAYS` ((5, 6) = Sat+Sun). Daemon sleeps outside this window.
- **`conf.py:CAMPAIGN_CONFIG`** — `min_ready_to_connect_prob` (0.9), `min_positive_pool_prob` (0.20), `connect_delay_seconds` (10), `connect_no_candidate_delay_seconds` (300), `check_pending_recheck_after_hours` (24), `check_pending_jitter_factor` (0.2), `qualification_n_mc_samples` (100), `enrich_min_delay_seconds` (6), `enrich_max_delay_seconds` (10), `enrich_max_per_page` (10), `burst_min_seconds` (2700), `burst_max_seconds` (3900), `break_min_seconds` (600), `break_max_seconds` (1200), `min_action_interval` (120), `embedding_model` ("BAAI/bge-small-en-v1.5").
- **Prompt templates** (at `linkedin/templates/prompts/`) — `qualify_lead.j2` (temp 0.7), `search_keywords.j2` (temp 0.9), `follow_up_agent.j2`.
- **`requirements/`** — `base.txt`, `local.txt`, `production.txt`, `crm.txt` (empty — DjangoCRM installed via `--no-deps`).

## Docker

Base image: `mcr.microsoft.com/playwright/python:v1.55.0-noble`. VNC on port 5900. `BUILD_ENV` arg selects requirements. Dockerfile at `compose/linkedin/Dockerfile`. Install: uv pip → DjangoCRM `--no-deps` → requirements → Playwright chromium.

## CI/CD

- `tests.yml` — pytest in Docker on push to `master` and PRs.
- `deploy.yml` — Tests → build + push to `ghcr.io/eracle/openoutreach`. Tags: `latest`, `sha-<commit>`, semver.

## Dependencies

`requirements/` files. DjangoCRM's `mysqlclient` excluded via `--no-deps`. `uv pip install` for fast installs.

Core: `playwright`, `playwright-stealth`, `Django`, `django-crm-admin`, `pandas`, `pydantic-ai-slim` (with `openai`/`anthropic`/`google`/`groq`/`mistral`/`cohere`/`bedrock` extras), `jinja2`, `pydantic`, `jsonpath-ng`, `tendo`, `termcolor`, `tenacity`
ML: `scikit-learn`, `numpy`, `fastembed`, `joblib`
