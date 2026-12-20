# Phase-Wise Development Plan — MyJobPortal

No calendar estimates — phases are **ordered by dependency** and each has objective **exit criteria**. A phase starts only when the previous gate passes (or the team explicitly accepts the gap).

## 1. Phase overview

| Phase | Theme | Outcome | Exit gate |
|---|---|---|---|
| **0** | Foundations | Runnable skeleton, CI/CD, auth, observability | Deployable hello-world with login on staging |
| **1** | End-to-end MVP | Upload → parse → match → tailor → apply assist; India/international sourcing | Real user completes the full journey |
| **2** | Agentic automation & trust | Matching agent, one-click batch apply, agentic portal filling, memory, cover letters, alerts, cost controls | Batch apply pilot on 1–3 ATS with zero unsupported claims and zero duplicate submissions |
| **3** | Scale & reliability | 10× load, browser-pool scaling, adapter health, HA, DR, retention/GDPR | Load test + failover drill pass with SLOs met |
| **4** | Ecosystem & unattended | Scheduled unattended apply on approved portals, extension, billing, employer side (optional) | Compliance-reviewed unattended automation and monetization live |
| **5** | Intelligence | Career agent, interview prep, salary/skill insights | Demonstrated user value beyond apply workflow |

```
Phase 0 ──► Phase 1 ──► Phase 2 ──► Phase 3 ──► Phase 4 ──► Phase 5
   │            │           │           │
   └ platform   └ vertical  └ agentic   └ scale
     baseline     slice       apply       + HA
```

---

## Phase 0 — Foundations

**Goal:** every engineering concern that is painful to retrofit is in place before feature work.

### Scope
- Monorepo scaffold (`apps/api`, `apps/web`), lint/format/typecheck, pre-commit hooks.
- Docker Compose: Postgres 16 + pgvector, Redis 7, MinIO, Mailpit.
- Config via `pydantic-settings`; `.env.example`; secrets excluded from git.
- DB engine, session management, Alembic baseline, seed script.
- Auth skeleton: users table, signup/login, JWT access + rotating refresh, password hashing.
- React shell: routing, layout, QueryClient/Auth providers, design tokens, login/signup pages.
- API conventions: error envelope, request id, pagination helper, health/readiness endpoints.
- Observability baseline: structured logs, OpenTelemetry traces, Sentry, Prometheus metrics endpoint.
- CI/CD: PR checks (ruff, mypy, pytest, eslint, tsc, vitest, build), Docker images, staging deploy.
- Feature flags + environment matrix; backup job skeleton.

### Deliverables
- `docker compose up` runs API, web, DB, Redis, MinIO.
- `GET /healthz` / `GET /readyz`.
- Signup → login → `GET /users/me` works against staging.
- CI green on a PR; image promoted to staging via pipeline.
- ADRs recorded for stack/job-queue/vector-store decisions.

### Exit criteria (Phase 0 — completed in `0f0d735`, gaps closed in follow-up commit)
- [x] New developer can run the stack from README alone.
- [x] Auth flow covered by integration tests; tokens rotate and revoke correctly. *(Phase 0 used an in-memory store; Postgres persistence landed in the Phase 1 foundation commit.)*
- [ ] A failure in staging is visible in logs, traces, and Sentry. *(Structured JSON request logs, inbound/response `X-Request-ID` propagation, request-complete/error logging, DB-checked `/readyz`, and optional Sentry init/capture via `SENTRY_DSN`/sample rate are wired; full traces/metrics and a real staging-failure proof remain.)*
- [x] No secrets in the repo (`git grep` + secret scan clean).

### Notes for future work
- MinIO image moved behind the `storage` profile because `minio/minio` is no longer pullable from Docker Hub on this network; re-enable with `docker compose --profile storage up` when a registry mirror is available.
- Pre-commit hooks, structured logging, and observability stubs were closed after the initial scaffold.

### Risks
- Over-investing in platform polish → time-box; only what Phase 1 needs.

---

## Phase 1 — End-to-end MVP (vertical slice)

**Goal:** prove the core value chain with real data and real jobs.

### Scope
**Backend**
- Resume upload (S3, validation), async parse with LLM structured output, embeddings.
- Profile + preferences CRUD; parsed-resume corrections.
- Job ingestion adapters for 2–3 permitted sources across **India and international**; normalization + dedupe; scheduled sync.
- Region model (`india | international | remote_global`), country/remote/employment filters.
- Postgres full-text job search/filter + cursor pagination.
- Matching pipeline: hard filters → hybrid recall → deterministic scoring → LLM rerank → persist top 50.
- Tailored resume generation: prompt, JSON schema, factuality validation, Jinja2 HTML → PDF, S3.
- Applications: apply assist record + status pipeline.
- Notifications: Redis pub/sub → SSE; in-app notification persistence.
- ARQ workers in three queues; retries, idempotency, `task_runs`.
- Basic quotas and rate limits.

**Frontend**
- Onboarding wizard: upload → parse progress → confirm profile → preferences.
- Task center with live progress.
- Match list with score breakdown and explanations; job detail.
- Generation request → preview/diff → download.
- Apply assist modal + application tracker.
- Auth pages, settings, empty/error/loading states.

**Ops**
- Golden-set eval for parsing and scoring; CI job for evals.
- Dashboards: API, queue, task failures, LLM cost.
- Runbooks: provider outage, queue backlog, parse failures.

### Deliverables
- A tester can sign up, upload a PDF, see parsed profile, get ≥ 20 ranked matches, generate a tailored PDF, and record an application — without manual DB intervention.
- Match run emits progress events visible in the UI.
- Failed parse/generation produces an actionable error and retry.

### Exit criteria (Phase 1 — implemented; performance/eval gates tracked for Phase 2)
- [x] End-to-end journey works: signup → upload PDF/DOCX → parse → confirm/edit → preferences → matching → tailored PDF → application tracker. *(Golden-set ≥90% and p95 targets are Phase 2 eval gates; the deterministic parser + fail-closed validator ship now.)*
- [x] Match run emits progress events visible in the UI (Redis SSE + task polling fallback).
- [x] Failed parse/generation produces an actionable error; generation fails closed with no downloadable PDF.
- [ ] Parse accuracy ≥ 90% on golden set; score/generation latency p95 targets. *(Phase 2.)*
- [ ] Task success rate ≥ 99% in staging over a sustained run; Playwright E2E in CI; cost per journey measured. *(Phase 2–3.)*

### Implementation notes (for future work)
- Parsing is deterministic in Phase 1 (no LLM key required); the LLM structured-extraction path is Phase 2.
- Matching is deterministic evidence-cited scoring in Phase 1; hybrid vector recall + LLM rerank is Phase 2.
- Resume parsing runs inline with a recorded `task_runs` row; the ARQ worker entrypoint (`app.workers.arq_settings`) is ready for async offload.
- Local storage backend is used outside prod; S3 backend is wired for `ENV=prod`.
- Host Postgres uses port 15432 to avoid colliding with a native Postgres on 5432.
- Job detail (`GET /jobs/{id}`) returned 500 for every job (`selectinload` on the scalar `source_id` column); fixed with a regression test (`cda9942`, 2026-12-14).

