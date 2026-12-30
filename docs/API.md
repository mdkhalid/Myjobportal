# API Specification — MyJobPortal v1

Base URL: `/api/v1` · Content type: `application/json` (except uploads/SSE) · Auth: `Authorization: Bearer <access_token>`

> **Implementation status (updated 2026-12-30):** Phases 0–1 and the Phase 2 backend slices below are implemented. This document remains the target contract; where the implementation intentionally differs, the deviation is called out here and at the endpoint:
>
> | Area | Implemented shape | Deferred / differs from target |
> |---|---|---|
> | Matching agent | `POST /agent/match-runs` (201, synchronous deterministic run; halts `awaiting_user` with clarification requests instead of guessing; optional bounded **LLM planner** — terms/fetch_limit/sort only, hard filters always profile-derived, audited `plan` step with planner provenance — and **LLM rerank** of top-10 candidates — 70/30 deterministic/LLM blend, re-validated by the evidence validator, recorded as an `llm_rerank` audit step, both gated by `FEATURE_LLM_AGENT` + configured key), `GET /agent/match-runs[/{id}]` (audit steps), `GET /agent/clarifications?status=`, `POST /agent/clarifications/{id}/answer`, `GET /matches/skill-gaps`; **hybrid recall** in `POST /matches/run`: pgvector top-N (`HYBRID_RECALL_LIMIT`) unioned into deterministic scoring with convex vector fusion (`HYBRID_VECTOR_WEIGHT`, annotated in rationale as `vector_similarity`/`vector_adjustment`), skipped when embeddings are unavailable | Free-form LLM tool-choice deferred by design (bounded plan surface instead); hybrid recall only covers jobs/resumes with stored embeddings (backfilled at ingest/parse) |
> | LLM gateway & embeddings | `app/integrations/llm` (OpenAI-compatible chat JSON mode + embeddings over httpx; primary/fallback provider selection, fail-closed `LLMUnavailableError`, per-consumer `FEATURE_LLM_*` kill switches over the keys-set default), `app/integrations/vector` (`VectorStore` pgvector impl with per-user SQL scoping; resumes embed at parse, jobs backfill at ingest, answers embed at write with HNSW index `phase5_001` and vector-first reuse ≥0.75 before token fallback). LLM resume parsing (`FEATURE_LLM_PARSE`) merges structured extraction *under* the deterministic parse; generation may rewrite headline/summary only, still fail-closed validated | Anthropic chat landed (`aaaad97`, Messages API + JSON extraction; embeddings stay OpenAI-routed); no prompt/response caching or token-cost accounting beyond generation records |
> | Batches | `POST /batches` (201 draft + `preflight` with portals/consent lists + quota readout + embedded `items`; `402 QUOTA_EXCEEDED` when remaining quota cannot cover accepted items), `GET /batches[/{id}]`, `POST /{id}/start|resume` (200, runs inline), `pause` (draft/queued only), `cancel`, `POST /{id}/items/{item_id}/retry`, `GET /{id}/stream` (snapshot + `batch.*` events) | No `GET /{id}/items` (items are embedded); apply stages after `generated` not executed (no browser worker); execution is inline, not `202` background; estimated cost $0/item (deterministic local generation) |
> | Apply & handoff | `POST /agent/apply/attempts` `{batch_id, item_id, dry_run}`, `GET /agent/apply/attempts/{id}`, `POST /batches/{id}/handoff/{item_id}` `{answers, consent_to_reuse_answers}`; browser evidence `{browser: {outcome, blocker, confirmation_hash, final_url, steps, screenshot_key}}` | Streaming live view not wired (handoff is API answers + `awaiting_user`); sensitive values are refused (`422`) instead of forwarded. Real runs need the browser worker configured (`FEATURE_BROWSER_WORKER` + optional `browser` extra), a ToS-**reviewed** adapter, and `auto_apply` consent — otherwise they park at `awaiting_user` (`browser_worker_not_configured`) or fail the checklist (`adapter_tos_not_reviewed`). Only explicit confirmations count as `submitted` |
> | Portals & consent | `GET /portals` (bare list; `id`, nested `account.status`, `account_creation_enabled`, `account_creation_consent`), `POST /portals/{id}/connect` (202, `live_view_url: null`; `mode=create` gated by capability + `account_creation` flag (DB override → `FEATURE_ACCOUNT_CREATION` → off) + both `portal_account` and per-portal `auto_create_accounts` consent, parks `pending_verification` with `verification_required`/`handoff_reason`; credential/OTP fields rejected `422`), `GET /portals/accounts` (incl. `session_expires_at`), `DELETE /portals/{id}` (purges vault blobs + denies both consents), `POST/GET /consents`, admin `GET/PATCH /admin/portals` + `POST /admin/portals/{id}/canary` (offline fixture dry-run; exposes `tos_review_status` + persisted `canary`); envelope vault + TTL/revoke/purge hooks (F-PORT-06) | Live view wired single-node for apply attempts; live-view-driven email/OTP verification for new accounts remains deferred (user completes verification portal-side; agent never accepts terms); **batch `auto_create_accounts` wiring landed** (preflight `account_creations_required` + fail-closed start guard, `66f3f9f`); admin paths are `/admin/portals`, not `/admin/adapters`; canary is fixture-only (no live portal access), external drift alerts/per-adapter metrics UI deferred; external KMS/vault providers deferred (local_dev Playwright storage_state consumption landed, fixture-tested) |
> | Memory | Facts/answers CRUD + confirm + forget + provenance + `POST /memory/facts/sync`; answers embed at write with vector-first reuse (≥0.75, token fallback); preference learning (`GET /memory/preferences`, `POST /memory/preferences/toggle`, `DELETE /memory/preferences`) feeding a capped ±15pt adjustment in matching/agent scores; **consented global aggregates** (`GET /admin/preferences/global`, k≥5, scalar dims, ±3pt blend); async export `POST /memory/export` (202) + `GET /memory/export/{task_id}` status + owner-only ZIP download (7-day expiry, inline execution per house pattern) | Expired-export object cleanup runs opportunistically + hourly sweep (landed) |
> | Usage & quotas | `GET /usage/me` (period `totals`, `quotas` map of used/limit/remaining/percent/warning/exceeded/reset_at, 14-day `daily`, `notes`); admin `GET /admin/llm/usage` (totals, budget, by_model, by_purpose, top_users, overrides), `POST /admin/users/{id}/quota` `{overrides}`, `DELETE /admin/users/{id}/quota`; new generations/applications over the monthly quota and new batches over the daily cap return `402 QUOTA_EXCEEDED` | Deterministic local cost is $0/null tokens; browser spend and per-adapter live submission caps are unmetered; cache-hit rate and anomaly alerts are deferred; admin-wide reads use the owner connection (RLS FORCE/app-role switch pending) |
> | Billing (Phase 4) | `GET /billing/plans[/{id}]`, `GET /billing/me/quota`, `POST /billing/me/check-limit`, `POST /billing/me/applications`, `GET /billing/me/invoices[/{id}]`; admin `POST/PUT /admin/billing/plans[/{id}]`, `GET/POST /admin/billing/users/{id}/subscription`, `GET /admin/billing/users/{id}/quota`, `GET/POST /admin/billing/invoices`, `PATCH /admin/billing/invoices/{id}`; `POST /billing/webhooks` with `X-Billing-Secret` | Plan quota `0` = unlimited; no subscription falls back to settings quotas. Provider billing portal/upgrade UI and real payment integration remain external; webhook fails closed (`503`) when `BILLING_WEBHOOK_SECRET` is unset |
> | Admin audit & break-glass | `GET /admin/consents` (history filters), `GET /admin/audit-logs`, `GET /admin/agent/runs[/{id}]`, `GET /admin/batches[/{id}]`, `GET/POST/PATCH/DELETE /admin/sources` (config CRUD + metrics), `POST/GET /admin/break-glass` + revoke, `GET /admin/users/{id}/memory` (break-glass gated, audited); **user lookup landed**: `GET /admin/users?q=&status=` (metadata-only) + `PATCH /admin/users/{id}` (force-verify/status, audited); AdminPage console sections | Audit rows are actor-scoped under RLS (cross-admin visibility needs the privileged route at app-role cutover) |
>
> New error codes in use: `AGENT_JOB_NOT_RETRIEVED`, `AGENT_STEP_BUDGET`, `PORTAL_NOT_ALLOWLISTED`, `CONSENT_REQUIRED`, `ADAPTER_DISABLED`, `ACCOUNT_CREATION_UNSUPPORTED`, `ACCOUNT_CREATION_DISABLED`, `ACCOUNT_CREATION_CONSENT_REQUIRED`, `ACCOUNT_ALREADY_ACTIVE`, `BATCH_BUDGET_EXCEEDED`, `QUOTA_EXCEEDED` (402), `EXPORT_NOT_READY` (409), `EXPORT_EXPIRED` (410), `BREAK_GLASS_REQUIRED`/`BREAK_GLASS_EXPIRED`/`BREAK_GLASS_REVOKED` (403), `SOURCE_EXISTS` (409).

