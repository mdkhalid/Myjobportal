# MyJobPortal

AI-assisted job search platform: upload a resume once, get matched to jobs from
India and international sources, generate a tailored resume per job, and apply —
with heavy work running asynchronously in the background.

Design documents live in [`docs/`](./docs/README.md).

## Local development (Phase 0)

Starting versions recorded before scaffolding:

| Tool | Version |
|---|---|
| Python | 3.13.7 (project targets 3.12) |
| Node | v24.13.0 |
| npm | 11.19.0 |
| Docker | 29.10.1 |
| Docker Compose | v5.8.1 |
| Git | `main` at `51bc436` before Phase 0 |

### Run the stack

```bash
cp .env.example .env   # optional; Compose has dev defaults
docker compose -f infra/docker-compose.yml up --build
```

- Web: http://localhost:5173
- API: http://localhost:8000/healthz
- API docs: http://localhost:8000/docs
- Postgres: localhost:15432 (user `myjobportal`; 15432 avoids colliding with a native Postgres on 5432)
- Redis: localhost:6379
- MinIO console: http://localhost:9001
- Mailpit: http://localhost:8025

### Run without Docker

API (requires Python 3.12):

```bash
cd apps/api
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
pytest -q
```

Web:

```bash
cd apps/web
pnpm install
pnpm dev
pnpm test
pnpm build
```

> **Testing notes.** Backend: `pytest -q` from `apps/api` needs Postgres up
> (`docker compose -f infra/docker-compose.yml up -d postgres`); tests use the
> `myjobportal_test` database on port 15432. Web: component tests run via
> `pnpm test` (vitest + jsdom); if the shell has a global `NODE_ENV=production`
> (as on this Windows host), the React test act shim fails — use
> `$env:NODE_ENV='test'; pnpm test` in PowerShell or `NODE_ENV=test pnpm test`.

### Phase 0 scope — completed

- Monorepo modules for the agent/batch/memory domains
- FastAPI with health/readiness, structured errors, auth (signup/login/refresh/logout), `/users/me`
- React shell with Router, TanStack Query, login/signup pages
- Docker Compose: Postgres+pgvector, Redis, MinIO (behind the `storage` profile), Mailpit
- Pre-commit hooks, structured JSON request/error logging (`X-Request-ID` propagation), DB-checked `/readyz`, and optional Sentry capture (`SENTRY_DSN`)
- Additive note: Phase 0 used an in-memory auth store; Postgres persistence, Alembic
  migrations, email-verification tokens, and password-reset tokens landed in the
  Phase 1 foundation step. Host-side Postgres uses port 15432 to avoid colliding
  with a native Postgres on 5432.

### Phase 1 scope — implemented

- [x] Postgres-backed auth/profile foundation
- [x] Resume upload (PDF/DOCX validation), local storage backend, text extraction,
  deterministic parser with confidence, inline parse + recorded task, ARQ worker entrypoint
- [x] Job ingestion (RemoteOK/Remotive adapters), normalization + dedupe, region model,
  FTS-style search with filters, save/dismiss hooks
- [x] Matching (deterministic evidence-cited scoring), in-app notifications,
  Redis-backed SSE stream with replay, task polling fallback
- [x] Grounded deterministic tailored-resume generation with factuality validation
  (fail-closed), PDF rendering, diff endpoint, and application tracker with status machine
- [x] Frontend: onboarding upload + profile confirm/edit + preferences, dashboard,
  jobs search/detail, matches with breakdowns, generation preview/download,
  application tracker, SSE-driven query invalidation

### Phase 2 scope — in progress

- [x] Verified fact store (F-MEM-01 + facts part of F-MEM-04): `user_facts` +
  `memory_events` (migration `phase2_001`), versioned/superseding facts with
  provenance, confidence, and confirmation state. Parsed-resume facts sync
  unconfirmed at parse time; saving resume corrections confirms them; profile
  edits sync as confirmed `user_edit` facts. API: `/memory/facts` CRUD +
  confirm + forget (whole version chain) + `/memory/provenance/fact/{id}` +
  `/memory/facts/sync` backfill + `/memory/export`. Only confirmed active
  facts are eligible for generation/agent use (`get_confirmed_facts`);
  confirmed user edits win over later resume syncs (conflict event recorded);
  cross-user access returns 404.
