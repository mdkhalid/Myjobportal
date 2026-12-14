# Low-Level Design (LLD) — MyJobPortal

Status: Draft v1 · Related: [HLD](./HLD.md), [AGENT](./AGENT.md), [FEASIBILITY](./FEASIBILITY.md), [API](./API.md), [FEATURES](./FEATURES.md)

## 1. Repository structure

Monorepo, two deployables (API+workers share code, SPA separate).

```
myjobportal/
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── main.py                 # FastAPI factory, lifespan, routers
│   │   │   ├── core/                   # config, security, logging, errors, deps
│   │   │   ├── db/                     # engine, session, base
│   │   │   ├── modules/
│   │   │   │   ├── auth/
│   │   │   │   ├── users/
│   │   │   │   ├── resumes/
│   │   │   │   ├── jobs/
│   │   │   │   ├── matching/
│   │   │   │   ├── generation/
│   │   │   │   ├── applications/
│   │   │   │   ├── batches/
│   │   │   │   ├── agent/              # matching agent, claim validator, tool registry
│   │   │   │   ├── portals/            # adapters, accounts, sessions, handoff
│   │   │   │   ├── memory/             # facts, answers, preference model
│   │   │   │   ├── notifications/
│   │   │   │   ├── ingestion/
│   │   │   │   └── admin/
│   │   │   ├── integrations/           # llm/, storage/, vector/, sources/, email/,
│   │   │   │                           # browser/, vault/, mailbox/
│   │   │   ├── workers/                # arq settings, task registry, scheduler
│   │   │   ├── agent_policies/         # allowlist, egress rules, tool policies
│   │   │   ├── prompts/                # versioned prompt templates
│   │   │   └── api/v1/                 # routers per module
│   │   ├── alembic/
│   │   ├── tests/
│   │   │   ├── fixtures/               # recorded portal DOM snapshots
│   │   │   └── evals/                  # golden resumes/jobs, adversarial cases
│   │   ├── pyproject.toml
│   │   └── Dockerfile
│   └── web/
│       ├── src/
│       │   ├── app/                    # router, providers, layout
│       │   ├── features/               # auth, resumes, jobs, matches, applications,
│       │   │                           # batches, memory, portals, notifications
│       │   ├── components/ui/          # shadcn primitives
│       │   ├── lib/                    # api client, sse, query client, utils
│       │   └── styles/
│       ├── tests/
│       └── Dockerfile
├── infra/
│   ├── docker-compose.yml
│   ├── k8s/                            # deployments, hpa, ingress, secrets refs
│   └── grafana/                        # dashboards as code
├── docs/
└── .github/workflows/
```

### 1.1 Module anatomy (each `modules/<name>/`)

```
<name>/
├── models.py        # SQLAlchemy ORM
├── schemas.py       # Pydantic request/response/internal DTOs
├── repository.py    # DB access only (no business rules)
├── service.py       # business logic, transactions, events
├── tasks.py         # ARQ task entrypoints (thin: parse payload → service)
├── router.py        # HTTP endpoints (thin: validate → service)
└── events.py        # domain events emitted/consumed
```

**Dependency rule:** `router → service → repository → models`. Services may call other modules' *services*, never their repositories. `integrations/*` depend on nothing domain-specific; modules depend on integration interfaces.

## 2. Module specifications

### 2.1 auth

```python
class AuthService:
    async def signup(email: str, password: str, full_name: str) -> User
    async def login(email: str, password: str, ua: str, ip: str) -> TokenPair
    async def refresh(refresh_token: str) -> TokenPair          # rotate + revoke old
    async def logout(refresh_token: str) -> None
    async def request_password_reset(email: str) -> None        # always 202
    async def reset_password(token: str, new_password: str) -> None
    async def verify_email(token: str) -> None
```

- Argon2id hashing (`argon2-cffi`); password policy min 10 chars + breached-password check (optional).
- Access JWT: `sub`, `role`, `jti`, `iat`, `exp` (15 min). Refresh: opaque 256-bit random, stored hashed (`sha256`), rotated on use; reuse detection revokes the family.
- Rate limits: `login` 10/min/IP+email, `signup` 5/hour/IP, `reset` 3/hour/email.
- Emails: verification, reset, security notice.

### 2.2 users

```python
class ProfileService:
    async def get_me(user_id) -> UserWithProfile
    async def update_profile(user_id, patch: ProfilePatch) -> UserWithProfile
    async def update_preferences(user_id, prefs: Preferences) -> Preferences
    async def export_data(user_id) -> ExportJobRef        # async zip to S3
    async def request_deletion(user_id) -> None           # soft-delete + 30-day purge
```

Profile holds preferences used by matching: desired titles, locations, remote type, min salary, seniority, employment type, excluded companies.

### 2.3 resumes

```python
class ResumeService:
    async def create_upload(user_id, file: UploadFile) -> Resume   # validate, S3, enqueue
    async def list(user_id, kind: ResumeKind | None) -> list[Resume]
    async def get(user_id, resume_id) -> Resume
    async def update_parsed(user_id, resume_id, patch: ParsedResumePatch) -> Resume  # user corrections
    async def delete(user_id, resume_id) -> None
    async def download_url(user_id, resume_id) -> SignedUrl
```

**Upload validation:** MIME by magic bytes (`%PDF`, `PK\x03\x04` for DOCX), size ≤ 10 MB, page limit ≤ 20, per-user quota. Compute `sha256` for dedupe: re-uploading identical content reuses the existing parse.

**Parsing task** `parse_resume(resume_id)`:
1. Load file from S3, extract text (PDF: `pypdf`/`pdfplumber`; DOCX: `python-docx`).
2. Deterministic cleanup (whitespace, section heuristics) — optional fast path.
3. LLM structured extraction against `ParsedResume` schema (temperature 0, JSON schema).
4. Validate: required contact fields present, dates parseable; `confidence` per section.
5. Persist `parsed_json`, `parse_status=parsed`; upsert profile summary/headline if empty.
6. Embed `resume_to_text(parsed_json)` → `resumes.embedding`.
7. Emit `resume.parsed`; enqueue `run_matching_agent`.

**`ParsedResume` schema (abridged):**
```json
{
  "contact": {"name": "", "email": "", "phone": "", "location": "", "links": {"linkedin": "", "github": "", "portfolio": ""}},
  "headline": "",
  "summary": "",
  "skills": ["python", "fastapi"],
  "experience": [{"company": "", "title": "", "start": "2022-01", "end": "2024-06", "location": "", "bullets": ["..."], "technologies": ["..."]}],
  "education": [{"institution": "", "degree": "", "field": "", "start": "", "end": "", "grade": ""}],
  "projects": [{"name": "", "description": "", "technologies": [], "link": ""}],
  "certifications": [{"name": "", "issuer": "", "date": ""}],
  "languages": [{"name": "", "level": ""}],
  "confidence": {"overall": 0.93, "experience": 0.9, "skills": 0.95}
}
```

