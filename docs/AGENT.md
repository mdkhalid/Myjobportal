# Agent Subsystem Design — Matching Agent, Apply Agent, Memory

Status: Draft v1 · Related: [FEASIBILITY](./FEASIBILITY.md), [HLD](./HLD.md), [LLD](./LLD.md), [API](./API.md)

## 1. Scope and guarantees

Three cooperating agents:

1. **Matching Agent** — plans searches, evaluates stored jobs, ranks them, explains why. It cannot create jobs or facts.
2. **Apply Agent** — drives a real browser to log in, create an account (allowlisted portals only), fill forms, upload documents, and submit after the user starts a batch.
3. **Memory Agent** — maintains each user's verified facts, canonical answers, and preference model; supplies retrieval context to the other two.

**System guarantees**
- G1: Every job shown exists in `jobs`; every rationale claim is grounded in that job's text or a user fact.
- G2: No unverified claim is rendered into a resume, cover letter, or application field. Unverifiable → repair → else fail closed and ask the user.
- G3: No submission happens without a user-initiated batch and per-portal consent; no CAPTCHA bypass; ToS acceptance is always by the user.
- G4: All user data is isolated by `user_id` (RLS + scoped repositories + per-user namespaces).
- G5: Every agent step is recorded (tool, input hash, output hash, evidence check, latency) and auditable.
- G6: Every apply attempt is idempotent per `(user_id, job_id, resume_version)`; double submission is blocked.

## 1a. Implementation status (2026-12-28 update)

Landed: verified fact store + answer bank (§5, migrations `phase2_001/002`), bounded **deterministic** matching agent with evidence validation and audit trail (§3, `phase2_003`), batch generation with preflight/stage machine (§7 generation half, `phase2_004`), portal allowlist + consents + admin kill switch (§4.4/§4.5 groundwork, `phase2_005`), apply attempts with pre-submit checklist, dry-run deterministic filling, handoff, and evidence (§4.3/§4.7 groundwork, `phase2_006`), preference learning from feedback (§5, `phase2_007`: per-user signals → bounded adjustments applied as a capped, cited score delta in both matching paths; toggle mirrors `memory_learning` consent; forget clears signals/weights), and clarification requests (`phase2_014`, §3.1 `ask_user`): missing required matching facts or resume-vs-confirmed conflicts halt the run at `status = awaiting_user` with up to 5 persisted, deduped requests; answering creates a confirmed user-edit fact (and mirrors profile-backed keys) so the next run proceeds.

Browser worker execution landed after that list was written: guarded Playwright driver (`app/integrations/browser/driver.py`, optional `browser` extra, `FEATURE_BROWSER_WORKER` default off) with egress allowlist (domain/subdomains + HTTPS + route guard on redirects/sub-resources), blocker detection parking at `awaiting_user`, screenshot + confirmation-hash evidence, and submitted-only-on-explicit-confirmation. Real runs additionally require a ToS-**reviewed** adapter.

Deferred, in dependency order: per-adapter ToS/legal review (seeded adapters record `tos_review_status: not_recorded` — the human gate for any live pilot); streaming live view (handoff is still API answers + `awaiting_user`); external KMS/vault providers (local_dev envelope vault + TTL/purge + Playwright storage_state consumption landed; `phase2_015`); Postgres RLS enablement. **Update (2026-12-28):** LLM gateway + embeddings landed (`0b8637b`): provider-agnostic OpenAI-compatible client, pgvector `VectorStore`, LLM resume parsing merged under the deterministic parse, hybrid vector recall with convex fusion in matching, bounded LLM rerank in the matching agent (evidence re-validated), and headline/summary-only LLM rewrite in generation (fail-closed validator unchanged) — all key/flag-gated with deterministic fallback (`87703f1`). **Update (2026-12-30):** answer-bank vector reuse (`fe10ba9`), Anthropic chat provider (`aaaad97`), bounded LLM planner (`6a6d5ee`), consented global preference aggregates (`f336f2e`), and RLS FORCE groundwork (`dd8791b`, deploy flip pending ops) all landed and DB-verified. Free-form LLM tool-choice remains deferred by design (bounded plan surface instead).