- [x] Answer bank (F-MEM-02, migration `phase2_002`): canonical questions
  (normalized-question hash key) with confirmed answers, per-answer reuse
  consent (only confirmed **and** consented answers are ever reused), usage
  counts/last-used tracking, similarity-ranked search (`GET /memory/answers?q=`),
  provenance, and forget/export support. Deterministic token similarity is
  used until an embedding provider exists.
- [x] Bounded matching agent (F-AGT-01/02/03, migration `phase2_003`):
  deterministic tool-only loop (`plan → get_master_resume → get_user_facts →
  search_jobs → score_candidates → verify_evidence → save_matches`, ≤ 8 steps,
  ≤ 40 candidates) with evidence-cited rationale validated against exact job
  spans and confirmed fact IDs (invalid evaluations fall back to the
  deterministic rationale), persistence that rejects job IDs `search_jobs`
  did not return, status-preserving reruns, and a full `agent_runs`/
  `agent_steps` audit trail (input/output hashes, latency, evidence result).
  `POST /agent/match-runs`, `GET /agent/match-runs[/{id}]`. Plus missing-skill
  aggregation (`GET /matches/skill-gaps`). The LLM planner plugs in behind
  the same tools once an LLM gateway is wired.
- [x] Batch generation (F-BATCH-01/02, F-GEN-09, migration `phase2_004`):
  server-resolved selection snapshot (selected jobs or all matches), preflight
  reporting expired/already-applied/dismissed/duplicate/over-limit exclusions
  (default cap 25, hard cap 50), draft → start with per-item stage machine
  (queued → generating_resume → generated/failed), per-item failure isolation,
  counters, pause/resume/cancel/retry, budget ceiling check, and
  `batch.*` SSE progress events. Browser apply stages follow `generated` in
  the portal slice.
- [x] Portal allowlist + consents (F-PORT-01 foundation, F-ADM-06/07
  foundation, migration `phase2_005`): seeded pilot adapters (Greenhouse,
  Lever, Ashby) with capabilities and honest ToS-review status, an allowlist
  guard (`require_enabled_adapter`), per-portal consent records
  (`POST/GET /consents`, scopes incl. `portal_account`), consent-gated portal
  connection (credentials are never accepted by the API; only vault refs are
  stored), revocation that purges credential/session refs and records
  `granted=false`, and admin adapter controls (`/admin/portals`, instant
  disable kill switch). Browser/live-view apply remains the next slice.
- [x] Apply attempts with dry-run filling (F-PORT-02 deterministic filling,
  F-PORT-04 handoff, F-PORT-05 evidence groundwork, migration `phase2_006`):
  pre-submit checklist (generated+PDF resume, duplicate submission,
  allowlisted adapter, auto-apply consent, active batch), idempotent
  attempts unique per `(user, job, resume_version)`, deterministic canonical
  field filling from confirmed facts → handoff answers → consented answer
  bank (never guessed), human handoff that refuses OTP/password/CAPTCHA
  values at the API and can save consented answers for reuse, and recorded
  evidence (fields with provenance, checklist, unknowns). Dry runs stop
  before submitting; real runs block explicitly until the browser worker
  lands — nothing is ever fake-submitted.
- [x] Preference learning (F-MEM-03, migration `phase2_007`): match feedback
  (saved/dismissed/applied/viewed, incl. job save/dismiss) is recorded as
  per-user signals with a job-feature snapshot and aggregated into bounded
  adjustments per company/skill/remote/seniority/employment/region. Both
  matching paths apply them as a capped (±15 pts) score adjustment cited in
  the rationale (`preference` breakdown). Learning is on by default, can be
  disabled (`POST /memory/preferences/toggle`, mirrored to the
  `memory_learning` consent), and forgotten (`DELETE /memory/preferences`);
  no cross-user learning. Global de-identified aggregates are not built yet.