### 2.4 jobs

```python
class JobService:
    async def search(filters: JobFilters, cursor, limit) -> Page[JobCard]
    async def get(job_id) -> JobDetail
    async def save(user_id, job_id) -> None
    async def dismiss(user_id, job_id) -> None
    async def list_saved(user_id, cursor, limit) -> Page[JobCard]
```

- Search: Postgres FTS (`websearch_to_tsquery`) + filters, ranked by `ts_rank` and recency; optional vector similarity fused in `matching` (not in public search).
- Cursor pagination: opaque base64 `(rank, id, posted_at)`.
- `JobCard` excludes full description; `JobDetail` includes sanitized HTML.
- Dismiss creates/updates `matches.status=dismissed` (or a `job_feedback` row if no match yet).

### 2.5 matching

```python
class MatchingService:
    async def run_for_user(user_id, resume_id, reason: MatchReason) -> MatchRun
    async def list_matches(user_id, filters, cursor, limit) -> Page[MatchCard]
    async def get_match(user_id, match_id) -> MatchDetail
    async def feedback(user_id, match_id, action: FeedbackAction) -> None
```

Detailed algorithm in §4.

### 2.6 generation

```python
class GenerationService:
    async def request_tailored_resume(user_id, job_id, options) -> Generation  # 202
    async def request_cover_letter(user_id, job_id, options) -> Generation
    async def get(user_id, generation_id) -> Generation
    async def download(user_id, generation_id) -> SignedUrl
    async def preview_diff(user_id, generation_id) -> ResumeDiff
```

### 2.7 applications

```python
class ApplicationService:
    async def create(user_id, job_id, resume_id, generation_id, method) -> Application
    async def update_status(user_id, application_id, status, note) -> Application
    async def list(user_id, status, cursor, limit) -> Page[Application]
    async def timeline(user_id, application_id) -> list[ApplicationEvent]
    async def schedule_followup(user_id, application_id, when) -> None
```

Status machine: `draft → ready → submitted → interview* → offer | rejected | withdrawn`. Every transition writes `application_events`; invalid transitions rejected (409).

### 2.8 notifications

```python
class NotificationService:
    async def publish(user_id, event: DomainEvent) -> None   # Redis PUBLISH + persist
    async def list(user_id, unread_only, cursor) -> Page[Notification]
    async def mark_read(user_id, ids) -> None
    async def stream(user_id) -> AsyncIterator[SSEEvent]     # subscribes Redis
```

### 2.9 ingestion

```python
class IngestionService:
    async def run_source(source_id, cursor: str | None) -> IngestResult
    async def upsert_jobs(dtos: list[JobDTO]) -> UpsertStats
    async def expire_stale(older_than_days: int) -> int
```

### 2.10 admin

Source enable/disable + health, task/DLQ inspection and replay, LLM usage/cost views, feature flags, user support (read-only + delete), quota overrides. All admin endpoints require `role=admin` and are audit-logged.

### 2.11 agent

```python
class MatchingAgent:
    async def run(user_id, resume_id, reason) -> AgentRun
    async def evaluate(job_ids) -> list[MatchEvaluation]   # evidence-validated

class ClaimValidator:
    async def validate_generation(output: TailoredResume) -> ValidationReport
    async def validate_match(evaluation: MatchEvaluation) -> ValidationReport
    async def verify_evidence(claim, sources) -> bool      # exact span / fact / entailment
```