Rollout gates (§16): gate 1 (consent/audit before account creation) ✅; gate 2 (claim validator) ✅ Phase 1 (adversarial CI eval still to add); gate 3 (dry-run) ✅ deterministic filling + offline fixture browser-replay canary via `POST /admin/portals/{id}/canary` (no live portal access; F-ADM-06 slice); gates 4–6 (pilot allowlist) ⬜ not started.

## 2. Topology

```mermaid
flowchart TB
  subgraph API
    BATCH[Batch API]
    AGENTAPI[Agent/Consent/Memory API]
    SSE[SSE stream]
  end

  subgraph Orchestration
    MATCH[Matching Agent<br/>server-side tools]
    ORCH[Batch Orchestrator<br/>ARQ]
    MEM[Memory Service]
  end

  subgraph Browser["Agent worker pool (isolated)"]
    PW1[Playwright worker 1]
    PW2[Playwright worker N]
    LIVE[Live-view session<br/>managed browser]
  end

  subgraph Data
    PG[(Postgres + RLS)]
    VEC[(pgvector namespaces)]
    VAULT[(Secrets vault / KMS)]
    RDS[(Redis)]
    OBJ[(S3 evidence artifacts)]
  end

  subgraph ThirdParty
    ATS[Allowlisted ATS portals]
    BOARDS[Job source APIs/RSS]
  end

  BATCH --> ORCH
  ORCH --> MATCH
  ORCH --> PW1 & PW2
  MATCH --> PG
  MATCH --> VEC
  MEM --> PG
  MEM --> VEC
  PW1 & PW2 --> VAULT
  PW1 & PW2 --> LIVE
  PW1 & PW2 --> ATS
  PW1 & PW2 --> OBJ
  ORCH --> RDS
  ORCH --> SSE
  MATCH --> BOARDS
```

**Trust boundaries:** the browser worker is the only component allowed to touch third-party sites. It receives a scoped, short-lived `apply_session` token — never the user's API token or raw vault contents. Egress is restricted to the adapter allowlist plus LLM/tool endpoints.

## 3. Matching Agent

### 3.1 Tools (server-side, no browsing)

| Tool | Contract |
|---|---|
| `search_jobs(filters)` | Returns **IDs + stored fields** from Postgres; never generates listings |
| `get_job(job_id)` | Full stored job + source metadata |
| `get_user_facts()` | Verified facts only (`confirmed_at != null`) |
| `get_master_resume()` | Current parsed master + version |
| `score_candidates(job_ids)` | Deterministic scoring + eligible LLM rerank |
| `save_matches(items)` | Persists scores/evidence; validates job IDs exist |
| `ask_user(question)` | Creates a clarification request; halts the step (implemented deterministically for missing required facts and conflicting facts: run status `awaiting_user`) |

### 3.2 Loop

```
plan → search → triage → score → verify evidence → persist → summarize
```

- Max 8 tool steps, max 40 candidate evaluations per run, token/cost budget per run.
- Every run is bounded and deterministic in its tool set; the LLM chooses *which* tool and arguments, not the data.
- Output is a `MatchEvaluation` per job:
  ```json
  {
    "job_id": "…",
    "score": 91.2,
    "strengths": [{"text": "8 yrs Python", "resume_fact_id": "…", "job_evidence": {"field": "description", "start": 412, "end": 431}}],
    "gaps": [{"text": "No Kafka", "job_evidence": {"field": "description", "start": 780, "end": 792}}],
    "summary": "Strong backend fit; missing streaming experience."
  }
  ```
- **Evidence validator:** `job_evidence` must be an exact substring of the stored field at those offsets; `resume_fact_id` must exist and belong to the user. Any failure rejects the evaluation and re-runs with the violation list, then falls back to deterministic rationale.
- Agent cannot introduce a `job_id` that `search_jobs` did not return; persistence rejects unknown IDs.

### 3.3 Agentic search planning