## 1. Conventions

- **IDs** are UUID strings. Timestamps are ISO-8601 UTC.
- **Pagination**: cursor-based.
  - Request: `?limit=20&cursor=<opaque>`
  - Response: `{"items": [...], "next_cursor": "...", "has_more": true}`
  - `limit` default 20, max 100.
- **Async operations** return `202` with `{ "task_id": "...", "resource_id": "...", "status": "queued" }`.
- **Idempotency**: mutating endpoints accept `Idempotency-Key` header (UUID). Replays within 24h return the original result.
- **Errors**: `{"error": {"code": "...", "message": "...", "details": {}, "request_id": "..."}}`
- **Rate limits**: response headers `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`; `429` includes `Retry-After`.
- **Versioning**: URL-based (`/v1`). Breaking changes → `/v2`; additive fields are non-breaking.

### 1.1 Status codes

| Code | Meaning |
|---|---|
| 200 | OK |
| 201 | Created |
| 202 | Accepted (async task) |
| 204 | No content |
| 400 | Malformed request |
| 401 | Missing/invalid token |
| 402 | Quota exceeded / payment required |
| 403 | Forbidden (ownership/role) |
| 404 | Not found (also used to hide other users' resources) |
| 409 | Conflict / invalid state transition |
| 413 | Payload too large |
| 422 | Validation error |
| 429 | Rate limited |
| 503 | Dependency unavailable |

### 1.2 Error codes

`VALIDATION_ERROR`, `UNAUTHORIZED`, `TOKEN_EXPIRED`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `INVALID_STATE`, `RATE_LIMITED`, `QUOTA_EXCEEDED`, `UNSUPPORTED_FILE`, `FILE_TOO_LARGE`, `TASK_FAILED`, `UPSTREAM_UNAVAILABLE`, `OUT_OF_SCOPE`.

## 2. Auth

### POST `/auth/signup`
```json
{ "email": "a@b.com", "password": "min10chars", "full_name": "Priya S" }
```
`201` → `{ "user": {...}, "access_token": "...", "refresh_token": "...", "expires_in": 900 }`
Errors: `409` email exists; `422` weak password. Sends verification email.

### POST `/auth/login`
```json
{ "email": "a@b.com", "password": "..." }
```
`200` → token pair (same shape). `401` generic "invalid credentials".

### POST `/auth/refresh`
```json
{ "refresh_token": "..." }
```
`200` → new token pair (old refresh revoked). `401` if revoked/expired/reused (reuse revokes family).

### POST `/auth/logout`
Body: `{ "refresh_token": "..." }` → `204`.

### POST `/auth/verify-email`
`{ "token": "..." }` → `204`.

### POST `/auth/password/forgot`
`{ "email": "..." }` → `202` always (no account enumeration).

### POST `/auth/password/reset`
`{ "token": "...", "new_password": "..." }` → `204`.

## 3. Users & profile

### GET `/users/me`
```json
{
  "id": "...", "email": "...", "full_name": "...", "role": "user",
  "email_verified": true, "created_at": "...",
  "profile": {
    "headline": "Backend Engineer", "summary": "...", "location": "Berlin, DE",
    "years_experience": 6.0,
    "desired_titles": ["Backend Engineer"],
    "desired_locations": ["Berlin", "Remote"],
    "remote_pref": "remote", "min_salary": 80000, "salary_currency": "EUR",
    "employment_types": ["full_time"], "skills": [{"name": "Python", "level": "expert"}],
    "links": {"linkedin": "..."}, "excluded_companies": [], "preferences": {}
  }
}
```

### PATCH `/users/me`
Partial update of `full_name`; profile fields go to `/users/me/profile`.

### PATCH `/users/me/profile`
Accepts any subset of profile fields. `200` → full profile. Triggers debounced rematch.

### GET `/users/me/export` → `202 { task_id }`
Produces a ZIP (profile, resumes, applications, events) → notification + signed URL when ready.

### DELETE `/users/me`
`202` → soft-delete now, hard purge after retention window. Requires `{ "confirm": "DELETE" }`.

## 4. Resumes

### POST `/resumes`
`multipart/form-data`: `file` (PDF/DOCX, ≤10 MB), optional `title`.
`202`:
```json
{ "resume_id": "...", "task_id": "...", "status": "queued" }
```

### GET `/resumes?kind=master|tailored&limit=20&cursor=`
List with `{id, title, kind, parse_status, version, created_at}`.

### GET `/resumes/{id}`
```json
{
  "id": "...", "kind": "master", "title": "Priya_CV.pdf",
  "parse_status": "parsed", "parsed": { "...ParsedResume..." },
  "confidence": {"overall": 0.93}, "version": 3, "created_at": "..."
}
```

### PATCH `/resumes/{id}`
User corrections to structured content (partial merge into `parsed_json`). `200` → resume. Re-embeds and rematches.

### DELETE `/resumes/{id}` → `204` (blocks deleting the only master while active applications reference it; returns `409`).

### GET `/resumes/{id}/download` → `{ "url": "...", "expires_in": 900 }`

## 5. Jobs

### GET `/jobs`
Query params:
`q`, `region` (`india|international|remote_global|both`), `location`, `country`, `remote_type`, `employment_type`, `seniority`, `salary_min`, `salary_currency`, `posted_within_days`, `skills` (repeatable), `visa_sponsorship` (boolean), `work_authorization`, `language`, `sort=relevance|recent|salary`, `limit`, `cursor`.

`200`:
```json
{
  "items": [{
    "id": "...", "title": "Senior Backend Engineer",
    "company": {"id": "...", "name": "Acme", "logo_url": "..."},
    "location": "Berlin, DE", "remote_type": "hybrid",
    "employment_type": "full_time", "seniority": "senior",
    "salary": {"min": 80000, "max": 100000, "currency": "EUR", "period": "year"},
    "posted_at": "...", "tags": ["python", "fastapi"], "is_saved": false
  }],
  "next_cursor": "...", "has_more": true
}
```

### GET `/jobs/{id}`
Job detail incl. sanitized `description_html`, `apply_url`, `source`, `first_seen_at`, and (if a match exists) `match` summary.

### Saved searches (implemented 2026-12-14)
- `POST /searches/saved` `{name, filters: {q, region, country, remote_type, employment_type, seniority, salary_min, posted_within_days}, min_score, alerts_enabled}` → `201`. Unknown/invalid filters → `422`.
- `GET /searches/saved` · `PATCH /searches/saved/{id}` · `DELETE /searches/saved/{id}` → cross-user `404`.
- `POST /searches/saved/{id}/evaluate` → `{saved_search_id, candidates, alerted, job_ids, last_run_at}`: matches ≥ `min_score` satisfying filters (dismissed excluded) alert once per job (deduped); disabled alerts preview with `alerted: 0` and consume nothing. Notifications: type `saved_search.match`.
- `POST /searches/saved/evaluate-all` → caller-scoped totals `{searches_evaluated, candidates, alerted}`. The ARQ worker also evaluates all enabled searches every 30 minutes.

### POST `/jobs/{id}/save` → `204`
### DELETE `/jobs/{id}/save` → `204`
### POST `/jobs/{id}/dismiss` → `204`
### GET `/jobs/saved` → paginated saved jobs

## 6. Matches

### GET `/matches`
Params: `min_score` (0–100), `status`, `sort=score|recent`, `limit`, `cursor`.

```json
{
  "items": [{
    "id": "...", "score": 92.4,
    "score_breakdown": {
      "semantic": 95, "skills": 88, "experience": 100,
      "location": 100, "seniority": 100, "recency": 90, "llm": 94
    },
    "job": { "...JobCard..." },
    "missing_skills": ["kafka"],
    "rationale": {
      "summary": "Strong backend fit; 8/9 required skills.",
      "strengths": ["Python", "FastAPI", "Postgres"],
      "concerns": ["No Kafka experience"]
    },
    "status": "new", "created_at": "..."
  }],
  "next_cursor": "...", "has_more": true
}
```

### GET `/matches/{id}` → full detail with job + breakdown + rationale.

### POST `/matches/run`
Body: `{ "resume_id": "...", "filters": {...}? }` → `202 { task_id }`. Debounced: returns existing running task if one exists.

### POST `/matches/{id}/feedback`
Body: `{ "action": "viewed|saved|dismissed|applied", "reason": "optional" }` → `204`.
Recorded as a preference-learning signal (see §11) when learning is enabled; the next match run applies the learned adjustment.

### Agent matching runs & clarifications (F-AGT-04)
`POST /agent/match-runs` runs the bounded deterministic matching agent. When required context facts are missing (`preference.remote_pref`, `contact.country`, `preference.years_experience`) or a parsed resume fact conflicts with a confirmed fact, the agent records an `ask_user` step, sets `run.status = "awaiting_user"`, and persists bounded clarification requests (max 5 per run) instead of guessing. No matches are saved while clarifications are pending. Rerunning the agent reuses pending requests and halts again; once all pending requests are answered, the next run proceeds to scoring and `save_matches`.

- `GET /agent/clarifications?status=pending|answered|superseded&limit=50` → owned requests:
```json
{
  "id": "...", "kind": "missing_fact | conflicting_fact", "fact_key": "preference.remote_pref",
  "question": "What is your work-location preference?",
  "context": {"fact_kind": "preference", "reason": "missing_required_fact", "input": "choice",
              "options": [{"value": "remote", "label": "Remote"}], "profile_field": "remote_pref"},
  "status": "pending", "answer": null, "answered_at": null, "run_id": "...",
  "created_at": "...", "updated_at": "..."
}
```
Conflicting facts add `resume_value` / `confirmed_value` to `context` and offer both values as options. A pending row whose condition was resolved another way is marked `superseded` on the next agent run; pending requests are deduped per `(user_id, fact_key)`.
- `POST /agent/clarifications/{id}/answer` body `{ "answer": <value> }` → `200` answered row. The answer must match an offered option when options exist and is validated for profile-backed keys (`422 VALIDATION_ERROR`); it becomes a confirmed `user_edit` fact and mirrors the profile for `contact.country`, `contact.location`, `preference.remote_pref`, and `preference.years_experience`. `409 INVALID_STATE` if the request is not pending; `404` for another user's request.

## 7. Generations (tailored resume / cover letter)

### POST `/generations`
```json
{ "job_id": "...", "resume_id": "...", "type": "tailored_resume", "style": "classic" }
```
`202`:
```json
{ "generation_id": "...", "task_id": "...", "status": "queued" }
```
`402`/`403` if quota exhausted. `409` if a succeeded generation with identical idempotency already exists → returns that `generation_id`.

### GET `/generations/{id}`
```json
{
  "id": "...", "type": "tailored_resume", "status": "succeeded",
  "job_id": "...", "resume_id": "...",
  "result": { "...TailoredResume JSON..." },
  "validation": {"passed": true, "violations": []},
  "pdf_available": true,
  "prompt_version": "tailor-v3", "model": "...",
  "created_at": "...", "completed_at": "..."
}
```
Status values: `queued|running|succeeded|failed`; `failed` includes `error.code` and user-safe message.

### GET `/generations/{id}/download` → `{ "url": "...", "expires_in": 900 }`

### GET `/generations/{id}/diff` → `{ "sections": [{ "name": "experience", "changes": [...] }] }`

### GET `/generations?job_id=&type=&limit=&cursor=` → history/versions.

### POST `/generations/{id}/retry` → `202` (only if `failed`; new task, same idempotency key).

## 8. Applications

### POST `/applications`
```json
{ "job_id": "...", "resume_id": "...", "generation_id": "...", "method": "assisted", "notes": "" }
```
`201` → application (`status: "submitted"` when method=manual/assisted and confirmation included; `draft` otherwise). Batch-driven applications are created by the orchestrator and returned with `batch_id` / `apply_attempt_id`.

### GET `/applications?status=&limit=&cursor=`
Items include job card, resume title, status, `applied_at`, `next_action_at`.

### GET `/applications/{id}` → detail + `generation` + `job`.

### PATCH `/applications/{id}`
```json
{ "status": "interview", "note": "Phone screen scheduled", "next_action_at": "..." }
```
Validates transitions. `409 INVALID_STATE` on illegal moves. `killed` is terminal (`phase4_002`): it sets `killed_at`, clears `next_action_at`, and audits a `killed` event.

### POST `/applications/{id}/kill`
Optional body `{ "reason": "..." }` → application with `status: "killed"`, `killed_at`, and `next_action_at: null`. Idempotent (a second call adds no duplicate `killed` event). `POST /applications/{id}/followup` then returns `409 APPLICATION_KILLED`, and unattended apply preflight fails closed with `application_killed`.

### GET `/applications/{id}/events` → timeline (append-only):
```json
{ "items": [{ "id": 12, "type": "status_changed", "payload": {"from":"submitted","to":"interview"}, "created_at": "..." }] }
```

### POST `/applications/{id}/followup`
`{ "next_action_at": "2026-01-05T09:00:00Z" }` → `204`.

## 9. Batches (one-click apply)

### POST `/batches`
Creates a **draft** batch and returns the preflight summary. Nothing is generated or submitted until `start`.

Selected jobs:
```json
{
  "resume_id": "...",
  "selection": { "mode": "selected", "job_ids": ["...", "..."] },
  "options": { "style": "classic", "cover_letter": true, "auto_create_accounts": false }
}
```
Select all (resolved server-side against current matches):
```json
{
  "resume_id": "...",
  "selection": {
    "mode": "all",
    "filters": { "min_score": 80, "region": "both", "remote_type": ["remote", "hybrid"] },
    "limit": 25
  },
  "options": { "style": "classic", "cover_letter": true, "auto_create_accounts": false }
}
```
`201`:
```json
{
  "id": "...", "status": "draft", "total": 18,
  "excluded": { "expired": 2, "already_applied": 3, "dismissed": 1, "over_limit": 0 },
  "portals": ["greenhouse.io", "lever.co"],
  "consents_required": ["lever.co"],
  "estimated_cost_usd": 0.42
}
```
`409` if no eligible jobs remain; `402` if quota is insufficient.

> **Implemented preflight shape:** `preflight` is `{accepted, exclusions, total_requested, estimated_cost_usd, portals, consents_required, quota}`. `portals` is the sorted unique normalized domains of accepted jobs' `apply_url`s; `consents_required` is the subset whose active allowlisted portal adapter is missing either `portal_account` or `auto_apply` consent for this user (`has_consent` latest-per-scope), stored on the batch snapshot and reconstructed on GET (`[]` when absent). `quota` is `{quotas: {monthly_generation_limit, monthly_application_limit, daily_batch_limit: QuotaMetric}, accepted, sufficient, shortfalls: {metric: missing}}` using the same `QuotaMetric` shape as `GET /usage/me` (a snapshot taken at create time and stored with the batch; `null` for batches created before this field existed). When `shortfalls` is non-empty, creation fails with `402 QUOTA_EXCEEDED` and `details: {metric, limit, used, remaining, reset_at, accepted, shortfalls, upgrade}` instead of creating a doomed batch. Remaining capacity is compared against `accepted` (generations/applications) and `1` for the daily batch slot.

### POST `/batches/{id}/start`
Body: `{ "confirm": true }`. Requires recorded consent for every portal where an account will be created or automation will run. `202` → starts execution. Starting is the user's authorizing action.

### GET `/batches/{id}`
```json
{
  "id": "...", "status": "running",
  "counts": { "total": 18, "queued": 4, "running": 2, "succeeded": 9, "failed": 1, "skipped": 1, "awaiting_user": 1 },
  "estimated_cost_usd": 0.42, "actual_cost_usd": 0.21,
  "created_at": "...", "started_at": "...", "finished_at": null
}
```

### GET `/batches/{id}/items?stage=&limit=&cursor=`
```json
{
  "items": [{
    "id": "...", "job": { "id": "...", "title": "...", "company": { "name": "..." } },
    "stage": "awaiting_user", "message": "Waiting for the verification code",
    "attempts": 1, "error": null,
    "generation_id": "...", "application_id": null,
    "updated_at": "..."
  }],
  "next_cursor": "...", "has_more": false
}
```
Stages: `queued | generating_resume | validating | rendering | preparing | authenticating | filling | awaiting_user | submitting | submitted | failed | skipped | cancelled`.

### POST `/batches/{id}/pause` / `resume` / `cancel`
`202` → batch. Pause stops scheduling new items; cancel aborts queued items and safely stops in-flight ones.

### POST `/batches/{id}/items/{item_id}/retry`
`202` → item (only `failed` items; idempotent per attempt).

### POST `/batches/{id}/items/{item_id}/handoff`
Completes a human handoff. Values are forwarded to the browser worker and **never stored or logged**.
```json
{ "type": "otp", "value": "123456" }
```
```json
{ "type": "tos_accepted" }
```
```json
{ "type": "answer", "question_key": "...", "answer": "..." }
```
`202`; `409` if the item is not `awaiting_user`; `410` if the handoff expired.

### GET `/batches/{id}/stream` (SSE)
```
event: batch.item_progress
data: {"batch_id":"...","item_id":"...","job_id":"...","stage":"generating_resume","message":"Generating resume"}

event: batch.handoff_required
data: {"batch_id":"...","item_id":"...","reason":"otp","handoff_url":"..."}

event: batch.progress
data: {"batch_id":"...","counts":{"total":18,"queued":4,"running":2,"succeeded":9,"failed":1,"skipped":1,"awaiting_user":1}}

event: batch.completed
data: {"batch_id":"...","counts":{...},"failed_items":["..."]}
```
SSE is preferred; poll `GET /batches/{id}` and `/items` as fallback.

## 10. Portals & consent

### GET `/portals`
```json
{
  "items": [{
    "id": "...", "domain": "ashbyhq.com", "name": "Ashby",
    "version": "1.0.0",
    "status": "active",
    "capabilities": ["apply", "create_account", "login", "guest_apply"],
    "account": { "status": "not_connected", "last_used_at": null },
    "consent_required": true,
    "account_creation_enabled": true,
    "account_creation_consent": false
  }]
}
```
`account_creation_enabled` is true only when the adapter has `create_account`, is `active`, and the `account_creation` feature flag is enabled (per-environment DB override → `FEATURE_ACCOUNT_CREATION` env setting → default off); `account_creation_consent` is the latest per-portal `auto_create_accounts` consent state.

### POST `/portals/{adapter_id}/connect`
```json
{ "mode": "create", "consent_version": "2026-01", "account_creation_consent_version": "2026-01", "login_identifier": "you@example.com" }
```
`mode`: `existing` (user has an account) or `create` (consented account creation). `create` requires all of: adapter declares `create_account`, `account_creation` feature flag enabled (DB override for active `ENV` → `FEATURE_ACCOUNT_CREATION` env setting → default off), `portal_account` consent, and per-portal `auto_create_accounts` consent (pass versions to record both atomically, or grant via `/consents` first). Failure codes: `409 ACCOUNT_CREATION_UNSUPPORTED`, `409 ACCOUNT_CREATION_DISABLED`, `409 ACCOUNT_CREATION_CONSENT_REQUIRED`, `409 CONSENT_REQUIRED`, `409 ADAPTER_DISABLED`, `409 ACCOUNT_ALREADY_ACTIVE`. Unknown/credential fields (e.g. password, OTP, CAPTCHA token, credentials) are rejected `422` and never stored. Returns `202` with `{connection_id, status, live_view_url, expires_at, verification_required, handoff_reason}`. `create` parks the account at `pending_verification` (`verification_required: true`, `handoff_reason: "email_or_otp_verification"`, `live_view_url: null`); the user completes email/OTP verification on the portal and the agent never accepts terms. Credentials are never accepted by this API; only worker-only vault hooks store encrypted session/credential refs.

### GET `/portals/accounts` → connected accounts with status (`active|needs_login|pending_verification|locked|revoked`), `has_credentials`, `session_expires_at`, and last used.
### DELETE `/portals/{adapter_id}` → `204`; revokes vault material and sessions and denies both `portal_account` and `auto_create_accounts` consent.

> **Consented account creation (F-PORT-03, migration `phase2_016`):** `auto_create_accounts` is a distinct per-portal consent scope on `consentscope`; it never substitutes for `portal_account`/`auto_apply` and is recorded with version + IP. Accounts created through the handoff remain `pending_verification` until the browser worker saves a vault-encrypted session; they can be revoked at any time, which purges vault refs and flips both consents to denied. Live-view-driven verification remains deferred; **batch-level `auto_create_accounts` wiring landed** (preflight `account_creations_required` + start guard); the feature flag defaults off.

> **Vault & session reuse (F-PORT-06):** credential/session secrets are envelope-encrypted (AES-256-GCM per-record DEK wrapped by the provider KEK) via `app/integrations/vault` (`local_dev` provider; `VAULT_PROVIDER=aws_kms|vault` fails closed until wired). Postgres stores only opaque `vault://local_dev/<id>` refs in `credential_ref`/`session_ref` plus `session_expires_at` (default TTL `PORTAL_SESSION_TTL_SECONDS=3600`). API endpoints still never accept credentials; worker-only service hooks (`save_portal_credential`, `save_portal_session`, `load_portal_credential`, `load_portal_session`) decrypt inside the worker for one owned apply attempt (scope binds user/account/adapter), expired sessions are cleared on load and by the hourly ARQ cron `purge_portal_sessions_task`, and revoke deletes both vault blobs. For real browser runs, `apply_service` loads a stored session (fail-closed on vault errors), passes Playwright `storage_state` into the guarded driver context, and re-saves refreshed storage state after the run (evidence `session_reused`/`session_saved`); fixture-tested, no live pilot.

### POST `/consents`
```json
{ "scope": "portal_account", "adapter_id": "...", "version": "2026-01" }
```
`201` → consent record `{id, scope, adapter_id, granted, version, created_at}`. Scopes: `portal_account`, `auto_apply`, `auto_create_accounts`, `memory_learning`, `data_processing`.

### GET `/consents` → current consent state per scope/portal.

## 11. Memory

### GET `/memory/facts?kind=`
Facts with provenance:
```json
{
  "items": [{
    "id": "...", "kind": "experience", "fact_key": "experience.0.company",
    "value": "Acme", "source": "resume", "confidence": 0.97,
    "confirmed_at": "...", "version": 2, "last_used_at": "..."
  }]
}
```

### POST `/memory/facts`
Proposes a fact (`confirmed_at = null`). It is **not** used in generation until confirmed.

### PATCH `/memory/facts/{id}` → updates value/source, increments version, resets confirmation.
### POST `/memory/facts/{id}/confirm` → `200`; now eligible for generation.
### DELETE `/memory/facts/{id}` → `204`; removes it and its embedding.

### GET `/memory/answers?q=`
Returns canonical answers, ranked by similarity to `q`.
### POST `/memory/answers`
```json
{ "question_text": "Are you authorized to work in the EU?", "answer": "Yes", "answer_type": "boolean", "consent_to_reuse": true }
```
### PATCH/DELETE `/memory/answers/{id}`
### GET `/memory/provenance/{entity}/{id}` → why the agent believes it (sources, confirmation, usage).
### POST `/memory/forget`
```json
{ "entity": "fact", "id": "..." }
```
`204`; removes from retrieval immediately and schedules purge.
### GET `/memory/preferences`
Preference-learning state (F-MEM-03): `{ enabled, weights: {company|skill|remote_type|seniority|employment_type|region: {key: adjustment}}, signal_count, signals: [{id, job_id, action, weight, features, created_at}], updated_at }`. Adjustments are in `[-1, 1]`; recent signals capped by `?signals_limit=` (default 20, max 100).
### POST `/memory/preferences/toggle`
```json
{ "enabled": false }
```
`200` → preferences state. Disabling stops signal recording and stops applying stored weights (history kept) and records a `memory_learning` consent with `granted=enabled`. A denied `memory_learning` consent recorded via `POST /consents` also blocks learning.
### DELETE `/memory/preferences` → `204`
Forgets all preference signals and learned weights for the user (toggle state kept).

### POST `/memory/export` → `202 { task_id, status }`; ZIP includes facts, answers, consents.
> Implemented (async ZIP, F-MEM-04 leftover): creates an `export_memory` `task_runs` row and executes it inline (house pattern; ARQ worker function `export_memory_task` registered for worker deployments). `GET /memory/export/{task_id}` (owner-scoped, cross-user `404`) returns `{ task_id, status, download_url, expires_at, counts, error, created_at, started_at, finished_at }`; `download_url` is set only when `succeeded` and unexpired. `GET /memory/export/{task_id}/download` (owner-only) streams the ZIP (`application/zip`, `Cache-Control: no-store`): `409 EXPORT_NOT_READY` before success, `410 EXPORT_EXPIRED` after `memory_export_retention_days` (default 7; `<= 0` disables expiry). ZIP entries: `manifest.json`, `facts.json`, `answers.json`, `consents.json` (IP omitted), `preferences.json`, `events.json`, `README.txt`; row caps follow the prior synchronous export. Completion records an `export.created`/`export.failed` memory event and publishes `memory.export_ready`/`memory.export_failed`. The synchronous JSON `GET /memory/export` download is removed. Fact/answer `DELETE`/`POST /memory/forget` removes the record (for facts, the whole version chain) immediately.

## 12. Notifications & progress

### GET `/notifications?unread_only=true&limit=20&cursor=`
```json
{ "items": [{ "id": "...", "type": "generation.succeeded", "title": "...", "body": "...", "payload": {...}, "read_at": null, "created_at": "..." }], "next_cursor": null, "has_more": false }
```

### POST `/notifications/read`
`{ "ids": ["..."] }` → `204`. Empty `ids` = mark all.

### GET `/notifications/preferences` / PUT same
Per-type channel toggles + quiet hours + digest (F-NOTIF-04/03).
```json
{
  "channels": { "saved_search.match": { "in_app": true, "email": false }, "generation.completed": { "in_app": true, "email": true } },
  "digest_frequency": "off|daily|weekly",
  "quiet_hours_enabled": false,
  "quiet_hours_start": 22,
  "quiet_hours_end": 8,
  "quiet_hours_timezone": "UTC",
  "email_unsubscribed": false
}
```
`PUT` accepts a partial body (merged per type; security types cannot be disabled). Quiet hours suppress real-time SSE push (in-app rows still persisted). Digest frequency controls saved-search match digests (dev SMTP/Mailpit); generation-ready email is sent immediately when that channel is enabled.

### GET `/notifications/unsubscribe?token=...` (public)
Signed unsubscribe link for non-security emails; sets `email_unsubscribed=true`.

### GET `/notifications/stream` (SSE)
Headers: `Accept: text/event-stream`. Optional `Last-Event-ID` for replay.

```
event: task.progress
id: 1734-1
data: {"task_id":"...","correlation_id":"...","stage":"scoring","percent":45}

event: matches.ready
id: 1734-2
data: {"run_id":"...","count":37,"top_score":94}

event: generation.succeeded
id: 1734-3
data: {"generation_id":"...","job_id":"...","pdf_available":true}

event: batch.item_progress
id: 1734-4
data: {"batch_id":"...","item_id":"...","stage":"filling","message":"Filling application"}

event: batch.handoff_required
id: 1734-5
data: {"batch_id":"...","item_id":"...","reason":"otp","handoff_url":"..."}

event: batch.completed
id: 1734-6
data: {"batch_id":"...","counts":{...}}
```
Heartbeat comment every 20s. Auth via bearer header (EventSource polyfill) or a short-lived signed stream token (`GET /notifications/stream-token`).

### GET `/tasks/{task_id}`
Polling fallback:
```json
{ "id": "...", "name": "run_matching_agent", "status": "running", "progress": 45, "stage": "scoring", "error": null }
```

## 13. Admin (role=admin)

| Method | Path | Purpose |
|---|---|---|
| GET | `/admin/sources` / `/{id}` | list/detail with health + per-source metrics (**implemented**: `config`, `health` = `ok|error|disabled|never_synced`, last sync/error, total/active/expired/archived job counts, `jobs_last_24h`, `jobs_last_7d`) |
| POST | `/admin/sources` | create source (**implemented**: 201; `{name, type, enabled?, config?}`; name normalized lowercase slug, type ∈ `api|rss|ats|manual`, duplicate `409 SOURCE_EXISTS`, audited `source.created`) |
| PATCH | `/admin/sources/{id}` | update source (**implemented**: `name`/`type`/`enabled`/`config`; duplicate name `409`; audited `source.updated`) |
| DELETE | `/admin/sources/{id}` | delete source (**implemented**: 204; jobs survive with `source_id = null`; audited `source.deleted`) |
| POST | `/admin/sources/{id}/sync` | trigger ingest (**implemented**: wraps existing adapter ingest, records `source.synced`/`source.sync_failed` audit + last_error; 409 when disabled) |
| GET | `/admin/feedback/summary?limit=` | match-feedback aggregates (**implemented**: action totals, top saved/dismissed/applied companies, recent signal feed with user/job ids + weight + timestamp, admin-only; `limit` 1-50 default 10 bounds every list) |
| GET | `/admin/tasks` / `/admin/tasks/{id}` | task monitor + detail (**implemented**: `status`/`task_name`/`user_id` filters, admin-only) |
| POST | `/admin/tasks/{id}/replay` | replay failed/dead task (**implemented**: allowlisted idempotent `parse_resume` handler, 409 state/type guards, `payload.replays` audit; unsupported types `REPLAY_UNSUPPORTED`) |
| GET | `/admin/llm/usage` | cost/tokens dashboard (**implemented**: totals, by model/purpose, top users, budget, overrides; `from/to/group_by` filters not yet supported) |
| GET | `/admin/portals` / PATCH `/admin/portals/{id}` | adapter health/allowlist, enable/disable, version, `tos_review_status`, persisted `canary` (**implemented**; `/admin/adapters` is the target name) |
| POST | `/admin/portals/{id}/canary` | offline fixture canary/drift dry-run (**implemented**: admin-only, replays bundled fixtures through `execute_apply(submit=False)` with allowlist guard; returns updated adapter with `canary.{status,ran_at,fixture_version,adapter_version,failure_reasons,checks}`; drift auto-marks active adapters `degraded`, audits `adapter.canary_passed/drift_detected/unsupported`; no live portal access) |
| GET | `/admin/batches?status=&user_id=` / `/{id}` | batch monitor + per-item outcomes (**implemented**: counts, item stages/messages/errors; admin-only) |
| GET | `/admin/consents?user_id=&scope=&adapter_id=&granted=` | consent audit (**implemented**: full history newest-first with user email, version, timestamp; invalid scope `422`) |
| GET | `/admin/audit-logs?actor_id=&action=&entity=&entity_id=` | audit trail (**implemented**, migration `phase2_012`) |
| GET | `/admin/agent/runs?user_id=&status=&kind=` / `/{id}` | agent inspection (**implemented**: hashes/counts/cost only, no payloads or secrets) |
| POST/GET | `/admin/break-glass`, `POST /admin/break-glass/{id}/revoke` | break-glass grants (**implemented**: reason ≥10 chars, TTL 60m default/1440m max via `break_glass_ttl_minutes`/`break_glass_max_ttl_minutes`) |
| GET | `/admin/users/{id}/memory` | break-glass memory read (**implemented**: requires `X-Break-Glass-Grant` for same admin+user; `403 BREAK_GLASS_REQUIRED/EXPIRED/REVOKED`; every access audited) |
| GET | `/admin/users?q=` | lookup |
| POST | `/admin/users/{id}/quota` | per-user quota override (**implemented**: POST upserts `{overrides}`, DELETE clears; admin UI in `/app/admin`; both audited) |
| GET | `/admin/flags?environment=` | list feature flags (**implemented**, migration `phase2_017`: DB override → env setting → static default for the requested/active environment; returns `key/environment/enabled/source(db\|env)/default_enabled/description/updated_by/updated_at`; admin-only, invalid environment `422 VALIDATION_ERROR`) |
| PATCH | `/admin/flags/{key}` | update one feature flag (**implemented**: body `{enabled, environment?}`, extra fields rejected `422`; unknown key `404 FLAG_NOT_FOUND`; stores the DB override and appends `feature_flag.updated` audit in the same transaction; response is the updated flag readout) |

Source `config` is validated (unknown keys rejected `422`): `rate_limit_per_minute` (1–600), `max_items_per_sync` (1–500), `request_timeout_seconds` (1–300), and `mapping` (`{canonical_field: source_field}` for fields such as `title`, `description`, `company_name`, `location`, `country`, `city`, `remote_type`, `employment_type`, `seniority`, salary fields, `posted_at`, `apply_url`, `canonical_url`, `skills`, `tags`, `external_id`, `region`; non-empty strings ≤200 chars, ≤30 entries). Adapters can consume this config when runtime enforcement/mapping is wired; the admin CRUD stores and validates it today.

All admin writes append to `audit_logs` (append-only; app role has SELECT/INSERT grants only, RLS by actor — cross-admin visibility under the app-role cutover needs the documented privileged route, as with phase2_010/011 admin reads). Reading user memories requires a valid break-glass grant and is audited (`break_glass.granted/accessed/revoked`); adapter-status, adapter-canary, quota, source, task-replay, and feature-flag writes are audited as `adapter.status_changed`, `adapter.canary_passed/drift_detected/unsupported`, `quota_override.set/cleared`, `source.created/updated/deleted/synced/sync_failed`, `task.replayed`, `feature_flag.updated` (metadata: `environment`, `key`, `enabled`, `previous_enabled`, `previous_source`, actor IP).

## 14. Rate limits (defaults)

| Endpoint group | Limit |
|---|---|
| `POST /auth/login` | 10/min per IP+email |
| `POST /auth/signup` | 5/hour per IP |
| `POST /resumes` | 10/hour per user |
| `GET /jobs`, `/matches` | 60/min per user |
| `POST /matches/run` | 6/hour per user |
| `POST /generations` | per plan quota + 20/hour |
| `POST /applications` | 100/day per user |
| `POST /batches` | 10/day per user; max 25 items (hard cap 50) |
| `POST /batches/{id}/start` | 10/day per user |
| `POST /batches/{id}/items/{id}/handoff` | 20/hour per user |
| `POST /portals/{id}/connect` | 5/hour per user |
| Memory writes | 120/hour per user |
| SSE connections | 3 concurrent per user |
| Admin | 300/min per admin |

> **Enforced in Phase 2 (quotas, not the per-IP windows above):** monthly generation/application limits and the daily batch-creation cap return `402 QUOTA_EXCEEDED` with `details.{metric,limit,used,reset_at}`; defaults are 200 generations / 300 applications per month and 50 batches/day, overridable per user via `/admin/users/{id}/quota`. The shorter windows in this table (e.g. 10 batches/day) remain target middleware rate limits, not yet enforced.

Additional hard gates: one in-flight apply attempt per user per portal domain; per-adapter daily application caps; global batch budget ceiling.

## 15. OpenAPI

FastAPI auto-generates `GET /api/v1/openapi.json` and `/docs` (disabled in prod; served to internal tooling). Commit a generated client to `apps/web/src/lib/api-types.ts`; CI fails on schema drift.
