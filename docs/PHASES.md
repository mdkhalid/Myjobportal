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

## Phase 4 — Billing & polish 🔄
- **Budget/hard cap followup** — `POST /applications/{application_id}/followup` enforces `monthly_application_limit` and `monthly_budget_usd` caps before scheduling a followup; `schedule_followup` service function validates remaining quota/budget before setting `next_action_at`; `FollowupResponse` returned with remaining quota/budget info
- **Kill switch (F-ADM-04 / F-BATCH-05)** — `AppStatus.killed` added to allowed transitions; `update_application` transitions an application to `killed` status, sets `killed_at` timestamp, and records an `ApplicationEvent` of type `killed`; always-visible kill switch for unattended apply (pending full re-integration)
- **Billing/subscriptions system** — in progress: plans, quotas, invoices, webhooks
  - `app/modules/billing/schemas.py` — Plan, PlanCreate, PlanUpdate, Invoice, InvoiceCreate, WebhookEvent, UserQuota models
  - `app/modules/billing/service.py` — create plan, get user quota, check application limit, record application, handle webhooks
  - `app/modules/billing/router.py` — FastAPI routes for all billing operations
- **Next buildable #1:** F-billing subscriptions system — plans, quotas, invoices, webhooks
- **Next buildable #2:** F-kill switch refinement — AppStatus.killed + kill switch logic re-integration

## Just completed:
F-ADM-03 admin usage date/purpose filters — `GET /admin/llm/usage` with `date_from`/`date_to` range and `group_by` model/purpose/user breakdowns. Application followup with budget/hard cap enforcement also completed. Billing schemas, service, and router created.

---