The LLM may translate preferences into multiple queries (titles, synonyms, skills, regions, seniority). Results are unioned and deduped by `job_id`. Query plans are logged for explainability and tuning. Hard filters (region, remote, authorization, salary) are applied by SQL, not by the model.

## 4. Apply Agent (browser automation)

### 4.1 Execution model

- One `apply_attempt` per `(user, job, resume_version)`; stages tracked in `batch_items`.
- A worker opens an isolated browser context (fresh storage per attempt unless a consented session exists).
- Loop: observe (accessibility snapshot + DOM) → decide action via adapter rules first, LLM fallback → act → verify step advanced.
- Max 40 actions per attempt; hard 10-minute wall clock (excluding human handoff); screenshots at key steps.
- Stop conditions: submitted/confirmed, login wall not in allowlist, CAPTCHA/OTP, required unknown field, ToS not accepted, site error, policy violation.

### 4.2 Stage machine

```
queued
  → generating_resume → validating → rendering
  → preparing (open portal, detect ATS)
  → authenticating (login | create_account | guest)
  → filling (deterministic map → LLM assist → verify)
  → awaiting_user (OTP | CAPTCHA | ToS | unknown required question)
  → submitting
  → submitted | failed | skipped | cancelled
```

The user-visible progress stream emits every transition with a human-readable message.

### 4.3 Field filling rules

1. **Canonical facts first.** A deterministic mapper fills name, email, phone, location, links, work authorization, salary expectation, notice period, resume, cover letter.
2. **Answer bank second.** Canonicalized questions (normalize text → embedding → match) return the user's confirmed answer.
3. **LLM last, never for facts.** Only free-text questions ("Why do you want this role?") use grounded generation with retrieved facts and the job text; output passes the claim validator.
4. **Unknown → handoff.** The agent never guesses a required factual field; it pauses and asks the user. The answer is stored (with consent) for reuse.
5. **Never auto-accept legal terms.** Pause and require the user to accept in the live view.
6. **File uploads** use only the generated PDF for this job; filename sanitized.

### 4.4 Portal adapter protocol

```python
class PortalAdapter(Protocol):
    domain: str
    version: str
    capabilities: set[Literal["apply", "create_account", "login", "guest_apply", "otp", "captcha"]]

    async def detect(self, page) -> bool: ...
    async def authenticate(self, ctx: ApplyContext) -> AuthResult: ...
    async def create_account(self, ctx: ApplyContext) -> AccountResult: ...
    async def apply(self, ctx: ApplyContext) -> ApplyResult: ...
    async def detect_success(self, page) -> bool: ...
    async def extract_questions(self, page) -> list[Question]: ...
```

- Adapters are versioned, feature-flagged, and health-checked with canary applications.
- `config` holds URL patterns, field mappings, success selectors, and per-domain rate limits — not user data.
- On selector drift: fail safely, capture screenshot/DOM, mark adapter degraded, alert ops, do not brute-force.
- **Allowlist only:** an attempt cannot navigate to a domain without an enabled adapter (SSRF/abuse guard).

### 4.5 Credentials and sessions

- Prefer **session reuse** (encrypted cookies, short TTL) over storing passwords.
- If passwords are needed: envelope-encrypted in a vault (KMS data key per record), never in Postgres plaintext, never logged, never sent to the LLM.
- `portal_accounts` stores `credential_ref`/`session_ref` only; decryption happens inside the browser worker at use time.
- User can revoke/delete a portal account at any time; revocation purges vault material and sessions.
- **Implemented groundwork (F-PORT-06, migration `phase2_015`, + 2026-12-18 consumption):** `app/integrations/vault` provides AES-256-GCM envelope encryption (fresh random DEK per secret, KEK-wrapped; `local_dev` provider, external providers fail closed); scope strings bind ciphertext to user/account/adapter. `portal_accounts.session_expires_at` tracks TTL (default 3600s) and the worker-only `load_portal_credential`/`load_portal_session` hooks verify attempt ownership and fail closed; expired sessions are purged on load and by the hourly ARQ `purge_portal_sessions_task`; revoke deletes vault blobs and clears refs. `PlaywrightBrowserDriver` loads a stored vault `storage_state` into a guarded context and captures refreshed state after real runs; `apply_service` fail-closes on vault load errors and re-saves refreshed state (evidence `session_reused`/`session_saved`), fixture-tested. External KMS/vault provider wiring remains deferred.
- Login failures lock the attempt; never retry blindly to avoid account lockout.