- Tools are the only way the agent touches data; unknown job IDs are rejected on persist.
- Bounded steps/budget; every step persists to `agent_steps`.
- Full design: [AGENT.md §3, §8](./AGENT.md#3-matching-agent).
- **Implemented (2026-12-14):** deterministic planner behind `app/modules/agent/` (`tools.py`, `evidence.py`, `service.py`); ≤8 steps, ≤40 evaluations; evidence = exact spans + confirmed fact IDs with deterministic fallback; `agent_runs`/`agent_steps` audit (migration `phase2_003`). LLM planning/rerank deferred behind the same tools.

### 2.12 batches

```python
class BatchService:
    async def create(user_id, resume_id, selection, options) -> Batch   # preflight
    async def start(user_id, batch_id) -> Batch
    async def pause(user_id, batch_id) -> Batch
    async def resume(user_id, batch_id) -> Batch
    async def cancel(user_id, batch_id) -> Batch
    async def list_items(user_id, batch_id) -> list[BatchItem]
    async def retry_item(user_id, batch_id, item_id) -> BatchItem
```

- Preflight drops expired/already-applied/dismissed jobs and enforces batch caps and quotas.
- Per-item stage machine; generation parallel, apply serialized per user per domain.
- Full design: [AGENT.md §7](./AGENT.md#7-batch-orchestration-and-progress).
- **Implemented (2026-12-14):** generation-only batches in `app/modules/batches/` (migration `phase2_004`): pure preflight (`preflight.py`, exclusions + 25/50 caps), items `queued → generating_resume → generated/failed`, per-item isolation, counters, `batch.*` SSE events, pause(draft/queued)/resume/cancel/retry, budget-ceiling check. Execution is inline per the Phase 1 pattern; apply stages after `generated` and async worker execution are deferred.

### 2.13 portals

```python
class PortalService:
    async def list_adapters() -> list[AdapterInfo]
    async def connect(user_id, adapter_id, consent) -> PortalAccount
    async def revoke(user_id, adapter_id) -> None
    async def handoff(user_id, item_id, payload: HandoffPayload) -> None

class PortalAdapter(Protocol):
    domain: str
    capabilities: set[str]
    async def detect(page) -> bool
    async def authenticate(ctx) -> AuthResult
    async def create_account(ctx) -> AccountResult
    async def apply(ctx) -> ApplyResult
    async def detect_success(page) -> bool
```

- Allowlist enforced before navigation; credentials/session refs only in vault.
- Handoff payload supports OTP, CAPTCHA-complete signal, ToS acceptance, and free-text answers.
- Adapter registry is versioned; drift marks it degraded and alerts ops.
- **Implemented (2026-12-14):** allowlist/consent/accounts in `app/modules/portals/` (migration `phase2_005`; `require_enabled_adapter` guard, seeded Greenhouse/Lever/Ashby with `tos_review_status: not_recorded`, admin kill switch) and dry-run apply attempts in `app/modules/agent/apply_service.py` (migration `phase2_006`): pre-submit checklist, idempotent attempts, canonical filling (facts → handoff → consented answers), provenance evidence, sensitive-value refusal. Browser driver landed subsequently (`app/integrations/browser/driver.py`): optional Playwright driver behind `FEATURE_BROWSER_WORKER`, shared `execute_apply` state machine with fail-closed egress guard (adapter domain/subdomains, HTTPS only, redirect + route guard), sensitive-field skipping, OTP/CAPTCHA/password/ToS blocker parking at `awaiting_user`, screenshot evidence, and confirmation-hash-gated `submitted` outcomes (ambiguous → failed needs-review). Real runs also require `adapter_tos_reviewed` in the checklist — seeded adapters remain `not_recorded`, so live pilot is still blocked and unconfigured runs park at `awaiting_user` (`browser_worker_not_configured`); dry runs stop at `filling` with `submitted: false`. Streaming live view and vault encryption/session reuse remain deferred.
- Full design: [AGENT.md §4](./AGENT.md#4-apply-agent-browser-automation).

### 2.14 memory

```python
class MemoryService:
    async def upsert_fact(user_id, fact: FactInput) -> UserFact
    async def confirm_fact(user_id, fact_id) -> UserFact
    async def list_facts(user_id, kind) -> list[UserFact]
    async def forget(user_id, entity, entity_id) -> None
    async def answer(user_id, question: str) -> ApplicationAnswer | None
    async def learn_from_feedback(user_id, signal: FeedbackSignal) -> None
    async def export(user_id) -> ExportRef
```

- Only confirmed facts enter generation; unconfirmed facts are drafts.
- Retrieval enforces `user_id`; per-user vector namespace; no cross-user queries.
- Full design: [AGENT.md §5, §6](./AGENT.md#5-user-memory-and-training).
- **Implemented (2026-12-14):** facts + answer bank in `app/modules/memory/` (migrations `phase2_001`/`phase2_002`): superseding versioned facts (one active row per `(user_id, fact_key)` via partial unique index + deferred self-FK), resume/profile sync hooks, conflict guard (confirmed user edits win), whole-chain forget, provenance/export, canonical question keys with confirmed+consented reuse gating. Embeddings are stored null (no vector retrieval yet — deterministic token similarity instead); global RLS is deferred (queries are `user_id`-scoped today, IDOR-tested).
- **Preference learning implemented (2026-12-14):** `learn_from_feedback` lives in `app/modules/memory/preferences.py` (migration `phase2_007`: append-only `preference_signals` with job-feature snapshots + one `learned_preference_profiles` row per user). Feedback actions (`applied` 1.0, `saved` 0.6, `viewed` 0.1, `unsaved` −0.6, `dismissed` −1.0) aggregate per company/skill/remote_type/seniority/employment_type/region as `sum(w)/(sum|w|+1) ∈ [-1, 1]`. Scoring (`matching.scoring.score_job`, used by both the match run and the agent's `score_candidates`) converts weights to a capped ±15pt adjustment with reasons in `rationale.learned_preferences` and a `preference` score-breakdown entry. Disabled via profile toggle (mirrored to the `memory_learning` consent) or a denied consent: signals stop recording and weights stop applying; `DELETE /memory/preferences` forgets signals/weights. Strictly per-user — no cross-user or global aggregate learning yet.

## 3. Database design

### 3.1 ER diagram

```mermaid
erDiagram
  USERS ||--|| USER_PROFILES : has
  USERS ||--o{ AUTH_REFRESH_TOKENS : owns
  USERS ||--o{ RESUMES : uploads
  USERS ||--o{ MATCHES : receives
  USERS ||--o{ GENERATIONS : requests
  USERS ||--o{ APPLICATIONS : tracks
  USERS ||--o{ NOTIFICATIONS : gets
  USERS ||--o{ SAVED_SEARCHES : saves
  USERS ||--o{ USAGE_LEDGER : accrues
  COMPANIES ||--o{ JOBS : posts
  JOB_SOURCES ||--o{ JOBS : supplies
  JOBS ||--o{ MATCHES : matched_in
  JOBS ||--o{ GENERATIONS : targeted_by
  JOBS ||--o{ APPLICATIONS : applied_to
  RESUMES ||--o{ MATCHES : source_of
  RESUMES ||--o{ GENERATIONS : derived_from
  GENERATIONS ||--o{ APPLICATIONS : attached_to
  APPLICATIONS ||--o{ APPLICATION_EVENTS : logs
  TASK_RUNS }o--|| USERS : optional
  USERS ||--o{ USER_FACTS : remembers
  USERS ||--o{ APPLICATION_ANSWERS : remembers
  USERS ||--o{ PORTAL_ACCOUNTS : connects
  USERS ||--o{ BATCHES : runs
  BATCHES ||--o{ BATCH_ITEMS : contains
  BATCH_ITEMS ||--o| APPLICATIONS : produces
  PORTAL_ADAPTERS ||--o{ PORTAL_ACCOUNTS : supports
  PORTAL_ADAPTERS ||--o{ APPLY_ATTEMPTS : executes
  USERS ||--o{ APPLY_ATTEMPTS : attempts
  JOBS ||--o{ BATCH_ITEMS : selected
  USERS ||--o{ CONSENTS : grants
  USERS ||--o{ AGENT_RUNS : initiates
  AGENT_RUNS ||--o{ AGENT_STEPS : logs
```

> **Agent subsystem tables** (`portal_adapters`, `portal_accounts`, `user_facts`, `application_answers`, `memory_events`, `consents`, `batches`, `batch_items`, `apply_attempts`, `agent_runs`, `agent_steps`) are defined in full in [AGENT.md §10](./AGENT.md#10-data-model-additions). They are part of the same database and Alembic history.

### 3.2 DDL (PostgreSQL 16 + pgvector)

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;      -- fuzzy title/company search
CREATE EXTENSION IF NOT EXISTS citext;

CREATE TYPE user_role      AS ENUM ('user','admin');
CREATE TYPE user_status    AS ENUM ('pending','active','suspended','deleted');
CREATE TYPE resume_kind    AS ENUM ('master','tailored');
CREATE TYPE parse_status   AS ENUM ('pending','parsing','parsed','failed');
CREATE TYPE remote_type    AS ENUM ('onsite','hybrid','remote','unknown');
CREATE TYPE employment_type AS ENUM ('full_time','part_time','contract','internship','temporary','unknown');
CREATE TYPE seniority      AS ENUM ('intern','junior','mid','senior','lead','principal','unknown');
CREATE TYPE job_status     AS ENUM ('active','expired','archived');
CREATE TYPE match_status   AS ENUM ('new','viewed','saved','dismissed','applied');
CREATE TYPE gen_type       AS ENUM ('tailored_resume','cover_letter');
CREATE TYPE gen_status     AS ENUM ('queued','running','succeeded','failed');
CREATE TYPE app_status     AS ENUM ('draft','ready','submitted','interview','offer','rejected','withdrawn');
CREATE TYPE app_method     AS ENUM ('manual','assisted','auto');
CREATE TYPE task_status    AS ENUM ('queued','running','succeeded','failed','dead');

CREATE TABLE users (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email            citext UNIQUE NOT NULL,
  password_hash    text   NOT NULL,
  full_name        text   NOT NULL,
  role             user_role   NOT NULL DEFAULT 'user',
  status           user_status NOT NULL DEFAULT 'pending',
  email_verified_at timestamptz,
  last_login_at    timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  deleted_at       timestamptz
);

CREATE TABLE user_profiles (
  user_id         uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  headline        text,
  summary         text,
  location        text,
  country         char(2),
  timezone        text,
  years_experience numeric(4,1),
  desired_titles  text[] NOT NULL DEFAULT '{}',
  desired_locations text[] NOT NULL DEFAULT '{}',
  remote_pref     remote_type NOT NULL DEFAULT 'unknown',
  min_salary      integer,
  salary_currency char(3),
  employment_types employment_type[] NOT NULL DEFAULT '{}',
  skills          jsonb NOT NULL DEFAULT '[]',
  links           jsonb NOT NULL DEFAULT '{}',
  excluded_companies text[] NOT NULL DEFAULT '{}',
  preferences     jsonb NOT NULL DEFAULT '{}',
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE auth_refresh_tokens (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   text NOT NULL UNIQUE,
  family_id    uuid NOT NULL,
  expires_at   timestamptz NOT NULL,
  revoked_at   timestamptz,
  user_agent   text,
  ip           inet,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON auth_refresh_tokens (user_id, expires_at);

CREATE TABLE resumes (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind           resume_kind NOT NULL DEFAULT 'master',
  title          text,
  file_key       text NOT NULL,
  file_mime      text NOT NULL,
  file_size      integer NOT NULL,
  content_hash   text NOT NULL,
  parse_status   parse_status NOT NULL DEFAULT 'pending',
  parsed_json    jsonb,
  embedding      vector(1536),
  source_resume_id uuid REFERENCES resumes(id) ON DELETE SET NULL,
  job_id         uuid,
  version        integer NOT NULL DEFAULT 1,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, content_hash, kind)
);
CREATE INDEX ON resumes (user_id, created_at DESC);
CREATE INDEX ON resumes USING hnsw (embedding vector_cosine_ops) WHERE embedding IS NOT NULL;

CREATE TABLE job_sources (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name          text NOT NULL UNIQUE,
  type          text NOT NULL,                 -- api | rss | feed
  config        jsonb NOT NULL DEFAULT '{}',
  enabled       boolean NOT NULL DEFAULT true,
  last_synced_at timestamptz,
  last_error    text,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE companies (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name        text NOT NULL,
  domain      text UNIQUE,
  logo_url    text,
  description text,
  industry    text,
  size        text,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE jobs (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id        uuid REFERENCES job_sources(id) ON DELETE SET NULL,
  external_id      text,
  company_id       uuid REFERENCES companies(id) ON DELETE SET NULL,
  title            text NOT NULL,
  description      text NOT NULL,
  description_html text,
  location         text,
  country          char(2),
  city             text,
  remote_type      remote_type NOT NULL DEFAULT 'unknown',
  employment_type  employment_type NOT NULL DEFAULT 'unknown',
  seniority        seniority NOT NULL DEFAULT 'unknown',
  salary_min       integer,
  salary_max       integer,
  salary_currency  char(3),
  salary_period    text,
  region           text,                            -- india | international | remote_global
  work_authorization text,                          -- required | not_required | unknown
  visa_sponsorship boolean,
  language         text,
  salary_normalized_usd numeric(12,2),
  posted_at        timestamptz,
  expires_at       timestamptz,
  apply_url        text NOT NULL,
  canonical_url    text NOT NULL,
  content_hash     text NOT NULL,
  tags             text[] NOT NULL DEFAULT '{}',
  skills           text[] NOT NULL DEFAULT '{}',
  status           job_status NOT NULL DEFAULT 'active',
  embedding        vector(1536),
  search_tsv       tsvector GENERATED ALWAYS AS (
                     to_tsvector('english', coalesce(title,'') || ' ' || coalesce(description,''))
                   ) STORED,
  first_seen_at    timestamptz NOT NULL DEFAULT now(),
  last_seen_at     timestamptz NOT NULL DEFAULT now(),
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (canonical_url),
  UNIQUE (content_hash)
);
CREATE INDEX ON jobs USING gin (search_tsv);
CREATE INDEX ON jobs USING gin (title gin_trgm_ops);
CREATE INDEX ON jobs (status, posted_at DESC);
CREATE INDEX ON jobs (country, remote_type, employment_type);
CREATE INDEX ON jobs (region, status, posted_at DESC);
CREATE INDEX ON jobs USING hnsw (embedding vector_cosine_ops) WHERE embedding IS NOT NULL;
CREATE INDEX ON jobs USING gin (skills);

CREATE TABLE matches (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id           uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  resume_id        uuid NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
  score            numeric(5,2) NOT NULL,            -- 0..100 composite
  semantic_score   numeric(5,2),
  skill_score      numeric(5,2),
  experience_score numeric(5,2),
  location_score   numeric(5,2),
  seniority_score  numeric(5,2),
  recency_score    numeric(5,2),
  llm_score        numeric(5,2),
  rationale        jsonb,                            -- {summary, strengths[], gaps[]}
  missing_skills   text[] NOT NULL DEFAULT '{}',
  status           match_status NOT NULL DEFAULT 'new',
  model_version    text,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, job_id)
);
CREATE INDEX ON matches (user_id, status, score DESC);
CREATE INDEX ON matches (user_id, created_at DESC);

CREATE TABLE generations (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id         uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  resume_id      uuid NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
  type           gen_type NOT NULL,
  status         gen_status NOT NULL DEFAULT 'queued',
  output_json    jsonb,
  pdf_key        text,
  validation     jsonb,
  prompt_version text NOT NULL,
  model          text,
  provider       text,
  tokens_in      integer,
  tokens_out     integer,
  cost_usd       numeric(10,6),
  error          text,
  idempotency_key text NOT NULL UNIQUE,              -- hash(resume_id, job_id, type, prompt_version)
  created_at     timestamptz NOT NULL DEFAULT now(),
  completed_at   timestamptz
);
CREATE INDEX ON generations (user_id, created_at DESC);
CREATE INDEX ON generations (status) WHERE status IN ('queued','running');

CREATE TABLE applications (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  job_id         uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  resume_id      uuid REFERENCES resumes(id) ON DELETE SET NULL,
  generation_id  uuid REFERENCES generations(id) ON DELETE SET NULL,
  status         app_status NOT NULL DEFAULT 'draft',
  method         app_method NOT NULL DEFAULT 'assisted',
  applied_at     timestamptz,
  cover_letter_key text,
  notes          text,
  next_action_at timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, job_id)
);
CREATE INDEX ON applications (user_id, status, updated_at DESC);
CREATE INDEX ON applications (next_action_at) WHERE next_action_at IS NOT NULL;

CREATE TABLE application_events (
  id             bigserial PRIMARY KEY,
  application_id uuid NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
  type           text NOT NULL,
  payload        jsonb NOT NULL DEFAULT '{}',
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON application_events (application_id, created_at);

CREATE TABLE task_runs (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  task_name      text NOT NULL,
  queue          text NOT NULL,
  status         task_status NOT NULL DEFAULT 'queued',
  payload        jsonb NOT NULL DEFAULT '{}',
  attempts       smallint NOT NULL DEFAULT 0,
  error          text,
  user_id        uuid,
  correlation_id text NOT NULL,
  started_at     timestamptz,
  finished_at    timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON task_runs (status, created_at);
CREATE INDEX ON task_runs (correlation_id);

CREATE TABLE notifications (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type       text NOT NULL,
  title      text NOT NULL,
  body       text,
  payload    jsonb NOT NULL DEFAULT '{}',
  read_at    timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON notifications (user_id, read_at, created_at DESC);

CREATE TABLE saved_searches (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name           text NOT NULL,
  filters        jsonb NOT NULL,
  min_score      numeric(5,2) NOT NULL DEFAULT 70,
  alerts_enabled boolean NOT NULL DEFAULT true,
  last_run_at    timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON saved_searches (user_id);

CREATE TABLE llm_calls (
  id             bigserial PRIMARY KEY,
  user_id        uuid,
  purpose        text NOT NULL,
  provider       text NOT NULL,
  model          text NOT NULL,
  prompt_version text,
  tokens_in      integer,
  tokens_out     integer,
  cost_usd       numeric(10,6),
  latency_ms     integer,
  cache_hit      boolean NOT NULL DEFAULT false,
  status         text NOT NULL,
  correlation_id text,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON llm_calls (user_id, created_at DESC);
CREATE INDEX ON llm_calls (purpose, created_at DESC);

CREATE TABLE usage_ledger (
  id          bigserial PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  period      date NOT NULL,                 -- first day of month
  metric      text NOT NULL,                 -- llm_tokens | generations | applications
  amount      numeric(14,2) NOT NULL DEFAULT 0,
  updated_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, period, metric)
);

CREATE TABLE audit_logs (
  id          bigserial PRIMARY KEY,
  actor_id    uuid,
  action      text NOT NULL,
  entity      text NOT NULL,
  entity_id   text,
  metadata    jsonb NOT NULL DEFAULT '{}',
  ip          inet,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit_logs (entity, entity_id, created_at DESC);
```

**Notes**
- `jobs.content_hash` = `sha256(normalize(title|company|location|description))`; dedupe on both canonical URL and hash (different sources, same job).
- `matches` is a materialized evaluation; re-running replaces rows for the resume (upsert on `(user_id, job_id)`) and preserves user status (`saved`/`dismissed`).
- HNSW params start at `m=16, ef_construction=64`; tune per recall/latency.
- Partition candidates at growth: `matches`, `llm_calls`, `task_runs` by `created_at` month; `applications` by hash or year.

## 4. Matching algorithm

### 4.1 Pipeline

```
1. Load master resume (parsed_json + embedding) and preferences
2. Hard filters:   status=active, not expired, location/remote eligibility,
                   employment type, seniority band, excluded companies
3. Candidate recall (hybrid, top N=200):
     a. vector: cosine(resume.embedding, job.embedding)      LIMIT 100
     b. keyword: ts_rank(search_tsv, query_from_resume)      LIMIT 100
     c. union + dedupe by job_id, keep per-signal scores
4. Deterministic scoring on up to 100 candidates
5. LLM rerank: top 40 by deterministic score, batched 10/call
6. Persist top 50 matches with score components + rationale
7. Emit matches.ready; notify if above user threshold
```

### 4.2 Composite score

```
base = 0.40 * semantic      (cosine → 0..100)
     + 0.25 * skill_match   (weighted required/preferred skill coverage)
     + 0.15 * experience    (years & seniority alignment)
     + 0.10 * location      (remote preference, city/country)
     + 0.10 * recency       (exp decay, 14-day half-life)

final = round(0.8 * base + 0.2 * llm_score, 2)       # when LLM available
final = base                                         # deterministic fallback
```

- **Skill match:** normalize skill synonyms (`js`→`javascript`, `postgres`→`postgresql`), extract required vs preferred from the description via regex/dictionary first, LLM only when ambiguous. Coverage = matched/required, penalize missing must-haves.
- **Experience:** parse required years ("5+ years"); score 100 if within band, decay outside; seniority mismatch (e.g., junior applying to principal) caps the score at 40.
- **Location:** remote role + remote pref = 100; onsite mismatch = 0 (and skipped by hard filter unless user opts in); hybrid partial.
- **Recency:** `100 * 0.5 ** (age_days / 14)`.
- **LLM rerank** returns `{score 0..100, must_have_hits[], missing_skills[], strengths[<=4], concerns[<=3], summary}`; clamp adjustment to ±20 points around base to prevent model drift dominating deterministic signals.

### 4.3 Explainability and feedback

- Persist all components; API returns `breakdown` + rationale.
- User feedback (`saved`, `dismissed`, `applied`) stored on `matches.status`; weekly offline job computes per-user weight adjustments (start simple: global weights; later per-user learning-to-rank).
- `model_version` = `scoring-v1+prompt-v3` so results are reproducible and A/B-able.

### 4.4 Incremental matching

- On new job ingest: only match active users whose preferences overlap (country/remote/title keywords) — a `job_candidates` staging query, not a full scan.
- On profile/resume/preference change: full rerun for that user (debounced 30 s).
- On saved search: match within that search's filters and mutate `saved_search.last_run_at`.

## 5. Generation pipeline (tailored resume / cover letter)

### 5.1 Steps

```
request → validate ownership + quota → compute idempotency key
        → insert generation(queued) → enqueue high queue → 202 {id}

worker:
1. Load master ParsedResume + JobDetail + match rationale
2. Build prompt: facts block (master only) + job block (untrusted) + template rules
3. LLM → TailoredResume JSON   (no new employers/dates/degrees allowed)
4. Factuality validation:
     - every experience entry must reference a master entry (company+title+dates)
     - every skill must exist in master skills or be clearly framed as learning
     - no invented metrics; rewritten bullets must trace to a source bullet
     → on failure: 1 repair attempt with violation list; else fail task
5. Persist output_json + validation report
6. Render HTML (Jinja2) → PDF (WeasyPrint) → S3
7. Update generation(succeeded, pdf_key) → emit generation.succeeded
```

### 5.2 Output schema (tailored resume)

```json
{
  "headline": "",
  "summary": "",
  "skills": {"core": [], "additional": []},
  "experience": [{"source_index": 0, "company": "", "title": "", "start": "", "end": "", "bullets": ["..."]}],
  "education": [{"source_index": 0, "institution": "", "degree": ""}],
  "projects": [{"source_index": 0, "name": "", "bullets": []}],
  "keyword_coverage": {"matched": ["fastapi"], "missing": ["kafka"]},
  "change_log": [{"section": "experience", "index": 0, "change": "rephrased"}]
}
```

### 5.3 Rendering

- Template per style (`classic`, `modern`, `compact`) — ATS-friendly: single column, standard headings, no tables/graphics for text content, embedded fonts.
- Sanitized HTML → PDF; deterministic layout independent of LLM output.
- Store `pdf_key` and keep `output_json` so re-render needs no LLM call.
- Diff view compares master → tailored sections and highlights rewrites.

### 5.4 Cost controls

- Idempotency key prevents duplicate spend on double-clicks/retries.
- Content cache keyed by `(resume_hash, job_hash, prompt_version, style)`.
- Empty/weak-match guard: warn before generating below a score threshold.
- Per-user monthly generation quota (`usage_ledger`); soft-limit prompt, hard-limit 402/403 with upgrade path.

## 6. Background task contracts

| Task | Queue | Payload | Retries | Idempotency | Emits |
|---|---|---|---|---|---|
| `parse_resume` | default | `{resume_id, correlation_id}` | 3, backoff 30s·2ⁿ | status guard + content hash | `resume.parsed`, `resume.failed` |
| `embed_resume` | default | `{resume_id}` | 3 | upsert embedding | — |
| `run_matching_agent` | default | `{user_id, resume_id, reason, correlation_id}` | 3 | replaces match rows; debounce key | `matches.ready` |
| `generate_tailored_resume` | high | `{generation_id}` | 3 (non-retryable on validation) | `generations.idempotency_key` | `generation.succeeded/failed` |
| `generate_cover_letter` | high | `{generation_id}` | 3 | same | `generation.succeeded/failed` |
| `render_pdf` | high | `{generation_id}` | 3 | re-render safe | same |
| `create_batch` | default | `{batch_id}` | 3 | item uniqueness | `batch.created` |
| `generate_batch_item` | high | `{batch_item_id}` | 3 | generation idempotency key | `batch.item_progress` |
| `apply_batch_item` | agent | `{batch_item_id, attempt_id}` | 3 | `(user, job, resume_version)` | `batch.item_progress`, `batch.handoff_required` |
| `resume_after_handoff` | agent | `{attempt_id}` | 3 | attempt state guard | same |
| `finalize_batch` | default | `{batch_id}` | 3 | batch status guard | `batch.completed` |
| `health_check_adapters` | low (cron) | `{}` | 1 | mark degraded | `adapter.health_changed` |
| `purge_portal_sessions` | low (cron) | `{}` | 1 | TTL + revoke | — |
| `ingest_source` | low | `{source_id, cursor?}` | 3 | per-source lock; upsert by natural key | `jobs.ingested` |
| `embed_jobs_batch` | low | `{job_ids[]}` | 3 | upsert | — |
| `expire_stale_jobs` | low (cron) | `{older_than_days}` | 1 | set status | — |
| `send_digest` | low (cron) | `{kind}` | 3 | per-user-per-day guard | — |
| `purge_deleted` | low (cron) | `{}` | 1 | hard-delete + S3/vault purge | — |

**Handler shape**
```python
async def parse_resume(ctx, resume_id: str, correlation_id: str) -> None:
    run = await task_runs.start("parse_resume", correlation_id, {"resume_id": resume_id})
    try:
        await ResumeService(ctx["db"], ctx["storage"], ctx["llm"]).parse(UUID(resume_id))
        await run.succeed()
    except NonRetryable as e:
        await run.dead(str(e)); raise
    except Exception as e:
        await run.fail(e)
        raise            # ARQ retries up to max_tries
```

- ARQ settings: `max_tries=3`, `job_timeout` per task (parse 300 s, match 900 s, generation 600 s, ingest 600 s, browser apply 900 s + handoff wait), `keep_result=3600`.
- Distributed lock per source (`SET NX EX`) to avoid overlapping ingests.
- Browser tasks take a per-user-per-domain semaphore (`sem:apply:{domain}:{user_id}`) and never run more than one attempt for the same domain concurrently.
- DLQ: `dead` rows in `task_runs` + copy in `dlq` list; admin replay endpoint re-enqueues.

## 7. Progress events (SSE + Redis)

**Event envelope**
```json
{
  "id": "1734-0",
  "type": "generation.progress",
  "task_id": "uuid",
  "correlation_id": "uuid",
  "at": "2026-01-01T10:00:00Z",
  "data": {"stage": "rendering_pdf", "percent": 80, "job_id": "uuid"}
}
```

- Redis channel: `user:{user_id}:events`; also `XADD user:{user_id}:stream` with `MAXLEN ~ 1000` for `Last-Event-ID` replay.
- API `GET /api/v1/notifications/stream` sets `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`; heartbeat `: ping` every 20 s; disconnect after 15 min and client reconnects.
- Only persist user-meaningful events in `notifications`; high-frequency progress stays ephemeral.
- Client: `EventSource` with typed event handlers; on error, exponential reconnect + fallback `GET /tasks/{id}` polling every 3 s for active tasks.

**Agent/batch event types**
```
task.queued | task.progress | task.failed
resume.parsed | matches.ready
generation.succeeded | generation.failed
batch.started | batch.progress | batch.item_progress
batch.handoff_required | batch.paused | batch.completed
apply.submitted | apply.failed
memory.updated | consent.recorded
```

Batch item stages are mapped to user-facing messages by the frontend; never show raw adapter selectors or provider errors.

## 8. Caching strategy

| Key | TTL | Invalidate |
|---|---|---|
| `job:{id}` | 10 min | on job update |
| `search:{filters_hash}` | 2 min | time-based |
| `match_summary:{user_id}` | 5 min | after match run / feedback |
| `user_profile:{id}` | 10 min | on profile update |
| `user_memory:{user_id}` | 5 min | on any fact/answer write |
| `answer_match:{user_id}:{question_hash}` | 24 h | on answer update |
| `embedding:{content_hash}` | 30 days | — |
| `llm:{prompt_hash}:{model}` | 7 days | prompt version bump |
| `source_health:{source_id}` | 60 s | on ingest |
| `adapter_health:{adapter_id}` | 60 s | on health check |

Rules: cache-aside; never cache portal credentials, OTPs, or secrets; invalidate on write inside the same transaction's post-commit hook; stampede protection via Redis lock.

## 9. Error model

```json
{
  "error": {
    "code": "RESUME_PARSE_FAILED",
    "message": "We couldn't read this PDF. Try a text-based PDF or DOCX.",
    "details": {"task_id": "..."},
    "request_id": "..."
  }
}
```

- Stable machine codes (`VALIDATION_ERROR`, `UNAUTHORIZED`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `RATE_LIMITED`, `QUOTA_EXCEEDED`, `UPSTREAM_UNAVAILABLE`, `TASK_FAILED`).
- HTTP mapping: 400/401/403/404/409/422/429/402/503.
- Never leak provider errors/PII; log full detail with `request_id`.

## 10. Configuration (env)

```ini
# core
ENV=dev
API_BASE_URL=http://localhost:8000
FRONTEND_ORIGIN=http://localhost:5173
SECRET_KEY=...
ACCESS_TOKEN_TTL=900
REFRESH_TOKEN_TTL=2592000

# data
DATABASE_URL=postgresql+asyncpg://...
REDIS_URL=redis://localhost:6379/0
S3_ENDPOINT=http://localhost:9000
S3_BUCKET=myjobportal
S3_REGION=us-east-1
S3_ACCESS_KEY=...
S3_SECRET_KEY=...
SIGNED_URL_TTL=900

# queue
ARQ_MAX_TRIES=3
WORKER_QUEUES=high,default,low,agent
WORKER_CONCURRENCY=8
AGENT_WORKER_CONCURRENCY=2
BATCH_MAX_ITEMS=25
BATCH_HARD_CAP=50
APPLY_DOMAIN_CONCURRENCY=1

# ai
LLM_PRIMARY=openai
LLM_FALLBACK=anthropic
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_DIM=1536
LLM_MONTHLY_BUDGET_USD=...
LLM_BATCH_BUDGET_USD=...

# browser automation / portals
BROWSER_PROVIDER=browserbase          # browserbase | steel | self_hosted
BROWSER_PROJECT_ID=...
BROWSER_API_KEY=...
PORTAL_ALLOWLIST=greenhouse.io,lever.co,ashbyhq.com,workable.com
PORTAL_ACCOUNT_CREATION=false         # per-adapter consent still required
PORTAL_HANDOFF_TTL_SECONDS=1800
PORTAL_SESSION_TTL_SECONDS=86400

# secrets vault
VAULT_PROVIDER=aws_kms                # aws_kms | vault | local_dev
VAULT_KEY_ID=...
VAULT_LOCAL_KEY=...                   # dev only, never committed

# integrations
JOB_SOURCES=adzuna,jooble,remoteok,remotive,foundit
REGION_DEFAULT=both                   # india | international | both
ADZUNA_APP_ID=...
ADZUNA_APP_KEY=...
RESEND_API_KEY=...

# flags
FEATURE_AUTO_APPLY=false
FEATURE_ACCOUNT_CREATION=false
FEATURE_SAVED_SEARCH_ALERTS=true
FEATURE_AGENT_MEMORY=true
```

Secrets from a secret manager in staging/prod; `pydantic-settings` validates on startup; missing critical vars fail fast. `PORTAL_ALLOWLIST` is a hard gate — an empty list disables all browser automation.

## 11. Frontend architecture

```
src/
├── app/            router, providers (QueryClient, Auth, Theme), layout
├── features/
│   ├── auth/       login, signup, verify, reset
│   ├── onboarding/ upload, parse progress, profile confirm, preferences
│   ├── resumes/    master view/edit, versions, diff, download
│   ├── jobs/       search, region toggle, filters, detail, saved
│   ├── matches/    list, score breakdown, evidence, bulk selection
│   ├── batches/    preflight summary, start/pause/cancel, per-item stages, handoff
│   ├── portals/    allowlist, connect/revoke accounts, consent
│   ├── memory/     facts, answers, provenance, forget, export
│   ├── generation/ request, task progress, preview, edit, download
│   ├── applications/ board/list, timeline, reminders
│   └── notifications/ bell, toast, preferences
├── components/ui/  button, dialog, table, skeleton, progress, ...
└── lib/            api.ts (typed fetch), sse.ts, queryKeys.ts, auth.ts
```

**Conventions**
- Server state in TanStack Query; query keys like `['matches', filters]`, `['generation', id]`, `['batch', id]`; invalidate on SSE events.
- Optimistic updates for save/dismiss/status changes with rollback.
- Upload: direct PUT to presigned URL when large; API returns resume id then subscribe to task.
- SSE hook `useUserEvents()` mounted once at app root, dispatching to Query cache + toasts; batch stream can be a dedicated `EventSource`.
- Bulk selection: "select all" resolves server-side against current filters; UI shows the resolved count and preflight exclusions before enabling Start.
- Batch progress: a virtualized per-job list with stage chips + aggregate counters; **never fabricate a percentage** — show finished/total and indeterminate activity for in-flight items.
- Handoff: modal with reason, secure live-view link, OTP input (never stored client-side beyond submit), and a clear "we will never submit without you" message.
- Portal consent: first-use dialog lists domain, what the agent will do, what it stores, and a revoke option.
- Memory: provenance badges ("from resume", "you confirmed", "used 3 times"), inline edit, delete/forget.
- Auth: access token in memory, refresh token in httpOnly cookie or secure storage per chosen flow; Axios interceptor for 401→refresh→retry (single-flight).
- Route guards by auth state; lazy-loaded routes; error boundaries per feature.
- Accessibility: focus management, aria-live for async progress, keyboard-accessible tables, no color-only stage states.
- Forms: React Hook Form + Zod schemas mirroring backend; server validation errors mapped to fields.

## 12. Testing strategy

| Level | Tool | Coverage |
|---|---|---|
| Unit | pytest | services, scoring math, parsers, validators, claim checks |
| Integration | pytest + testcontainers (Postgres, Redis, MinIO) | repositories, endpoints, task handlers with fake LLM |
| Contract | schemathesis / OpenAPI | request/response conformance |
| LLM evals | pytest golden set | parse accuracy, score bands, **unsupported claims = 0**, fabricated entities = 0 |
| Adapter fixtures | pytest + recorded DOM snapshots | field mapping, success detection, drift handling |
| Agent policy | pytest | allowlist enforcement, egress guard, idempotency, consent gates |
| Frontend unit | Vitest + Testing Library | hooks, components, form validation, batch stage rendering |
| E2E | Playwright | signup→upload→match→tailor→batch apply (dry-run adapter) |
| Load | k6 | read endpoints, upload bursts, queue throughput, batch fan-out |
| Security | dependency scan, SAST, authz tests | IDOR/tenant isolation, rate limits |

**CI gates:** ruff + mypy + pytest; eslint + tsc + vitest + build; OpenAPI diff check; migration up/down; Docker build; LLM evals on prompt changes (tagged).

## 13. Key sequence diagrams

### 13.1 Upload → parse → match

```mermaid
sequenceDiagram
  participant U as User
  participant SPA
  participant API
  participant S3
  participant Q as Queue
  participant W as Worker
  participant PG as Postgres
  participant R as Redis

  U->>SPA: upload resume
  SPA->>API: POST /resumes (multipart)
  API->>S3: put object
  API->>PG: insert resume(pending)
  API->>Q: enqueue parse_resume
  API-->>SPA: 202 {resume_id, task_id}
  SPA->>API: GET /notifications/stream
  API->>R: SUBSCRIBE user:{id}:events
  W->>PG: load resume
  W->>S3: get object
  W->>W: extract text + LLM parse
  W->>PG: save parsed_json + embedding
  W->>R: PUBLISH resume.parsed
  W->>Q: enqueue run_matching_agent
  R-->>API: event
  API-->>SPA: SSE resume.parsed
  W->>W: hybrid retrieval + scoring
  W->>PG: upsert matches
  W->>R: PUBLISH matches.ready
  API-->>SPA: SSE matches.ready
  SPA->>API: GET /matches
  API->>PG: query matches + jobs
  API-->>SPA: ranked matches
```

### 13.2 Tailor → render → apply

```mermaid
sequenceDiagram
  participant U as User
  participant SPA
  participant API
  participant Q as high queue
  participant W as Worker
  participant LLM
  participant S3
  participant PG

  U->>SPA: click Tailor resume
  SPA->>API: POST /generations {job_id, type}
  API->>PG: insert generation(queued) [idempotency]
  API->>Q: enqueue generate_tailored_resume
  API-->>SPA: 202 {generation_id}
  W->>PG: load resume + job + match
  W->>LLM: author TailoredResume (JSON)
  LLM-->>W: content
  W->>W: factuality validation (repair if needed)
  W->>W: render HTML → PDF
  W->>S3: put PDF
  W->>PG: update generation(succeeded, pdf_key)
  W->>Q: enqueue event
  SPA->>API: GET /generations/{id}
  API-->>SPA: succeeded + preview + diff
  U->>SPA: confirm apply
  SPA->>API: POST /applications {job_id, generation_id}
  API->>PG: insert application(submitted) + event
  API-->>SPA: 201
```

### 13.3 One-click batch apply (selected/all)

```mermaid
sequenceDiagram
  participant U as User
  participant SPA
  participant API
  participant PG as Postgres
  participant Q as Queue
  participant GEN as Generation worker
  participant AG as Browser worker
  participant VAULT as Vault
  participant PORTAL as ATS portal
  participant R as Redis/SSE

  U->>SPA: select all/selected + click Start
  SPA->>API: POST /batches {resume_id, selection, options}
  API->>PG: preflight (expired/applied/dismissed, caps, quota)
  API->>PG: insert batch + batch_items(queued)
  API-->>SPA: 202 {batch_id, counts, estimated_cost}
  SPA->>API: GET /batches/{id}/stream
  API->>R: SUBSCRIBE batch events
  API->>Q: enqueue create_batch / generate items
  GEN->>PG: load facts + job
  GEN->>GEN: author + validate + render PDF
  GEN->>PG: update item (rendering → prepared)
  GEN->>R: PUBLISH batch.item_progress
  AG->>PG: load item + adapter
  AG->>VAULT: decrypt session/credential
  AG->>PORTAL: open, authenticate/create account, fill
  alt human required
    AG->>R: PUBLISH batch.handoff_required
    R-->>SPA: SSE (Waiting for you)
    U->>API: POST handoff (OTP/CAPTCHA/answer)
    API->>AG: resume attempt
  end
  AG->>PORTAL: submit
  AG->>PG: application(submitted) + evidence
  AG->>R: PUBLISH batch.progress
  API->>PG: finalize counts
  API->>R: PUBLISH batch.completed
  R-->>SPA: SSE completed + per-item results
```

## 14. Implementation notes / gotchas

- Use `asyncpg` + SQLAlchemy async sessions; one session per request/task; never share across tasks.
- Set statement timeouts for search queries; cap `LIMIT` and page size (max 100).
- JSONB schema versioning: store `schema_version` alongside `parsed_json`/`output_json` for migrations.
- Timezone: store `timestamptz`; render in user timezone.
- IDs are UUIDs in APIs (never expose bigserial).
- LLM output: strip markdown fences, parse JSON, validate; never `eval`.
- File names: never trust client filename for storage keys; store sanitized display name separately.
- Uploads: stream to S3 with size cap enforced during read; virus scan hook (optional ClamAV phase 3).
- Job description HTML: sanitize with allowlist before display; store raw separately.
- Email links must be signed and single-use for verify/reset.
- Currency/salary parsing is messy; store raw range text in `jobs` config if unparseable and display as-is.
- Deletion: soft-delete immediately (hide), hard-delete + S3 purge via scheduled task; cascade FKs handle related rows.
- Agent: never pass a user's API token to the browser worker; issue a scoped `apply_session` token bound to one attempt.
- Agent: navigation is blocked unless the target domain has an enabled adapter; check after every redirect.
- Agent: never store OTPs, CAPTCHA tokens, or raw credentials in logs, analytics, or the LLM context.
- Agent: re-check the pre-submit checklist immediately before the submit click, not only at attempt start.
- Agent: treat a missing confirmation signal as failure, never as success.
- Memory: only `confirmed_at != null` facts may enter generation or form filling; proposed facts are drafts.
- Memory: vector search must carry `user_id` in the query itself; RLS is a backstop, not the primary filter.
- Batch: resolve "select all" server-side at creation time and store the snapshot; do not re-resolve during execution.
- Batch: one in-flight attempt per user per portal domain; parallel generation, serialized application.
- Consent: record the exact version of the portal terms/consent text the user agreed to.