- [x] Browser worker driver (F-PORT-02/04/05 execution slice): Playwright-backed
  driver behind `FEATURE_BROWSER_WORKER` (optional `browser` extra) with a
  fail-closed egress allowlist, sensitive-field skipping, OTP/CAPTCHA/password/
  ToS blocker detection (parks at `awaiting_user`), and confirmation-hash
  detection (ambiguous outcomes fail as needs-review, never submitted).
  Real runs also require a ToS-**reviewed** adapter — seeded pilots are still
  `not_recorded`, so no live submission can run yet; confirmed submissions
  record screenshot evidence and create the submitted `auto` application.
  Streaming live view landed next (below).
- [x] Phase 2 frontend: batch control room (`/app/batches` — create from
  selected/all matches, preflight, start/pause/resume/cancel/retry, per-item
  dry-run/real apply attempts with checklist + evidence, unknown-field
  handoff), memory page (`/app/memory` — preference learning controls,
  facts confirm/forget, answer bank), portals page (`/app/portals` — connect/
  revoke, per-adapter and global consents), admin adapter console
  (`/app/admin`, kill switch), and matching-agent/skill-gap views on Matches.
  SSE invalidates batches/preferences on `batch.*` events.
- [x] Resume styles (F-GEN-06, migration `phase2_008`): `classic`/`modern`/
  `compact` layouts persisted on the generation (`generations.style`),
  validated (`422` on unknown), part of the idempotency key (style variants
  are distinct generations), selectable in the Generate page and via batch
  options. Content is identical across styles — layout only, all
  ATS-parseable single-column.
- [x] Saved searches + new-match alerts (F-SEARCH-01/02, migration
  `phase2_009`): CRUD at `/searches/saved` with validated job-search filters
  and a minimum match score; evaluation alerts (deduped per search+job in
  `saved_search_alerts`, dismissed matches excluded) via in-app
  `saved_search.match` notifications, manually, per-search, or from the ARQ
  worker cron (every 30 min). Jobs page has a saved-searches panel. Email
  digests/quiet hours remain deferred (no mail provider wired).
- [x] Adversarial claim/factuality eval gate (F-PLAT-07): the validator now
  grounds titles/dates/years/metrics/skills/technologies/education/projects
  in the master resume (provenance via `source_index`), and a 14-fixture
  adversarial eval (inflated/invented claims + prompt injection) must ship
  0 unsupported claims — enforced in CI as a dedicated step and a pytest
  gate (`python -m tests.run_claim_eval`).
- [x] Streaming live view (F-PORT-04): persistent guarded browser sessions
  per attempt (`/agent/apply/attempts/{id}/live-view` create/frame/input/
  close) — the human completes OTP/CAPTCHA/ToS steps in the real portal
  page while the UI polls screenshot frames; the API accepts only canonical
  fills and same-domain navigation (sensitive values refused, inputs
  audited without values). Resuming reuses the live session page via a
  session-backed driver, preserving portal state. Sessions are in-process
  and TTL-bounded (single-replica topology; browser-pool service is Phase 3).
- [x] Postgres RLS policies (F-MEM-05, migration `phase2_010`): user-isolation
  policies on all user-scoped tables + parent-scoped event tables, a
  non-owner `myjobportal_app` role with grants, and session-scoped
  `app.user_id` context (re-applied after commits; set on auth and in
  worker paths). Policies are enabled-not-forced until deployment connects
  as the app role — enforcement is proven via `SET ROLE` in tests.
- [x] Usage quotas + cost/admin dashboards (F-ADM-03, F-GEN-08, F-BATCH-05,
  migration `phase2_011`): `GET /usage/me` quota status + 14-day series, admin
  `GET /admin/llm/usage` totals/by-model/top-users/budget, per-user quota
  overrides (`POST/DELETE /admin/users/{id}/quota`), and `402 QUOTA_EXCEEDED`
  enforcement for new generations/applications and the daily batch cap.
- [x] Admin task monitor + replay (F-ADM-02): `GET /admin/tasks` filters/detail,
  `POST /admin/tasks/{id}/replay` for failed/dead `parse_resume` runs via an
  allowlisted idempotent handler with 409 guards and a `payload.replays` audit;
  Admin console Task monitor with a Replay button.