### 4.6 Human handoff

Triggers: OTP/email verification, CAPTCHA, ToS acceptance, ambiguous required question, 2FA, unexpected page.

Flow:
1. Worker sets stage `awaiting_user`, persists browser state, emits `apply.handoff_required` with a reason and a scoped handoff token.
2. UI opens a **managed live view** (Browserbase/Steel/Browserless) or a secure OTP form.
3. User acts (types OTP, solves CAPTCHA, accepts terms, answers question); API forwards the action to the worker.
4. Worker resumes; unanswered handoffs expire (default 30 min) → attempt `failed` with a clear reason, never submitted.
5. OTPs are never persisted or logged; answers are stored only if the user opts in.

### 4.7 Submission safety

Pre-submit checklist (all must pass):
- Resume PDF belongs to this user and this job.
- All required fields resolved; no `unknown`.
- Claim validation passed.
- No duplicate application for `(user, job)`.
- Portal is allowlisted and consent recorded.
- User-initiated batch is active (not cancelled).

Post-submit: detect confirmation text/URL, store evidence screenshot + confirmation id, transition application to `submitted`, emit event. If confirmation is ambiguous → `failed` with "needs review", never assume success.

## 5. User Memory and "training"

### 5.1 Layers

| Layer | Contents | Learning mechanism |
|---|---|---|
| Verified facts | Contact, experience, education, skills, authorization | User edits / resume parse (requires confirmation) |
| Answer bank | Canonical questions → confirmed answers | Handoffs and explicit answers; reuse with consent |
| Preference model | Title/location/salary weights, dismissed patterns | Feedback signals (save/dismiss/apply/outcome) |
| Style profile | Tone/length derived from user's resume | Deterministic extraction; user-editable |
| Portal accounts | Login/session refs, consent | User connects/revokes |

### 5.2 No per-user fine-tuning

- Per-user "training" = updating fact records, answer bank, retrieval index, and preference weights.
- Global model/prompt improvements only from consented, de-identified aggregates; never train on raw user resumes.
- Every memory write is versioned with `source`, `confidence`, `confirmed_at`, and an audit event.
- Conflicts: newest confirmed fact wins; conflicting sources are flagged and shown to the user.

### 5.3 Retrieval

- `user_facts` and `application_answers` embedded into a **per-user vector namespace** (`user_id` filter enforced in SQL + RLS).
- Candidate facts retrieved by question similarity + recency + confirmation status; only confirmed facts enter generation.
- Cache per-user memory context for a short TTL; invalidate on any memory write.

### 5.4 User controls

- Memory page: view/edit/delete facts and answers, see provenance and last use.
- "Forget this" removes the record and its embedding immediately; hard purge within retention.
- Export includes memory and consent history.
- Learning can be disabled per user (agent still works with manual answers).

## 6. Multi-tenant isolation

- `ENABLE ROW LEVEL SECURITY` on every user-scoped table; policy `user_id = current_setting('app.user_id')::uuid`.
- Repositories open a session with `SET LOCAL app.user_id = :uid` per request/task; no query may omit it.
- Browser worker receives only the minimum facts needed for one attempt (data minimization); no user tokens.
- Object keys: `users/{user_id}/...`; signed URLs scoped to one object.
- Vector queries always filter by `user_id`; cross-user similarity search is prohibited.
- Admin endpoints are read-only by default, require break-glass role, and write audit logs.
- Automated authz tests attempt IDOR on every user-scoped endpoint.

## 7. Batch orchestration and progress

### 7.1 Creating a batch

```json
POST /batches
{
  "resume_id": "…",
  "selection": {"mode": "selected", "job_ids": ["…"]},
  "options": {"style": "classic", "cover_letter": true, "auto_create_accounts": false}
}
```
or `{"selection": {"mode": "all", "filters": {...}, "limit": 25}}`.

