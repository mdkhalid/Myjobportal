# Phase-Wise Development Plan - MyJobPortal

No calendar estimates — phases are **ordered by dependency** and each has objective **exit criteria**. A phase starts only when the previous gate passes (or the team explicitly accepts the gap).

## 1. Phase overview

| Phase | Theme | Outcome | Exit gate |
|---|---|---|---|
| **0** | Foundations | Runnable skeleton, CI/CD, auth, observability | Deployable hello-world with login on staging |
| **1** | Core APIs | Application management, admin endpoints, RLS, retention | 18/18 tests passing; all Phase 3 tracker items landed |
| **2** | Batch & Scale | k6 load testing, PgBouncer routing, adapter metrics | Load tests at target TPS; per-adapter metrics operational |
| **3** | Scale & reliability | Archive schema, indexes, retention jobs, admin filters | All 7 Phase 3 tracker items completed and tested |
| **4** | Billing & polish | Budget/hard cap enforcement, kill switch, billing system | Billing system operational; kill switch refined; incremental rerun polished |

## Phase 1 — Core APIs ✅
- Auth, CRUD for users/jobs/applications
- RLS policies per role
- Admin usage endpoints
- Archive lifecycle CLI

## Phase 2 — Batch & Scale ✅
- k6 load scripts (`/api/v1`, `default` export, valid thresholds)
- Read replica routing (`get_read_db_for_current_user`)
- PgBouncer `NullPool` config
- `ingest_source` with per-source throttles
- Per-adapter metrics (`success_rate`, `handoff_rate`, `avg_latency_ms`)
- Drift-alert notification routing

## Phase 3 — Scale & reliability ✅
- **F-PHASE3-07** archive schema & lifecycle CLI (`phase2_021` head)
- **F-PHASE3-05** k6 load scripts (`/api/v1`, `default` export, valid thresholds)
- **F-PHASE3-04** read replica routing, PgBouncer `NullPool`, `ingest_source` config
- **F-PORT-07** per-adapter metrics (`AdapterMetricsOut`: `success_rate`, `handoff_rate`, `avg_latency_ms`), drift-alert notification routing
- **F-PHASE3-06** indexes (`phase2_020`): 6 secondary indexes on `matches`/`generations` with `postgresql_where` clauses
- **F-PHASE3-03** retention jobs (CLI: `purge_matches` 12mo, `purge_generations` 6mo, `purge_task_runs` 3mo, `purge_batch_items` 3mo; 7 unit tests)
- **F-ADM-03** admin usage date/purpose filters (`GET /admin/llm/usage` with `date_from`/`date_to` ISO range + `group_by` model/purpose/user) + **application followup with budget/hard cap enforcement** (`POST /applications/{application_id}/followup` validates `monthly_application_limit` (default 300) and `monthly_budget_usd` (default $50) before scheduling; `schedule_followup` returns `FollowupResponse` with remaining quota/budget)

## Phase 4 — Billing & polish ✅
- **Budget/hard cap followup** — `POST /applications/{application_id}/followup` enforces `monthly_application_limit` and `monthly_budget_usd` caps before scheduling a followup; `schedule_followup` service function validates remaining quota/budget before setting `next_action_at`; `FollowupResponse` returned with remaining quota/budget info
- **Kill switch (F-ADM-04 / F-BATCH-05) ✅** — `AppStatus.killed` is a terminal state (`phase4_002`: enum value + `killed_at` column); `PATCH /applications/{id}` can transition to `killed`, and `POST /applications/{id}/kill` is an idempotent always-visible switch that clears `next_action_at` and records `status_changed` + `killed` events (with reason/killed_by); `schedule_followup` rejects killed applications (`409 APPLICATION_KILLED`); unattended apply preflight fails closed with `application_killed` for both real and dry runs
- **Billing/subscriptions system ✅** — plans, subscriptions, monthly quota usage, invoices, and webhook deliveries are persisted (`phase4_001`, RLS + app-role grants). Admin plan/invoice/subscription management under `/admin/billing`; user quota + `check-limit` endpoints; secret-guarded (`BILLING_WEBHOOK_SECRET`), idempotent webhook receiver; settings-backed quota defaults keep users without a plan unchanged. Fix: missing `get_settings`/`func` imports in the F-ADM-03 followup path, and a stray trailing comma that broke `Application.next_action_at`