- [x] Async memory export (F-MEM-04 leftover): `POST /memory/export` → `202
  {task_id}` (`export_memory` task_runs row, executed inline per house
  pattern, ARQ worker function registered), `GET /memory/export/{task_id}`
  owner-scoped status with counts/expiry, and owner-only ZIP download
  (`application/zip`, 7-day expiry via `memory_export_retention_days`)
  containing facts, answers, consents, preferences, events, and a manifest.
  `export.created`/`export.failed` audit events + `memory.export_ready`/
  `memory.export_failed` notifications; no schema change. The synchronous
  JSON download is replaced; Memory page polls then downloads the ZIP.
- [x] Admin audit + consent console and break-glass (F-ADM-07, migration
  `phase2_012`): append-only `audit_logs` (RLS by actor; app role
  SELECT/INSERT only) recording adapter-status, quota-override, and
  task-replay writes. Admin endpoints: `GET /admin/consents` history
  (user/scope/adapter/granted), `GET /admin/audit-logs`, `GET
  /admin/agent/runs[/{id}]` (hash-only steps), `GET /admin/batches[/{id}]`
  per-item outcomes, and break-glass grants (`POST/GET
  /admin/break-glass`, revoke) — reason-bound (≥10 chars), time-limited
  (60m default / 1440m max) — gating `GET /admin/users/{id}/memory` via
  `X-Break-Glass-Grant` with every access audited. Admin console sections
  for all of the above on `/app/admin`.
- [x] Notification preferences + digest (F-NOTIF-04/03, migration
  `phase2_013`): per-user `notification_preferences` (RLS) with per-type
  in-app/email toggles, quiet-hours window/timezone, digest frequency, and
  non-security unsubscribe; Profile-page UI + `GET/PUT /notifications/preferences`.
  `publish_notification` enforces prefs/quiet hours (SSE suppressed during
  quiet hours) and sends generation-ready transactional email via dev SMTP
  (Mailpit defaults). Daily/weekly saved-search match digest via ARQ cron +
  signed unsubscribe link. Verification/reset transactional emails and a
  production email provider remain deferred.
- [x] Admin source health/sync controls + feedback aggregates
  (F-JOB-07/F-ADM-01/F-MATCH-05 slice): `GET/PATCH /api/v1/admin/sources`
  (health/counts/enable-disable, audited) + `POST /api/v1/admin/sources/{id}/sync`
  (manual ingest trigger, audited, last_error recorded) and
  `GET /api/v1/admin/feedback/summary` (action totals, top saved/dismissed
  companies, recent signals) surfaced in the Admin console.
- [x] Agent clarification requests (F-AGT-04, migration `phase2_014`):
  missing required matching facts and resume-vs-confirmed conflicts halt the
  matching agent at `awaiting_user` with bounded (`≤5`/run), deduped requests
  instead of guesses; `GET /api/v1/agent/clarifications?status=` and
  `POST /api/v1/agent/clarifications/{id}/answer` confirm answers as
  `user_edit` facts, mirror profile-backed keys, and suppress resolved
  conflicts; Matches page clarification inbox + notification.
- [x] Batch preflight quota readout (F-BATCH-02 leftover): `POST /batches`
  preflight now includes `quota` (`quotas`, `accepted`, `sufficient`,
  `shortfalls`) persisted on the batch snapshot, shows remaining
  generation/application/daily-batch capacity on the Batches page, and blocks
  creation with `402 QUOTA_EXCEEDED` when remaining quota cannot cover the
  accepted items.
- [x] Admin source-config CRUD + per-source metrics (F-JOB-07/F-ADM-01):
  `/admin/sources` gained `GET /{id}`, `POST`, full `PATCH`
  (`name`/`type`/`enabled`/`config`), and `DELETE`, with validated config
  (rate limits, timeout, canonical field mapping) and audited writes; source
  readout adds health, expired/archived and 24h/7d job metrics, and the Admin
  page source cards show metrics plus add/edit/delete controls.