Server-side preflight:
- Resolve selection against the user's current matches (snapshot at creation).
- Drop expired jobs, already-applied jobs, dismissed jobs (report counts).
- Enforce max batch size (default 25, hard cap 50) and quota.
- Estimate LLM cost and show it before start (no time estimates).
- Require per-portal consent for any account creation.

### 7.2 Execution

- **Generation phase:** parallel generation limited by LLM concurrency; each item independent and retryable.
- **Apply phase:** serialized **per user per portal domain** (avoid rate limits and duplicate accounts); parallel across different domains, bounded by the browser worker pool.
- Parent orchestrator tracks counters and emits aggregate progress; each item has its own stage and error.
- Pause: stops scheduling new items; in-flight items finish or safely abort. Resume continues from item stages. Cancel aborts queued items and marks in-flight as `cancelled` when safe.
- Failures are isolated: one portal can be circuit-broken without failing the batch.

### 7.3 Progress contract

SSE events:
```
batch.started        {batch_id, total, estimated_cost_usd}
batch.item_progress  {batch_id, item_id, job_id, stage, message}
batch.progress       {batch_id, counts:{queued,running,succeeded,failed,skipped,awaiting_user}}
batch.handoff_required {batch_id, item_id, reason, handoff_url}
batch.completed      {batch_id, counts, failed_items:[...]}
```
UI shows per-job rows with stage chips: *Generating resume → Validating → Rendering → Opening portal → Filling → Waiting for you → Submitted*. Aggregate bar reflects finished items, not a fabricated percentage.

### 7.4 Idempotency and dedupe

- `batch_items` unique `(batch_id, job_id)`.
- `applications` unique `(user_id, job_id)`; starting a batch skips existing applications.
- `apply_attempts` keyed by `(user_id, job_id, resume_version)`; retries reuse the attempt, not a new submission.
- Webhook/confirmation handling is idempotent by confirmation hash.

## 8. No-hallucination pipeline (grounded generation)

```
verified facts + job text
        │
        ▼
schema-constrained LLM output  ──► claim extractor
        │                              │
        │                              ▼
        │                    evidence validator
        │                (facts / exact job spans / NLI)
        │                              │
        └───────── repair ◄────────────┤ violations
                                       ▼
                              pass → render / fill
                              fail → fail closed, ask user
```

**Claim types and checks**

| Claim | Check |
|---|---|
| Employer, title, dates, degree | Exact match to a verified fact record |
| Skill | Exists in verified skills, or explicitly framed as learning (never as experience) |
| Numeric metric | Appears in the source bullet or a verified fact; otherwise prohibited |
| Job requirement | Exact substring/offset in stored job description |
| Free-text answer | Every sentence entailed by retrieved facts + job text; no new entities |

**Fail-closed behavior**
- One structured repair attempt with the violation list.
- Persistent failure → generation `failed`; no document is downloadable; user sees "We couldn't verify…".
- Form filling never substitutes a guessed value; it escalates.

**Eval and monitoring**
- Golden adversarial set (inflated titles, wrong dates, invented employers, prompt injection, contradictory facts).
- CI gate: `unsupported_claims == 0` and `fabricated_entities == 0` on the eval set.
- Production: sampled human audit, incident metric, and a kill switch for generation prompts.

## 9. Global sourcing (India / International)

### 9.1 Region model

`jobs.region ∈ {india, international, remote_global}` plus `country`, `work_authorization`, `language`, `salary_currency`, `salary_normalized_usd`.

User controls:
- Region toggle: **India**, **International**, **Both**.
- Remote/hybrid/onsite; country allowlist; visa sponsorship; timezone overlap; salary floor in local currency.
- Language filter (English + local languages later).

### 9.2 Source strategy

| Region | Preferred sources |
|---|---|
| Global/remote | RemoteOK, Remotive, Himalayas, WeWorkRemotely RSS, Arbeitnow, Jooble, Adzuna (multi-country) |
| Company ATS | Greenhouse, Lever, Ashby, Workable, SmartRecruiters public job boards |
| India | Foundit, TimesJobs, Internshala, Cutshort, Instahyre, Naukri (partnership/API only) |