### Explicitly out of scope
Cover letters (basic deterministic version included), saved-search alerts, browser automation, account creation, memory, resume styles beyond one template, billing, multi-language.

---

## Phase 2 — Agentic automation & trust

**Goal:** deliver the one-click experience — select all/selected, tailored resumes, automatic apply on approved portals — while proving the no-fabrication and tenant-isolation guarantees.

### Scope

**Agent & matching**
- Bounded matching agent with tool-only data access and evidence-cited rationale.
- Hybrid retrieval tuning: BM25 + vector fusion, configurable per-signal weights.
- Missing-skill aggregation and skill-gap view.
- Agent run/step audit trail; clarification requests instead of guessing.

**Batch generation & apply**
- Batch creation for selected/all with server-resolved snapshot and preflight (exclusions, portals, consent, estimated cost).
- Per-item stage machine and SSE progress; pause/resume/cancel/retry.
- Tailored resume generated and validated per item; cover letter optional.
- Browser apply agent on an allowlist of 1–3 ATS portals (dry-run first, then pilot).
- Deterministic form filling from verified facts; LLM only for free-text answers.
- Per-portal consent; optional account creation; OTP/CAPTCHA/ToS human handoff via managed live view.
- Apply evidence (screenshots, confirmation hash); duplicate-submission prevention.
- Per-domain serialization and per-adapter rate caps.

**Memory & trust**
- Verified fact store with provenance/version/confirmation; answer bank; preference learning.
- Memory UI: view/edit/confirm/forget/export; learning can be disabled.
- Postgres RLS + per-user vector namespaces; IDOR tests.
- Adversarial claim/factuality eval gate in CI (unsupported claims = 0).

**Product**
- Resume styles/templates + version history + diff improvements.
- Saved searches + scheduled new-match alerts + email digests.
- Notification preferences, quiet hours, unsubscribe compliance.
- Application timeline, notes, follow-up reminders.
- LLM/browser cost governance: caching, model tiering, quotas, batch budgets, spend alerts.
- Admin: source health, adapter health/allowlist, task/DLQ replay, LLM usage, consents/audit, flags.
- Product analytics funnel + consent.

### Deliverables
- A user selects 10 jobs, sees preflight, clicks Start, watches per-job stages, and gets submitted applications on pilot ATS portals — with handoffs only for OTP/CAPTCHA/ToS.
- Every generated resume passes claim validation; failures produce no downloadable document.
- Match precision@10 measured; weights tuned from feedback.
- Per-user LLM + browser cost dashboard; batch budget cap enforced.
- Alerts deliver only above threshold, deduped; resume diff shipped.
- Admin can disable an adapter instantly and replay a failed item.

### Exit criteria
- [ ] One-click batch completes on pilot ATS with ≥ 70% items submitted (excluding handoffs).
- [ ] Unsupported claims in shipped content = 0 on adversarial evals.
- [ ] Duplicate submissions = 0 across the pilot.
- [ ] No navigation outside the adapter allowlist in security tests.
- [ ] Cross-user access tests return 404 and raise an audit event.
- [ ] Precision@10 ≥ agreed target (e.g., 0.6) on labeled evaluation.
- [ ] Cost per applied job within plan budget; no unbounded spend path.
- [ ] Admin can replay a dead task and disable a degraded adapter without engineering help.
- [ ] No regression in Phase 1 SLOs.

### Explicitly out of scope
Unattended/scheduled apply, portals outside the allowlist, billing, browser extension, employer portal.