- [x] Portal vault envelope encryption + session reuse groundwork
  (F-PORT-06, migration `phase2_015`): AES-256-GCM envelope vault
  (`local_dev` provider, external providers fail closed), scope-bound
  credential/session refs, `session_expires_at` TTL, worker-only
  save/load hooks with attempt ownership checks, hourly expired-session
  purge cron, and revoke vault deletion.
- [x] Playwright portal-session storage_state consumption (F-PORT-06 follow-up):
  real browser runs load stored vault session state into a guarded Playwright
  context and re-save refreshed state (fail-closed on vault errors), fixture-tested.
- [x] Batch preflight portal/consent lists (F-BATCH-02 completion):
  preflight now returns `portals` (normalized domains of accepted jobs) and
  `consents_required` (active allowlisted adapters missing `portal_account`
  or `auto_apply` consent), persisted on the batch snapshot and shown on the
  Batches page.
- [x] Portal adapter canary/drift fixture check (F-ADM-06 slice):
  bundled offline JSON fixtures replay apply forms through the guarded
  dry-run state machine (no live portal access); admin endpoint
  `POST /admin/portals/{id}/canary` persists results, auto-degrades active
  adapters on selector drift, and audits the run; Admin page shows last
  result/failure reasons + run button.
- [x] Consented account-creation flow (F-PORT-03, migration `phase2_016`):
  distinct per-portal `auto_create_accounts` consent + `portal_account`
  consent, gated by adapter `create_account` capability and
  `FEATURE_ACCOUNT_CREATION` (default off); API rejects credential/OTP
  fields, parks created accounts at `pending_verification` with
  user-completed email/OTP handoff (agent never accepts terms), stores only
  worker vault refs, and revoke purges refs + denies both consents; Portals
  page adds consent controls and handoff guidance.
- [x] Admin feedback insights (F-MATCH-05 slice): `GET /api/v1/admin/feedback/summary`
  (`limit` 1-50) adds top applied companies alongside saved/dismissed
  aggregates; Admin console Match feedback card adds a per-list limit selector,
  refresh, empty state, three company leaderboards, and a recent-signals feed
  with action chips, short ids, weights, and timestamps.
- [x] Admin feedback insights (F-MATCH-05 slice): `GET /api/v1/admin/feedback/summary`
  (`limit` 1-50) adds top applied companies alongside saved/dismissed
  aggregates; Admin console Match feedback card adds a per-list limit selector,
  refresh, empty state, three company leaderboards, and a recent-signals feed
  with action chips, short ids, weights, and timestamps.
- [x] Per-environment feature flags (F-ADM-05, migration `phase2_017`):
  `feature_flags` DB overrides keyed by `(environment, key)` resolve
  DB → env setting → static default for `auto_apply`, `account_creation`,
  `alerts`, `new_sources`, and `prompt_variants`; admin `GET /admin/flags`
  and `PATCH /admin/flags/{key}` (admin-only, validated environment labels,
  audited `feature_flag.updated`) and an AdminPage Feature flags console
  section. Runtime gates: real apply/live view (`auto_apply`),
  `mode=create`/portal readout (`account_creation`), saved-search alerts
  (`alerts`), opt-in adapters (`new_sources`), deterministic prompt variant
  (`prompt_variants`).
- [x] LLM gateway, embeddings & hybrid recall (2026-12-28, migrations
  `phase5_001`/`phase5_002`): provider-agnostic gateway (OpenAI + Anthropic
  chat, OpenAI embeddings), LLM resume parsing merged under the deterministic
  parse, resume/job/answer embeddings with pgvector hybrid recall + vector
  answer reuse, bounded LLM planner + rerank in the matching agent,
  headline/summary-only LLM rewrite (fail-closed validator unchanged),
  golden-set parse eval harness, and RLS FORCE cutover groundwork
  (`docs/RLS_CUTOVER.md`). See the living tracker in
  [`docs/PHASES.md`](./docs/PHASES.md#development-tracker-living--updated-per-slice)
  for what remains (live pilot ToS review, keys/vendors, Phase 5).

See [`docs/PHASES.md`](./docs/PHASES.md) for the phased plan.