- One adapter per source, with region/country config in `job_sources`.
- Normalization: location parsing, remote detection, salary currency conversion (store original + normalized), language detection, work-authorization extraction when stated.
- Dedupe across sources by canonical URL + content hash; prefer the source with the most complete fields.
- Coverage is **source-dependent**; UI states the source and freshness, and never implies completeness.

### 9.3 Feasibility caveat

"All over the world" is achievable as *broad coverage via curated APIs/ATS feeds*. It is not achievable as *every portal on the internet*, and scraping ToS-restricted boards is out of scope (see [FEASIBILITY](./FEASIBILITY.md)).

## 10. Data model additions

```sql
CREATE TYPE apply_stage AS ENUM (
  'queued','generating_resume','validating','rendering','preparing',
  'authenticating','filling','awaiting_user','submitting',
  'submitted','failed','skipped','cancelled'
);
CREATE TYPE batch_status AS ENUM ('draft','queued','running','paused','completed','cancelled','failed');
CREATE TYPE memory_source AS ENUM ('resume','user_edit','application_answer','import','derived');
CREATE TYPE consent_scope AS ENUM ('portal_account','auto_apply','memory_learning','data_processing');

CREATE TABLE portal_adapters (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  domain       text NOT NULL UNIQUE,
  name         text NOT NULL,
  version      text NOT NULL,
  status       text NOT NULL DEFAULT 'active',      -- active | degraded | disabled
  capabilities text[] NOT NULL DEFAULT '{}',
  config       jsonb NOT NULL DEFAULT '{}',
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE portal_accounts (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  adapter_id       uuid NOT NULL REFERENCES portal_adapters(id),
  login_identifier text NOT NULL,                  -- email/username, encrypted at rest optional
  credential_ref   text,                           -- vault path, never the secret
  session_ref      text,                           -- vault path for cookies
  status           text NOT NULL DEFAULT 'active', -- active | needs_login | locked | revoked
  consented_at     timestamptz NOT NULL,
  last_used_at     timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, adapter_id)
);

CREATE TABLE user_facts (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind         text NOT NULL,                      -- contact | experience | education | skill | authorization | preference
  fact_key     text NOT NULL,                      -- canonical key, e.g. experience.0.company
  value        jsonb NOT NULL,
  source       memory_source NOT NULL,
  confidence   numeric(4,3),
  confirmed_at timestamptz,                        -- null = unconfirmed, excluded from generation
  version      integer NOT NULL DEFAULT 1,
  superseded_by uuid REFERENCES user_facts(id) ON DELETE SET NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON user_facts (user_id, kind, confirmed_at);
CREATE INDEX ON user_facts USING gin (value jsonb_path_ops);

CREATE TABLE application_answers (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  question_key   text NOT NULL,                    -- canonical hash of normalized question
  question_text  text NOT NULL,
  answer         jsonb NOT NULL,
  answer_type    text NOT NULL,                    -- text | choice | boolean | number | file
  source         memory_source NOT NULL,
  confirmed_at   timestamptz,
  last_used_at   timestamptz,
  use_count      integer NOT NULL DEFAULT 0,
  embedding      vector(1536),
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, question_key)
);
CREATE INDEX ON application_answers USING hnsw (embedding vector_cosine_ops);

CREATE TABLE memory_events (
  id         bigserial PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type       text NOT NULL,
  entity     text NOT NULL,
  entity_id  text,
  payload    jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE consents (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  scope      consent_scope NOT NULL,
  adapter_id uuid REFERENCES portal_adapters(id),
  granted    boolean NOT NULL,
  version    text NOT NULL,
  ip         inet,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE batches (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id            uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status             batch_status NOT NULL DEFAULT 'draft',
  selection          jsonb NOT NULL,
  options            jsonb NOT NULL DEFAULT '{}',
  total              integer NOT NULL DEFAULT 0,
  queued             integer NOT NULL DEFAULT 0,
  running            integer NOT NULL DEFAULT 0,
  succeeded          integer NOT NULL DEFAULT 0,
  failed             integer NOT NULL DEFAULT 0,
  skipped            integer NOT NULL DEFAULT 0,
  awaiting_user      integer NOT NULL DEFAULT 0,
  estimated_cost_usd numeric(10,4),
  created_at         timestamptz NOT NULL DEFAULT now(),
  started_at         timestamptz,
  finished_at        timestamptz
);
CREATE INDEX ON batches (user_id, created_at DESC);

CREATE TABLE batch_items (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch_id      uuid NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
  job_id        uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  resume_id     uuid REFERENCES resumes(id) ON DELETE SET NULL,
  generation_id uuid REFERENCES generations(id) ON DELETE SET NULL,
  application_id uuid REFERENCES applications(id) ON DELETE SET NULL,
  stage         apply_stage NOT NULL DEFAULT 'queued',
  message       text,
  attempts      smallint NOT NULL DEFAULT 0,
  error         text,
  position      integer NOT NULL DEFAULT 0,
  started_at    timestamptz,
  finished_at   timestamptz,
  UNIQUE (batch_id, job_id)
);
CREATE INDEX ON batch_items (batch_id, stage);

CREATE TABLE apply_attempts (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id        uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  batch_item_id uuid REFERENCES batch_items(id) ON DELETE SET NULL,
  adapter_id    uuid REFERENCES portal_adapters(id),
  resume_version integer NOT NULL,
  stage         apply_stage NOT NULL DEFAULT 'queued',
  browser_ref   text,                              -- ephemeral session handle
  evidence      jsonb NOT NULL DEFAULT '{}',       -- screenshots, confirmation hash
  error         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, job_id, resume_version)
);

CREATE TABLE agent_runs (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     uuid REFERENCES users(id) ON DELETE CASCADE,
  kind        text NOT NULL,                       -- match | apply | memory
  status      text NOT NULL,
  input       jsonb NOT NULL DEFAULT '{}',
  output      jsonb,
  model       text,
  tokens_in   integer,
  tokens_out  integer,
  cost_usd    numeric(10,6),
  steps       smallint NOT NULL DEFAULT 0,
  error       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);

CREATE TABLE agent_steps (
  id          bigserial PRIMARY KEY,
  run_id      uuid NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
  idx         smallint NOT NULL,
  tool        text NOT NULL,
  input_hash  text,
  output_hash text,
  evidence_ok boolean,
  latency_ms  integer,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- RLS pattern (applied to every user-scoped table)
ALTER TABLE user_facts ENABLE ROW LEVEL SECURITY;
CREATE POLICY user_facts_owner ON user_facts
  USING (user_id = current_setting('app.user_id')::uuid)
  WITH CHECK (user_id = current_setting('app.user_id')::uuid);
```