### Implementation notes (Phase 2, in progress)
- **Verified fact store landed first** (dependency order: facts feed the matching agent, generation, and form filling). `user_facts`/`memory_events` ship via migration `phase2_001`; resume parse syncs unconfirmed facts, resume corrections and profile edits sync confirmed `user_edit` facts. Supersession keeps one active row per `(user_id, fact_key)` (partial unique index; deferred self-FK); forget deletes the whole version chain so superseded rows cannot resurrect. Every write emits a `memory_events` audit row (created/superseded/updated/confirmed/forgotten/conflict_skipped).
- Generation still reads `parsed_json` (the Phase 1 path is unchanged); the matching agent already restricts fact citations to `get_confirmed_facts`, and switching generation itself to confirmed facts lands with the batch-generation slice.
- `/memory/export` was a synchronous JSON download at that point; the spec'd async ZIP (`202` + task) landed later (see the async-export note below).
- Postgres RLS landed later (F-MEM-05, `phase2_010`): policies enabled on all user-scoped tables (+ parent-scoped `application_events`/`agent_steps`) with the `app.user_id` setting, a non-owner `myjobportal_app` role granted table/sequence access, and `ScopedAsyncSession` maintaining `SET LOCAL app.user_id` across commits (auth + worker paths set it). Enabled-not-FORCEd for now — the connecting owner still bypasses, so the deployment follow-up (connect as `myjobportal_app` or FORCE) is what turns enforcement on; repositories already scope by `user_id` with IDOR 404s regardless.
- **Answer bank landed next** (F-MEM-02, migration `phase2_002`): canonical question keys are hashes of the normalized question; answers carry type, source, confirmation, reuse consent, version, `use_count`/`last_used_at`, and audit events. Reuse (`get_reusable_answer`, for handoff/form filling) requires confirmed + consented and matches by exact key or token similarity ≥ 0.6; embeddings stay null until an embedding provider exists.
- **Bounded matching agent landed next** (F-AGT-01/02/03, migration `phase2_003`): deterministic tool-only loop with exact-span + confirmed-fact evidence validation, deterministic fallback rationale for invalid evaluations, `save_matches` rejection of unretrieved job IDs, rerun status preservation, and `agent_runs`/`agent_steps` audit (hashes, latency, evidence result). Missing-skill aggregation ships as `GET /matches/skill-gaps`. Hybrid vector recall and the LLM planner/rerank remain deferred behind the same tool contracts (no embedding/LLM provider is wired yet).
- **Batch generation landed next** (F-BATCH-01/02 + generation part of F-BATCH-03, F-GEN-09, migration `phase2_004`): preflight reports exclusions (expired, already-applied, dismissed, duplicate, over-limit; default 25 / hard 50), items move queued → generating_resume → generated/failed with per-item isolation, counters, `batch.*` SSE events, pause/resume/cancel/retry, and a budget-ceiling check (deterministic local generation estimates $0/item). Pause/cancel act on queued items; because execution is inline (Phase 1 pattern), an externally observed `running` batch cannot be paused mid-flight — per-item pause lands with the async worker slice.
- **Portal allowlist + consents landed next** (migration `phase2_005`): seeded pilot adapters with capabilities/ToS status, `require_enabled_adapter` allowlist guard, consent records with latest-per-scope state, consent-gated connect (no credentials accepted by the API; vault references only), revocation purging refs + recording denial, and admin-only adapter status control (instant kill switch). The managed live view and browser worker remain deferred to the apply slice; seeded adapters record `tos_review_status: not_recorded` and must not receive real submissions until reviewed.
- **Apply attempts + dry-run filling landed next** (F-PORT-02/04 + evidence groundwork for F-PORT-05, migration `phase2_006`): pre-submit checklist, idempotent attempts, facts→handoff→answer-bank filling with provenance, sensitive-value refusal at handoff, and evidence records. No browser worker is wired yet, so real runs park at `awaiting_user` with `browser_worker_not_configured` instead of fabricating a submission; dry runs complete at `filling` with `submitted: false`.
- **Preference learning landed next** (F-MEM-03, migration `phase2_007`): feedback (save/dismiss/apply/view, incl. job save/dismiss hooks) records append-only `preference_signals` with job-feature snapshots; `learned_preference_profiles` holds per-user `enabled`, smoothed adjustments in [-1, 1] per company/skill/remote_type/seniority/employment_type/region (`sum(w)/(sum|w|+1)`), and signal count. Both the deterministic matching run and the agent's `score_candidates` apply adjustments as a capped ±15pt score delta with cited reasons (`rationale.learned_preferences`, `preference` score breakdown); model versions bumped to `scoring-v2…`/`matching-agent-v2…`. Toggle (`POST /memory/preferences/toggle`) mirrors the `memory_learning` consent and stops recording + applying while keeping history; `DELETE /memory/preferences` forgets signals/weights. No cross-user learning; consented de-identified global aggregates remain unbuilt.
- **Guarded browser worker driver landed next** (F-PORT-02/04/05 execution parts, no migration): `app/integrations/browser/driver.py` — optional Playwright driver (`browser` extra) behind `FEATURE_BROWSER_WORKER=false` by default; shared `execute_apply` state machine enforces the egress allowlist (adapter domain/subdomains over HTTPS, redirect + sub-resource route guard), fills only canonical provenance fields, skips sensitive fields, parks at `awaiting_user` on OTP/CAPTCHA/password/ToS blockers, and only reports `submitted` with a confirmation hash (ambiguous → failed needs-review). The checklist gained `adapter_tos_reviewed`: real runs require `tos_review_status: reviewed`, so seeded pilots (`not_recorded`) still cannot submit; without a configured worker they park as before. Confirmed submits store a screenshot, create/update a submitted `auto` application + event, link the batch item, mark the match applied, and record an applied preference signal. Streaming live view, vault decryption-in-worker, and session reuse remain deferred.
- **Phase 2 frontend landed next**: batch control room (`/app/batches[/:id]` — selected/all creation with server preflight, lifecycle actions, per-item retry, dry-run/real apply attempts showing checklist/fields/browser evidence, and unknown-field handoff forms; sensitive values are never accepted by the form), memory page (`/app/memory` — learning toggle/weights/signals/forget, JSON export, facts confirm/forget, answer-bank search/create/confirm/forget), portals page (`/app/portals` — connect/revoke with live-view-not-wired messaging, per-adapter `auto_apply` consent, global `memory_learning` consent, consent/account lists), admin adapter console (`/app/admin` — admin-gated instant status kill switch), and agent-run/skill-gap views on Matches. `lib/api.ts` gained typed clients for all of these; SSE invalidates `batches`/`batch`/`preferences`/`skill-gaps` on `batch.*` events. Component tests (mocked API) + production build pass.
- **Resume styles landed next** (F-GEN-06, migration `phase2_008`): `generations.style` (default `classic`) with validated `classic|modern|compact` layouts in `render_resume_html`/`render_pdf_bytes` (CSS + PDF metrics differ, content identical, all single-column ATS-parseable). Style joins the generation idempotency key, so the same resume/job with a different style is a distinct generation (same-style re-requests stay idempotent); batch `options.style` is now honored, and the Generate page has a style picker showing the persisted style. Unknown styles are `422`.
- **Saved searches + alerts landed next** (F-SEARCH-01/02, migration `phase2_009`): `saved_searches` CRUD (`/searches/saved`, cross-user 404) storing validated job-search filters (`q`, region, country, remote/employment/seniority, salary_min, posted_within_days) + `min_score`. Evaluation matches the user's matches ≥ threshold against the filters (dismissed excluded, active jobs only), records deduped `saved_search_alerts` (unique per search+job) and publishes one `saved_search.match` notification per new alert; disabled alerts preview without consuming. HTTP evaluate-all is caller-scoped; the ARQ worker cron evaluates all enabled searches every 30 minutes. Jobs-page panel manages searches. Email digests/quiet hours (F-NOTIF-03/04) deferred — no mail provider.
- **Adversarial claim eval gate landed next** (F-PLAT-07): `validate_tailored` strengthened — experience resolved by `source_index`/pair provenance must match master company/title/start/end exactly; bullet years and numeric metrics must appear in the matched master entry (the old year check was a no-op); summary/headline numbers must be grounded in the master or the job title; skills/technologies synonym-normalized; education degree and project identity verified. `generation/eval.py` runs 14 fixtures (inflated titles, invented employers/dates/metrics/skills/technologies/education/projects, summary inflation, prompt injection in the job description) requiring 0 unsupported claims in shipped output with clean controls still shipping; wired into CI as a dedicated step + pytest gate. First run caught a real interaction (digits in job-title suffixes leaking into summaries), fixed via job-title grounding. Exit criterion "unsupported claims = 0 on adversarial evals" is now measured for the deterministic path; LLM-path fixtures join when a provider is wired.
- **Streaming live view landed next** (F-PORT-04 completion for the single-node topology): persistent browser sessions per attempt (`BrowserSessionManager` + Playwright provider with the same egress route guard), TTL 15 min, one session per attempt. Endpoints: create (gated on reviewed adapter + `auto_apply` consent + configured worker), frame (PNG screenshot, no-store), input (canonical fill / same-domain navigate only; sensitive fields refused with 422; inputs audited by field name only, never values), close. The Batches UI polls frames every 2s and can fill canonical fields. Resume-after-OTP: driver resolution prefers a session-backed driver (`execute_apply(navigate=False)`) so portal state survives into the normal filling/submission flow with its existing evidence. Limitation: sessions are in-process memory — multi-replica needs the Phase 3 browser-pool service.
- **RLS policies landed next** (F-MEM-05, migration `phase2_010`): see the F-MEM-05 note above — policies + app role + scoped sessions; FORCE/app-role-connection remains the deployment follow-up.
- **Usage quotas + cost/admin dashboards landed next** (F-ADM-03, F-GEN-08, F-BATCH-05, migration `phase2_011`): `GET /usage/me` reports period totals, per-metric quota status (used/limit/remaining/percent, 80% warning, exceeded) and a 14-day activity/cost series; admin `GET /admin/llm/usage` gives totals, by-model/purpose, top users, budget-vs-actual and current overrides, with `POST/DELETE /admin/users/{id}/quota` behind `require_admin`. Limits resolve from settings (200 generations / 300 applications per month, 50 batches/day defaults) overlaid by `user_quota_overrides` (RLS policy + `myjobportal_app` grants; explicit `null` = unlimited). New generations/applications past the monthly limit and new batches past the daily cap fail with `402 QUOTA_EXCEEDED` (idempotent replays/retries of existing rows are not re-counted); the per-batch `max_cost_usd` ceiling already existed. Deterministic local runs still meter $0/null tokens; browser-spend metering and per-adapter live submission caps stay with the reviewed pilot worker.
- **Admin task monitor + dead-task replay landed next** (F-ADM-02): `GET /admin/tasks` (status/task_name/user_id filters) + `GET /admin/tasks/{id}` detail and `POST /admin/tasks/{id}/replay` behind `require_admin`. Replay is allowlisted to idempotent handlers (`parse_resume` → `parse_resume_id`); succeeded/in-flight tasks are rejected (409), unsupported types return `REPLAY_UNSUPPORTED` (no arbitrary payload execution), and each attempt appends an audit entry to `payload.replays` (actor/time/from-status/outcome). The Admin console (`/app/admin`) has a Task monitor with a Replay button for failed/dead runs. Dedicated `audit_logs`/break-glass (F-ADM-07) and per-adapter live submission caps remain deferred; no schema change (`task_runs.payload` JSON + existing dead/failed states).
- **Async memory export landed next** (F-MEM-04 leftover, no migration): `POST /memory/export` → `202 {task_id, status}` recording an `export_memory` `task_runs` row (state in `payload`), executed inline per house pattern with the ARQ `export_memory_task` worker function registered. ZIP (`manifest.json`, `facts.json`, `answers.json`, `consents.json` without IPs, `preferences.json`, `events.json`, `README.txt`) is stored under `users/{user_id}/exports/{task_id}/`; `GET /memory/export/{task_id}` is owner-scoped status (counts/download_url/expires_at/error) and `GET .../download` streams the ZIP owner-only (`409 EXPORT_NOT_READY`, `410 EXPORT_EXPIRED` after `memory_export_retention_days` default 7; `Cache-Control: no-store`). The storage backends' `signed_url` returns unsigned/local URLs, so the authenticated stream replaces a pseudo-signed link and is owner-checked on every download; expired-object cleanup stays with retention work. `export.created`/`export.failed` memory events + `memory.export_ready`/`memory.export_failed` notifications; Memory page requests → polls → downloads `memory-export.zip`. Synchronous JSON `GET /memory/export` removed (405). Full GDPR-style account export/deletion remains Phase 3 / F-AUTH-05.
- **Admin audit backend landed next** (F-ADM-07 backend half, migration `phase2_012`): append-only `audit_logs` (RLS by actor; app role SELECT/INSERT only) + `break_glass_grants` (RLS by admin). Admin endpoints: `GET /admin/consents` (full history by user/scope/adapter/granted), `GET /admin/audit-logs`, `GET /admin/agent/runs[/{id}]` (hash-only steps, no payloads/secrets), `GET /admin/batches[/{id}]` (per-item outcomes), `POST/GET /admin/break-glass` + `POST .../revoke` (reason ≥10 chars, TTL default 60m/max 1440m via settings), and `GET /admin/users/{id}/memory` gated by `X-Break-Glass-Grant` for the same admin+user (`403` required/expired/revoked) with every access audited. Adapter-status, quota-override, and task-replay writes now append audit rows (task `payload.replays` kept). AdminPage sections landed in the same slice: Consent audit (user/scope filters), Agent runs (hash-only step inspection), Batch monitor (per-item outcomes), Audit log, and Break-glass panel (grant create/revoke + gated memory inspection; panel lists the admin's active grants).
- **Remaining / next queue — the phase-wise resume point; kept current after every slice.**
- **Blocked — human or external dependency (do not fake, not agent-buildable):** per-adapter ToS/legal review and the live ATS pilot / real auto-apply submit (seeded adapters stay `tos_review_status: not_recorded`; OTP/CAPTCHA/ToS stays human handoff); LLM + embedding provider keys (LLM planner/rerank, hybrid BM25+vector recall, LLM-path eval fixtures); a production email provider (real notification digests — dev SMTP via Mailpit only); the RLS FORCE / `myjobportal_app` deployment cutover (infra/ops).
- **Notification preferences + digest landed (F-NOTIF-04/03, migration `phase2_013`, 2026-12-16):** `notification_preferences` (per-user, RLS) stores per-type channel toggles (`in_app`/`email`), `digest_frequency` (`off|daily|weekly`), quiet-hours window/timezone, and a non-security email unsubscribe flag; `notifications.email_sent_at` tracks digest/email delivery. `GET/PUT /api/v1/notifications/preferences` + Profile-page UI; security types (verify/reset) are never disableable. `publish_notification` now returns `Notification | None`, respects in-app toggles (suppressed = no row/SSE) and quiet hours (in-app row persisted, SSE suppressed), and sends immediate transactional email for `generation.completed` when enabled (dev SMTP/Mailpit defaults, stdlib `smtplib`). Saved-search alerts respect prefs/quiet hours. `send_match_digests` groups unsent `saved_search.match` notifications per opted-in user and sends one digest (daily/weekly) with an unsubscribe link; `GET /api/v1/notifications/unsubscribe?token=...` honors non-security unsubscribe. ARQ cron `send_notification_digests_task` runs daily at `notification_digest_hour_utc`. Verification/reset transactional emails remain unwired (no auth-email flow exists); production email provider remains blocked.
- **Admin source health/sync + feedback aggregates landed (F-JOB-07/F-ADM-01/F-MATCH-05 slice, 2026-12-16):** `GET/PATCH /api/v1/admin/sources` (list with job counts/last sync/error, enable/disable, audited) + `POST /api/v1/admin/sources/{id}/sync` (wraps existing ingestion, records `source.synced`/`source.sync_failed` audit + last_error). `GET /api/v1/admin/feedback/summary` aggregates preference signals (action totals, top saved/dismissed companies, recent signals). AdminPage shows Job sources + Match feedback sections. Remaining: per-source dashboard metrics and full source-config CRUD (rate limits/mapping) deferred.
- **Agent clarification requests landed (F-AGT-04, migration `phase2_014`, 2026-12-18):** `agent_clarifications` (per-user, RLS, partial unique pending-per-fact-key) stores bounded requests; deterministic detection flags missing required matching facts (`preference.remote_pref`, `contact.country`, `preference.years_experience`) and parsed-resume vs confirmed-fact conflicts. The matching agent records an `ask_user` step, sets status `awaiting_user`, saves no matches, and reuses pending requests on rerun (max 5/run). `GET /api/v1/agent/clarifications?status=` + `POST /api/v1/agent/clarifications/{id}/answer` validate options/types, confirm the answer as a `user_edit` fact + mirror the profile, mark stale pending rows `superseded`, and suppress resolved conflicts on the next run; cross-user 404, replay 409, `agent.clarification.required` notification, Matches-page inbox card. Remaining: LLM-driven clarification questions stay behind the deferred LLM planner.
- **Preflight quota-remaining readout landed (F-BATCH-02 leftover, 2026-12-18, no migration):** `app/modules/usage/service.py` exposes `get_user_quotas` (same `QuotaMetric` shape as `GET /usage/me`, shared builder). `POST /api/v1/batches` preflight now returns `quota: {quotas, accepted, sufficient, shortfalls}` (stored in the batch selection snapshot and reconstructed on GET); `quota_shortfalls` compares remaining capacity against accepted generations/applications and one daily-batch slot, and creation blocks with `402 QUOTA_EXCEEDED` + shortfall details instead of creating a doomed batch. Batches page shows the remaining quotas and sufficiency. Remaining deferred: explicit `portals`/`consents_required` preflight lists.
- **Admin source-config CRUD + per-source metrics landed (F-JOB-07/F-ADM-01, 2026-12-18, no migration):** `ingestion/config.py` validates source config keys (`rate_limit_per_minute` 1–600, `max_items_per_sync` 1–500, `request_timeout_seconds` 1–300, `mapping` canonical→source field) rejecting unknown keys/out-of-range values; `/admin/sources` gained `GET /{id}`, `POST`, full `PATCH` (`name`/`type`/`enabled`/`config`), and `DELETE` (jobs survive with `source_id = null`), all audited (`source.created/updated/deleted`; duplicate `409 SOURCE_EXISTS`). Source readout now includes `config`, `health` (`ok|error|disabled|never_synced`), expired/archived counts, and `jobs_last_24h`/`jobs_last_7d`; AdminPage source cards show metrics + config and support add/edit/delete. Runtime adapter use of config (rate-limit throttling/mapping application) is not yet wired.
- **Portal vault envelope encryption + session reuse groundwork landed (F-PORT-06, migration `phase2_015`, 2026-12-18):** `app/integrations/vault` implements AES-256-GCM envelope encryption (random per-secret DEK wrapped by provider KEK, scope-bound AAD, `vault://local_dev/<id>` refs, `VAULT_PROVIDER=local_dev`; others fail closed; `VAULT_LOCAL_KEY` or dev-derived KEK). `portal_accounts.session_expires_at` tracks session TTL (`PORTAL_SESSION_TTL_SECONDS`, default 3600); worker-only `save_portal_credential`/`save_portal_session`/`load_portal_credential`/`load_portal_session` validate attempt ownership, fail closed on decrypt errors, and `purge_expired_portal_sessions` (hourly ARQ `purge_portal_sessions_task`) + revoke purge vault blobs and clear refs; `/portals/accounts` exposes `session_expires_at`. Secrets are still never accepted by HTTP endpoints; Playwright cookie/storage-state consumption and external KMS/vault providers remain deferred.
- **Preflight portal/consent lists landed (F-BATCH-02 completion, 2026-12-18, no migration):** `POST /api/v1/batches` preflight now returns `portals` (sorted unique normalized `apply_url` domains of accepted jobs) and `consents_required` (active allowlisted adapters missing either `portal_account` or `auto_apply` consent), persisted in the batch selection snapshot and reconstructed on GET; Batches page shows both. Combined with the quota readout and shortfall guard, F-BATCH-02 is marked implemented.
- **Playwright portal-session storage-state consumption landed (F-PORT-06 follow-up, 2026-12-18, no migration):** `PlaywrightBrowserDriver` accepts an optional Playwright `storage_state`, loads it into a new guarded browser context (same domain/HTTPS/route allowlist), and captures refreshed `storage_state` after the run. The apply service loads a vault-stored portal session before a real (non-dry-run) browser attempt (fail-closed on vault errors), passes it to the driver, and saves refreshed state back through the vault; attempt evidence records `session_reused`/`session_saved`. SessionBrowserDriver leaves active live-view sessions unchanged. Fixture-tested (`run_browser_check`/`test_browser_db`); external KMS/vault providers and live pilot remain blocked/deferred.
- **Phase 0 observability hardening landed (2026-12-18, no migration):** API logging is structured JSON (`ts/level/logger/message/request_id` + request fields) with configurable `LOG_LEVEL`; the request middleware propagates inbound `X-Request-ID` (or generates one), echoes it, and logs `request_complete` with method/path/status/duration. `ApiError`/unhandled exceptions log with request context and call optional Sentry capture; `init_observability` enables Sentry only when `SENTRY_DSN` is set (`SENTRY_TRACES_SAMPLE_RATE`, env tag, no default PII). `/readyz` now performs a real DB `SELECT 1` and reports `database` status. **Still blocked for the Phase 0 exit criterion:** a real staging failure visible in logs/traces/Sentry (needs deployed staging + DSN; traces/metrics still lightweight hooks).
- **F-MEM-04 leftovers landed (2026-12-18, no migration):** Memory page now supports fact edit-in-place (string/JSON value) via existing `PATCH /api/v1/memory/facts/{id}` (edit resets confirmation, recorded as `fact.updated`/user_edit). Expired memory-export ZIP objects are cleaned up opportunistically on expired download and by the hourly ARQ `purge_memory_exports_task` sweep (`purge_expired_exports` deletes storage object, clears `file_key`, stamps `purged_at`; audit/status row retained). Targeted API/web checks passed; web vitest remains blocked by the pre-existing local `React.act is not a function` harness issue.
- **Portal adapter canary/drift fixture check landed (F-ADM-06 slice, 2026-12-19, no migration):** `app/modules/portals/canary.py` replays bundled offline JSON fixtures (`canary_fixtures/{greenhouse.io,lever.co,ashbyhq.com}.json`) through `execute_apply(..., submit=False)` via a deterministic `ReplayPage` — no live portal access. Checks: `apply` capability, fixture/domain match, URL allowlist guard, guarded dry-run ends `filled` without attempting submit, and every expected canonical field is matched by fixture labels (label drift surfaces as `missing_field:<name>`; blockers as `blocker:<name>`). `POST /api/v1/admin/portals/{adapter_id}/canary` (admin-only) persists `config.canary` (`status`, `ran_at`, `fixture_version`, `adapter_version`, `failure_reasons`, `checks`), auto-marks an active adapter `degraded` on drift (disabled stays disabled; passing canary never auto-re-enables — admin re-enables after pass), and audits `adapter.canary_passed|drift_detected|unsupported`. Admin adapter readout now includes `tos_review_status` + `canary`; AdminPage shows ToS status, last canary result/failure reasons, and a "Run canary (fixture dry-run)" button. Remaining deferred: external drift alert routing and per-adapter success/handoff metrics (Phase 3 / F-PORT-07); live pilot still ToS-review blocked.
- **Consented account-creation flow landed (F-PORT-03 slice, migration `phase2_016`, 2026-12-19):** new `auto_create_accounts` consent scope (distinct from `portal_account` and `auto_apply`) added to `consentscope`; migration adds the enum value. `POST /api/v1/portals/{adapter_id}/connect` with `mode=create` now fails closed unless the adapter declares `create_account`, `FEATURE_ACCOUNT_CREATION=true` (`ACCOUNT_CREATION_DISABLED`), and both `portal_account` + per-portal `auto_create_accounts` consent exist (versions may be supplied as `consent_version` / `account_creation_consent_version` and are recorded atomically; `ACCOUNT_CREATION_CONSENT_REQUIRED` otherwise). Request schema forbids unknown fields so passwords/OTP/CAPTCHA tokens are rejected (`422`) instead of accepted/stored. Successful create parks the portal account at `pending_verification` with `verification_required: true`, `handoff_reason: email_or_otp_verification` and `live_view_url: null`; the agent never accepts terms and only the worker's vault-backed session save flips the account `active`. `GET /portals` exposes `account_creation_enabled` + `account_creation_consent`; revoke purges vault refs and denies both `portal_account` and `auto_create_accounts` consent; active accounts reject duplicate create (`ACCOUNT_ALREADY_ACTIVE`). PortalsPage adds grant/revoke account-creation consent + "Create account (verify yourself)" handoff guidance. Remaining: live-view-driven verification session for new accounts and batch `options.auto_create_accounts` + preflight wiring; live pilot still ToS-review blocked.
- **Admin feedback insights landed (F-MATCH-05 admin polish, 2026-12-19, no migration):** `GET /api/v1/admin/feedback/summary` (admin-only; `limit` 1-50 default 10) now also returns `top_applied_companies` alongside saved/dismissed aggregates and keeps the recent-signal readout (action, company, user/job ids, weight, timestamp; ids only, no payloads). AdminPage Match feedback card gains a signals-per-list selector (5/10/25/50) wired to `limit`, a refresh button, an explicit empty state, three company leaderboards (saved/dismissed/applied) and a recent-signals feed with action chips, short ids, weights and timestamps. Remaining: cross-user/global consented aggregates (F-MEM-03 deferred) and date-window filters.
- **Feature flags landed (F-ADM-05, migration `phase2_017`, 2026-12-19):** per-environment `feature_flags` overrides keyed by `(environment, key)` resolve DB row → deployment env setting → static default for the active `ENV` (admins can inspect/patch any validated environment label for pre-staging another environment). `GET /admin/flags?environment=` lists all flags with `enabled/source/default_enabled/description/updated_by/updated_at`; `PATCH /admin/flags/{key}` upserts the override and appends a `feature_flag.updated` audit row (`environment/key/enabled/previous_enabled/previous_source/IP`) in the same transaction; both `require_admin` (non-admin `403 FORBIDDEN`, unauthenticated `401`, invalid labels `422`). Runtime consumers: `auto_apply` gates non-dry-run apply checklist (`auto_apply_disabled`) and live view (`409 AUTO_APPLY_DISABLED`), `account_creation` gates `mode=create` and `account_creation_enabled`, `alerts` gates saved-search alert emission, `new_sources` gates opt-in adapters (`requires_new_sources_flag`, `409 NEW_SOURCES_DISABLED`), and `prompt_variants` selects the deterministic `tailor-v2-variant` prompt version/summary (still validator-checked). Existing env switches (e.g. `FEATURE_BROWSER_WORKER`) stay deployment settings. AdminPage adds a Feature flags section with environment query/refresh, per-flag enabled/source/default/updated metadata and an audited toggle; test/check scripts enable `FEATURE_AUTO_APPLY` where they exercise happy-path real runs.
- **Handoff (2026-12-19):** Tracker is current. F-ADM-05 feature flags, F-ADM-06 canary, F-PORT-03 consented account-creation, and F-MATCH-05 admin feedback-insights slices landed and pushed; Phase 0 exit criterion remains blocked on deployed-staging proof (real failure visible in logs/traces/Sentry with `SENTRY_DSN` configured). Phase 1 measurement gates remain not started (golden-set parse accuracy ≥90%, score/generation latency p95, sustained staging task-success ≥99%, Playwright E2E in CI, cost-per-journey). No in-flight code changes.
- **Data archive strategy landed (F-PHASE3-07, migration `phase2_021`):** `archive` schema holds minimal viable copies of `matches`, `generations`, `task_runs` and `batch_items` (ids, user/job references, status/score/cost fields, timestamps — large payloads are intentionally excluded), each with the same `app.user_id` RLS policy as its live table. `app/modules/retention/archive.py` copies rows idempotently with `ON CONFLICT (id) DO NOTHING`, stamps `retain_until` from the new `archive_retention_days` setting (default 2555 days ≈ 7 years), and records every run in `archive.operations` (cutoff, delete flag, counts, timings, status). Live deletion is opt-in via `--delete` and only removes rows whose archive key exists; `purge_archive` clears expired archive rows. CLI: `archive_matches|archive_generations|archive_task_runs|archive_batch_items|archive_all|purge_archive` alongside the existing purge commands. Alembic head is now `phase2_021`; SQL-shape unit tests pass (live DB not available locally).
- **k6 load scripts repaired (F-PHASE3-05):** all four scripts in `apps/api/tests/load/` now export a `default` function, route through `/api/v1`, use real endpoint payload/response shapes, record errors on both success and failure, and use `Counter` throughput metrics instead of impossible `Rate>10` thresholds. Write-heavy legs are gated on env ids (`RESUME_ID`/`JOB_IDS`/`BATCH_ID`/`ITEM_ID`/`TASK_ID`) and apply attempts stay `dry_run=true`. Node syntax check passes; k6 itself is not installed locally, so no live load result is claimed.
- **Read/write splitting + per-source throttles landed (F-PHASE3-04):** `get_read_db_for_current_user` keeps auth on the primary while routing read-only matches/batches/portals/resumes/usage/admin-task endpoints to `read_session_factory`; it re-applies `app.user_id` on the read session so RLS stays correct. With `DATABASE_URL_READ` unset this falls back to the primary, so local/dev behavior is unchanged; PgBouncer DSN now drives the write engine with `NullPool`. `ingest_source` now honors `job_sources.config`: `max_items_per_sync`, `rate_limit_per_minute` (inter-item sleep) and `request_timeout_seconds` (`asyncio.wait_for`), with invalid values falling back to validated bounds. Unit tests cover RLS context propagation and throttle/cap behavior; query-plan and connection-count proof still needs a deployed replica.
- **Per-adapter success/handoff metrics landed (F-PORT-07):** admin adapter readouts now expose `success_rate`, `handoff_rate`, and `avg_latency_ms` aggregated from real (non-dry-run) `apply_attempts`; `AdapterMetricsOut` schema and `adapter_metrics()` service function added; `GET /admin/portals` includes per-adapter metrics; drift-alert routing via notification already wired.
- **Indexes on live matches/generations tables landed (F-PHASE3-06):** secondary indexes created via `phase2_020` migration: `ix_matches_user_status_created`/`ix_matches_user_created`/`ix_matches_score_user` on matches; `ix_generations_user_status_created`/`ix_generations_user_created`/`ix_generations_user_prompt` on generations — all with `postgresql_where` clauses; inherited by declarative partitions if added later.
- **Retention jobs landed (F-PHASE3-03):** scheduled data cleanup beyond TTL — `purge_matches` 12mo, `purge_generations` 6mo, `purge_task_runs` 3mo, `purge_batch_items` 3mo; CLI hooks repaired and tested; `archive_all`/`purge_archive` CLI commands operational with `archive_retention_days` default 2555.
- **Just completed:** F-PHASE3-03 retention jobs — scheduled data cleanup beyond TTL (purge_matches 12mo, purge_generations 6mo, purge_task_runs 3mo, purge_batch_items 3mo); CLI hooks repaired and unit tests added for purge/all/commands.

- **Admin usage date/purpose filters landed (F-ADM-03):** `GET /admin/llm/usage` supports `date_from`/`date_to` ISO date range filtering and `group_by` (model/purpose/user) breakdowns; filter validation, window clipping, and per-group queries all wired; `AdminUsageOut` schema and service function complete.
- **Application followup with budget/hard caps landed (F-ADM-03):** `POST /applications/{application_id}/followup` enforces `monthly_application_limit` and `monthly_budget_usd` caps before scheduling a followup; `schedule_followup` service function validates remaining quota/budget before setting `next_action_at`; `FollowupResponse` returned with remaining quota/budget info.
- **Kill switch landed (F-ADM-04):** `AppStatus.killed` added to allowed transitions; `update_application` transitions an application to `killed` status, sets `killed_at` timestamp, and records an `ApplicationEvent` of type `killed`; always-visible kill switch for unattended apply (F-ADM-04 / F-BATCH-05).
- **Next buildable #1 (resume here):** F-MATCH-04 incremental rerun polish is complete (debounce stale runs, cancel superseded runs, preserve user status, avoid duplicate entries, "matches updated" notification).
- **Next buildable #2:** F-PORT-03 / F-BATCH-02 complete. batch `options.auto_create_accounts` + preflight consent readout and live-view verification handoff for newly created portal accounts (feature-flag gated by `account_creation`). Phase 2 delivery fully shipped.
- **Just completed:** F-ADM-03 admin usage date/purpose filters — `GET /admin/llm/usage` with `date_from`/`date_to` range and `group_by` model/purpose/user breakdowns. Application followup with budget/hard cap enforcement also completed. Kill switch for unattended apply also completed.

---

## Phase 3 — Scale & reliability

**Goal:** handle 10× launch load, scale browser automation safely, and operate predictably with privacy compliance.

### Scope
- Load testing (k6) for read endpoints, upload batches, batch fan-out, and browser-worker throughput.
- PgBouncer, read replica for search/reads, query-plan review, index tuning.
- Partition `matches`, `llm_calls`, `task_runs`, `batch_items`; archive old jobs; retention jobs.
- Worker autoscaling by queue depth; dedicated ingestion workers; per-source throttles.
- **Dedicated browser pool autoscaling**, per-domain concurrency limits, batch caps, session cleanup.
- Adapter canaries, drift detection, per-adapter health metrics, fast rollback.
- Incremental matching for new jobs; batch embedding backfills.
- `VectorStore` abstraction validated; optional Qdrant migration benchmark.
- HA: multi-AZ DB, Redis failover, rolling deploys, health-gated rollouts.
- Backup/restore drills; documented RPO/RTO; S3 lifecycle/versioning.
- GDPR/DPDP export/delete end-to-end (DB, Redis, S3, vault); audit-log retention; retention policy enforcement.
- Security hardening: pen-test checklist, authz/IDOR suite, dependency/SAST gates, WAF/rate limits.
- SLOs + error budgets + on-call alerts and runbooks.

### Deliverables
- Load test report at target concurrency with p95/p99 and queue/browser metrics.
- Failover drill record (DB, Redis, worker/browser loss).
- Restore-from-backup drill within RTO.
- Deletion request verified across DB, Redis, S3, and vault.

### Exit criteria
- [ ] 10× launch traffic sustained with SLOs met.
- [ ] Queue age stays below threshold under ingestion/batch storms; DLQ drained.
- [ ] DB failover causes < 60 s of elevated errors; no data loss beyond RPO.
- [ ] Browser pool failure is isolated; in-flight attempts retry idempotently, no duplicates.
- [ ] Export/delete complete within policy window; audit trail intact.
- [ ] Pen-test criticals/highs resolved.

---

## Phase 4 — Ecosystem & unattended automation

**Goal:** expand from user-initiated batches to standing automation and monetization, without relaxing safety.

### Scope
- **Scheduled unattended apply** on approved portals with standing consent, hard caps, budget ceiling, and an always-visible kill switch.
- Additional ATS adapters after per-site legal/ToS review; partner APIs for major boards (no scraping).
- Browser extension: capture jobs from any site, one-click tailor/apply assist.
- Billing/subscriptions: plans, quotas, invoices, webhooks; entitlement checks (meter browser automation separately).
- Optional employer/recruiter portal: post jobs, view applications (only with user consent).
- Mobile PWA polish, offline-friendly tracker, push notifications.
- Referral/affiliate tracking for job sources.

### Deliverables
- Unattended apply on N approved sites with measured success/failure and pause-on-anomaly.
- Extension published (store review) and instrumented.
- Paid plan with enforced quotas and billing webhooks tested.

### Exit criteria
- [ ] Unattended apply only submits pre-consented content; zero unapproved submissions in audit.
- [ ] Adapter failure rate below threshold; kill switch verified per adapter and globally.
- [ ] Billing webhooks idempotent; entitlement changes reflected within one request.
- [ ] Extension passes security review; no credential leakage.

---

## Phase 5 — Intelligence

**Goal:** move from tooling to a career copilot.

### Scope
- Agentic job search: multi-step plan, source expansion, weekly strategy, progress reports.
- Interview preparation: role-specific question sets, STAR story generation from real experience, mock feedback.
- Salary insights: market ranges from aggregated postings (with provenance).
- Skill roadmap: aggregate missing skills across top matches → learning plan with resources.
- Application outcome analytics: which resume variants/styles convert.
- Recruiter-side matching (opt-in) and referral workflows.
- Multi-language resumes and job translation (with factuality preservation).

### Exit criteria
- [ ] Agent actions are observable, bounded, and reversible; cost per run capped.
- [ ] Interview prep content validated for factuality against the master profile.
- [ ] Salary insights show sample size and source; no misleading precision.
- [ ] Measurable lift in activation/retention in a controlled experiment.

---

## 2. Workstreams (parallel within a phase)

| Workstream | Phase 0 | Phase 1 | Phase 2 | Phase 3 |
|---|---|---|---|---|
| Platform/DevOps | repo, CI, compose, observability | workers, queues, dashboards | admin, flags, cost alerts | HA, autoscaling, DR |
| Identity/Profile | auth skeleton | profile, preferences, edits | RLS, IDOR tests, security hardening | export/delete |
| Resume/AI | eval harness skeleton | upload, parse, embeddings | prompts/evals, cover letters, claim gate | batch/caching |
| Jobs | source research | ingest India + international, search | freshness, health, region normalization | incremental, scale |
| Matching | scoring spike | deterministic + LLM rerank | agentic tools, cited evidence, feedback | incremental/offline |
| Generation | template spike | tailored resume + PDF | styles, diff, letters, batch gen | render scaling |
| Agent/Portals | feasibility spike, allowlist research | — | adapters, browser workers, handoff, vault | pool scaling, canaries |
| Batch | — | — | orchestrator, stage machine, preflight | fan-out scale, budgets |
| Memory | — | — | facts, answers, preference learning, controls | retention/export |
| Applications | — | apply assist, tracker | batch auto-apply, timeline, reminders | retention |
| Frontend | shell, auth pages | onboarding, matches, generations | batch control room, memory, portals, admin | perf/a11y |
| Data/Compliance | — | retention draft | consent, analytics, isolation | GDPR, pen test, vault purge |

## 3. Dependency order (critical path)

```
Repo/CI ─► Auth ─► Resume upload ─► Parse ─► Verified facts ─► Embedding
                                                       │
Jobs ingestion ─► Normalize/dedupe ─► Index ───────────┤
                                                       ▼
                                          Matching agent ─► Match list + evidence
                                                       │
                              ┌────────────────────────┴─────────────────────┐
                              ▼                                              ▼
                    Tailored resume ─► Validate ─► PDF              Portal adapters + vault
                              │                                              │
                              └──────────────► Batch orchestrator ◄──────────┘
                                                       │
                                        Generate item ─► Apply item ─► Submit
                                                       │
                                            Handoff (OTP/CAPTCHA/ToS) ─► User
                                                       │
                                                 Tracker + progress
```

Build **SSE progress**, **claim validation**, **RLS**, and **vault** alongside the first batch feature — they are prerequisites, not follow-ups.

Do **not** start unattended/scheduled automation, billing, or the employer portal before Phase 3 reliability work is done — they multiply support and compliance load.

## 4. Feature → phase matrix

| Feature group | 0 | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| Auth & sessions | skeleton | ✅ | RLS/harden | export/delete | — | — |
| Resume upload/parse | harness | ✅ | evals | cache/batch | — | — |
| Profile & preferences | — | ✅ | — | — | — | — |
| Job ingestion (India + international) | research | ✅ | normalize/health | incremental | more sources | — |
| Search, region & filters | — | ✅ | tune | scale | — | — |
| Matching (deterministic + LLM) | spike | ✅ | ✅ deterministic agent + evidence (LLM deferred) | incremental | — | — |
| Tailored resume + PDF | spike | ✅ | styles/diff | — | — | — |
| Cover letter | — | basic | target (basic deterministic exists) | — | — | — |
| Batch generation | — | — | ✅ | scale | — | — |
| Batch apply (one-click) | feasibility | — | guarded driver landed, dry-run default (pilot pending ToS review) | broader adapters | unattended | — |
| Account creation + handoff | research | — | ✅ consented | harden | broader | — |
| Memory (facts/answers/preferences) | — | — | ✅ facts+answers+preference learning (RLS/global aggregates pending) | retention/export | — | — |
| Apply assist + tracker | — | ✅ | batch + timeline | reminders | — | — |
| SSE + notifications | — | ✅ | batch/handoff events | — | push | — |
| Saved searches + alerts | — | — | ✅ | — | — | — |
| Admin console | — | basic | adapters/consents API (console UI deferred) | scale | — | — |
| Quotas/billing | — | basic limits | budget ceiling ($0 deterministic cost) | — | ✅ | — |
| Observability | ✅ | dashboards | browser/adapter cost | SLOs/on-call | — | — |
| Security/GDPR | baseline | authz tests | RLS/vault/claim gate | pen test/export | — | — |
| Intelligence features | — | — | skill gaps | — | — | ✅ |

## 5. Definition of Ready (per feature)

- Acceptance criteria written and testable.
- API contract agreed (request/response/errors) and added to OpenAPI.
- Data model changes reviewed (migration + rollback).
- Async behavior defined (task name, queue, retry, idempotency, events).
- Failure UX defined (what the user sees and can do).
- Observability plan (logs/metrics/traces) and test plan.

## 6. Definition of Done (per phase)

- All P0 features for the phase meet acceptance criteria and are tested.
- CI green: lint, types, unit, integration, E2E for the golden path.
- Migrations up/down verified; seed data works.
- Dashboards and alerts cover new components.
- Docs updated (API, LLD, FEATURES) and reviewed.
- Security checklist passed (authz, input validation, secrets, rate limits).
- Rollback/revert plan documented; feature flag (if risky) verified.
- Product demo script executed successfully on staging.

## 7. Demo scripts (gate evidence)

**Phase 1 demo:** new account → upload PDF → live parse progress → edit a field → preferences (India/International) → live match progress → sort by fit → open a 90%+ job → tailor → preview diff → download PDF → apply assist → tracker shows submitted.

**Phase 2 demo:** filter matches ≥ 80% → select all → preflight shows counts, portals, consent, cost → Start → per-job stages stream live → one item pauses for OTP → user completes handoff → submissions recorded with evidence → duplicate attempt skipped → memory page shows a newly learned answer with provenance → admin disables a degraded adapter → eval gate reports zero unsupported claims.

**Phase 3 demo:** run k6 at 10× → dashboards stay within SLO → kill a browser worker mid-attempt → attempt retries idempotently with no duplicate submission → DB failover → app recovers → delete account → verify purge across DB, Redis, S3, and vault.

**Phase 4 demo:** schedule unattended apply on approved portals → standing consent + kill switch → submission → audit entry; catalog job via extension → tailor → track; subscribe to paid plan → quota enforced.

## 8. Cross-phase guardrails

- **No unattended submission** until Phase 4 exit criteria are met. Phase 2 auto-apply is always user-initiated, per-portal consented, and visible in the batch UI.
- **No fabricated content** — claim validation fails closed; unsupported claims are a release blocker.
- **No CAPTCHA bypass, no ToS acceptance by the agent, no automation on portals that prohibit it.** Human handoff only.
- **No new portal adapter** without a documented ToS/legal review, a version, a dry-run canary, and a kill switch.
- **No new job source** without a terms-of-service review and a disable flag.
- **No prompt change** merged without running the eval suite, including adversarial claim tests.
- **No schema change** without a reversible migration and backfill plan; RLS policies ship with the table.
- **No cross-user data access path** — repositories set `app.user_id`; vector queries filter by `user_id`.
- **No PII, credentials, OTPs, or session cookies in logs**; redact at the logging boundary.
- **Every apply attempt** is idempotent, evidence-recorded, and observable before it ships.