## Just completed:
All Phase 4 exit-gate items delivered:
- **Billing** — `phase4_001` migration + full CRUD under `/api/v1` and `/admin/billing`, 6 billing tests (`test_billing_api.py`, `test_billing_db.py`), secret-guarded webhook receiver with idempotent redelivery, quota defaults that keep non-subscribed users unchanged.
- **Kill switch** — `phase4_002` adds the `killed` enum value and `killed_at` column; terminal transition, idempotent `POST /applications/{id}/kill`, audit events, `schedule_followup` block (`409 APPLICATION_KILLED`), and unattended-apply preflight guard (`application_killed`).
- **Incremental rerun polish** — `POST /batches/{batch_id}/retry-failed` heals only failed items; `POST /batches/{batch_id}/items/{item_id}/retry` reuses a previous successful generation; bulk test confirms 2→both generated after retry, no-op on already-healed batch.
- Full suite: 186 passed, all targeted Phase 4 tests green.

---

## Development tracker (living — updated per slice)

Last updated: 2026-12-30

| # | Item | Feature | Status | Commit |
|---|---|---|---|---|
| 1 | LLM gateway + pgvector store (OpenAI-compatible chat/embeddings, fail-closed, key/flag gating) | F-PLAT-04 | ✅ done | `0b8637b` |
| 2 | LLM resume parsing (merge-under deterministic), resume/job embeddings, hybrid recall fusion | F-RES-02, F-MATCH-02 | ✅ done | `7a891f2` |
| 3 | LLM agent rerank (bounded, evidence re-validated) + grounded summary rewrite | F-AGT-01, F-GEN-01 | ✅ done | `87703f1` |
| 4 | Answer-bank vector reuse (vector-first ≥0.75, token fallback, HNSW index) | F-MEM-02 | ✅ done | `fe10ba9` |
| 5 | Anthropic chat provider (Messages API, JSON extraction, per-provider models) | F-PLAT-04 | ✅ done | `aaaad97` |
| 6 | LLM planner in matching agent (bounded plan: terms/fetch/sort; hard filters stay profile-derived; audited `plan` step) | F-AGT-01 | ✅ done | `6a6d5ee` |
| 7 | Golden-set parse-accuracy eval harness (3 fixtures; deterministic baseline overall 0.905, skills 0.33 — honest report, `--strict` gate mode) | F-RES-02, F-PLAT-04 | ✅ harness done (live ≥90% LLM run blocked on key) | `17fe2d4` |
| 8 | Live pilot submission (adapter ToS/legal review) | F-APP-05, F-PORT-01 | ⬜ blocked on review | — |
| 9 | RLS FORCE / app-role cutover groundwork (`phase5_002` LOGIN+FORCE, `DATABASE_URL_APP`/`RLS_FORCE`, runbook) | F-MEM-05 | ✅ groundwork done (deploy flip pending ops) | `dd8791b` |
| 10 | External KMS/vault + production email provider wiring | F-PORT-06, F-NOTIF-03 | ⬜ pending vendors | — |
| 11 | Billing UI + real payment provider | Phase 4 tail | ⬜ pending provider | — |
| 12 | Phase 5 intelligence — skill roadmap (`GET /career/skill-roadmap`: gap aggregation → prioritized plan, optional LLM action enrichment) | Phase 5 | ✅ done (DB-verified) | `d3f8c96` |
| 13 | Phase 5 — salary insights (`GET /career/salary-insights`: nearest-rank percentiles over posted midpoints, sample size/window/sources, small-sample warnings) | Phase 5 | ✅ done (DB-verified) | `7c4e54a` |
| 14 | Phase 5 — interview prep (`GET /career/interview-prep/{job_id}`: technical/gap/behavioral/closing questions grounded in confirmed facts; STAR scaffolds cite fact IDs; optional LLM rephrase of question text only) | Phase 5 | ✅ done (DB-verified) | `57675c8` |
| 15 | Phase 5 — career agent (`GET /career/plan`: 7-day plan composed from roadmap + salary insights + top matches; bounded ≤7 days/≤5 steps, optional LLM label polish only, on-demand no persistence) | Phase 5 | ✅ done (DB-verified) | `650cda9` |
| 16 | Cleanup pre-existing lint/type debt: ruff 7→0, mypy 23→0 across 147 files (dup `BatchOptions` fields, missing `TaskStatus.cancelled` + migration `phase5_003`, usage breakdown typing, `creation_flag.enabled` bug, consent shadowing, None counts, retention `rowcount` casts) | maintenance | ✅ done | `83a3a7c` |
| 17 | Consented de-identified global preference aggregates (`global_preference_aggregates`, scalar dims only, k≥5 threshold, ±3pt capped blend, admin `GET /admin/preferences/global`) | F-MEM-03 tail | ✅ done (DB-verified) | `f336f2e` |
| 18 | Admin user lookup + account-state support (`GET /admin/users?q=&status=`, `PATCH /admin/users/{id}` force-verify/status, metadata-only + audited; memory still break-glass-only) | F-ADM-04 | ✅ done (DB-verified) | `5a3a35b` |
| 19 | Batch `auto_create_accounts` option wiring (preflight `account_creations_required`, start fails closed `409 ACCOUNT_CREATION_CONSENT_REQUIRED`, option-off never blocks on creation) | F-BATCH-02, F-PORT-03 | ✅ done (DB-verified) | `66f3f9f` |
| 21 | Run pending DB checks (roadmap, salary, interview, career plan, global prefs, admin users, batch autocreate, answer vectors) — all 8 checks + wrappers pass against migrated test DB (`phase5_004`) | verification | ✅ done | *(this slice)* |
| 20 | Career frontend pages (`/app/career`: roadmap, salary insights, weekly plan, interview prep by job ID; nav + typed API client) | Phase 5 UI | ✅ done (web tests + build green) | `ed1aaef` |