**Jobs additions**
```sql
ALTER TABLE jobs ADD COLUMN region text;
ALTER TABLE jobs ADD COLUMN work_authorization text;   -- required | not_required | unknown
ALTER TABLE jobs ADD COLUMN language text;
ALTER TABLE jobs ADD COLUMN salary_normalized_usd numeric(12,2);
ALTER TABLE jobs ADD COLUMN visa_sponsorship boolean;
CREATE INDEX ON jobs (region, status, posted_at DESC);
```

## 11. Tasks and queues

| Task | Queue | Purpose |
|---|---|---|
| `run_matching_agent` | default | Bounded tool loop → matches + evidence |
| `create_batch` | default | Preflight, snapshot selection, insert items |
| `generate_batch_item` | high | Tailored resume + validation + PDF |
| `apply_batch_item` | agent | Browser attempt for one job |
| `resume_after_handoff` | agent | Continue after OTP/CAPTCHA/user answer |
| `finalize_batch` | default | Aggregate results, notify, close |
| `learn_from_feedback` | low | Update preference weights / answer bank |
| `health_check_adapters` | low (cron) | Canary runs, mark degraded |
| `purge_portal_sessions` | low (cron) | Expire sessions/credentials per policy |

- `agent` pool is separate: browser images, memory limits, no LLM keys beyond the gateway, egress allowlist.
- Per-domain concurrency limits in Redis (`sem:apply:{domain}`); a user's items for one domain are serialized.
- Long tasks heartbeat to `task_runs`; stale attempts are marked failed and cleaned up.
- Non-retryable: CAPTCHA/OTP timeout, ToS not accepted, account locked, validation failure.