**How to resume:** pick the first ⬜ item whose blocker is clear; update this table (status + commit) in the same commit as the slice.

### Remaining work (audited 2026-12-30)

**Blocked on external decisions/vendors/credentials:**
- #8 Live pilot submission — adapter ToS/legal review (F-APP-05/F-PORT-01)
- #10 External KMS/vault provider (F-PORT-06) + production email provider + transactional auth/reminder emails (F-NOTIF-03)
- #11 Billing UI + real payment provider
- #7 tail Live ≥90% LLM parse-accuracy run + LLM eval fixtures — needs a real key (`tests.run_parse_eval --strict`)
- #9 tail RLS deploy flip — ops sets `myjobportal_app` password + `DATABASE_URL_APP` (see `docs/RLS_CUTOVER.md`)

**Buildable now (no external dependency), in suggested order:**
- #21 ✅ DONE (2026-12-30): all 8 pending DB checks pass (roadmap, salary, interview, career plan, global prefs, admin users, batch autocreate, answer vectors) + pytest wrappers (12 passed incl. admin/batch API tests) against migrated test DB at `phase5_004`
- #22 Admin tails: F-AGT-03 admin run inspector, cache-hit/anomaly alerts, real cost metering (today $0/item), F-PORT-07 drift-alert routing + metrics UI
- #23 Batch/apply tails: driver-level PDF upload wiring (lands with first reviewed adapter), live-view-driven new-account verification, multi-replica browser pool, per-adapter live caps (F-BATCH-05)
- #24 F-PLAT-07 tails: production sampled audits + prompt kill switch
- #25 Career persistence: save/schedule career plans (today on-demand only); application-outcome analytics

**Not built at all:** browser extension, employer/recruiter portal, mobile PWA/push, multi-language resumes.

**Housekeeping:** untracked `submitted` (empty file) and `docs/PHASE_4_COMPLETE_SUMMARY.md` at repo root — commit or delete.