## 12. API surface (summary; full contract in [API.md](./API.md))

| Method | Path | Purpose |
|---|---|---|
| POST | `/batches` | Create batch (selected/all), preflight |
| GET | `/batches/{id}` | Status + counts |
| GET | `/batches/{id}/items` | Per-job stage list |
| POST | `/batches/{id}/start` | Start (user click = consent) |
| POST | `/batches/{id}/pause` / `resume` / `cancel` | Control |
| POST | `/batches/{id}/items/{item_id}/retry` | Retry one item |
| GET | `/batches/{id}/stream` | SSE progress |
| POST | `/batches/{id}/handoff/{item_id}` | Submit OTP/answer/ToS confirmation |
| GET | `/portals` | Adapter allowlist + capabilities |
| POST | `/portals/{adapter_id}/connect` | Start account/session connection |
| DELETE | `/portals/{adapter_id}` | Revoke account/session |
| GET/PATCH | `/memory/facts` | View/edit facts |
| GET/POST/PATCH/DELETE | `/memory/answers` | Answer bank |
| GET | `/memory/provenance/{id}` | Why the agent believes this |
| POST | `/consents` | Record consent (scope + version) |

## 13. Failure modes and safety controls

| Failure | Behavior |
|---|---|
| Portal selector changed | Adapter marked degraded, screenshot captured, item `failed` with "portal changed", alert |
| CAPTCHA | `awaiting_user`, live view; never bypass |
| OTP timeout | Attempt `failed`; nothing submitted; user can retry |
| ToS not accepted | `awaiting_user`; agent cannot proceed |
| Account locked | Mark account `locked`, stop retries, notify user |
| Duplicate application | Preflight skips; unique constraint as backstop |
| Validation failure | No PDF exposed; generation `failed`; user notified |
| Unknown required question | Handoff; answer stored only with consent |
| Browser crash | Attempt failed; resumable if session persisted; idempotent retry |
| LLM outage | Matching degrades to deterministic; generation fails closed, no submission |
| Budget exceeded | Batch pauses; user prompted; no silent spend |
| Cross-user access attempt | 404 + security alert + audit log |

## 14. Cost and capacity model

- Per application: LLM generation + validation + browser minutes + proxy/egress.
- Concurrency drivers: browser workers (CPU/RAM), per-domain limits, LLM rate limits.
- Controls: batch cap, per-user quota, per-batch budget estimate, caching, model tiering, serialization per domain.
- Pricing must meter browser automation separately from matching; free tier likely gets matching + apply assist only.

## 15. Evaluation and monitoring

**Offline evals**
- Matching: precision@10, evidence-valid rationale rate, job-ID validity.
- Generation: unsupported-claim rate (must be 0), factual entity match, ATS parseability.
- Filling: field accuracy on recorded portal fixtures; success detection accuracy.
- Adapters: replay recorded DOM snapshots; selector coverage.

**Online**
- Batch funnel: started → generated → applied → submitted; handoff rate; failure reasons by portal.
- Safety: duplicate submission count (must be 0), unverified-claim incidents (must be 0), cross-user access attempts (alert).
- Cost: per application, per batch, per active user; cache hit rate.
- Adapter health: success rate, drift alerts, time since last successful apply.

## 16. Rollout gates

1. **Consent + vault + audit** shipped before any account creation.
2. **Claim validator** green on adversarial evals before any auto-filled free text.
3. **Dry-run mode** on adapters (fill but do not submit) validated on fixtures.
4. **Pilot allowlist** (3–5 ATS) with human handoff; measure success and failure reasons.
5. **Gradual rollout** by flag and cohort; kill switch per adapter and globally.
6. **No expansion** until duplicate submissions = 0 and unsupported claims = 0 across the pilot.
