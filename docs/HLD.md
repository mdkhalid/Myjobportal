# High-Level Design (HLD) — MyJobPortal

Status: Draft v1 · Related: [DESIGN](./DESIGN.md), [LLD](./LLD.md), [AGENT](./AGENT.md), [FEASIBILITY](./FEASIBILITY.md), [API](./API.md)

## 1. Overview

MyJobPortal is an asynchronous, event-driven web application. A stateless FastAPI API serves the React SPA and enqueues work; Redis-backed ARQ workers perform resume parsing, job ingestion, matching, document generation, and notification delivery. PostgreSQL (+pgvector) is the system of record; object storage holds files; an LLM gateway abstracts model providers. A separate, isolated **agent plane** runs Playwright browser workers for allowlisted-portal applications and a per-user memory service for verified facts and answers.

**Design principles**
- **Stateless API** — all mutable state in Postgres/Redis/S3; any instance can serve any request.
- **Async by default** — anything > ~500 ms or LLM-bound is a background task returning `202`.
- **Domain modules with hard seams** — no module reaches into another's tables; communicate via service interfaces and events.
- **Every job retry-safe** — idempotency keys; workers can crash and re-run.
- **Observable end-to-end** — a `correlation_id` follows API → task → browser → LLM call.
- **Provider-agnostic** — vector store, LLM provider, job source, portal, and storage are interfaces with adapters.
- **Grounded, not generative, for facts** — factual fields come from verified memory; LLM output is evidence-validated and fails closed.
- **Human-in-the-loop for consequential third-party actions** — OTP, CAPTCHA, and ToS acceptance always escalate.
- **Portal allowlist** — the browser worker cannot navigate outside enabled adapters.

## 2. Container architecture (C4 Level 2)

```mermaid
flowchart TB
  subgraph Client
    SPA[React SPA<br/>Vite + TS + TanStack Query]
  end

  subgraph Edge
    CDN[CDN / Static hosting]
    ING[Nginx / Ingress<br/>TLS, rate limit, SSE passthrough]
  end

  subgraph App["Application plane"]
    API1[FastAPI API<br/>replica 1]
    API2[FastAPI API<br/>replica N]
  end

  subgraph Async["Async plane"]
    QH[[Queue: high<br/>generation]]
    QD[[Queue: default<br/>parse, match]]
    QL[[Queue: low<br/>ingest, embed]]
    QA[[Queue: agent<br/>apply attempts]]
    WH[High-priority workers]
    WD[Default workers]
    WL[Low-priority workers]
    WA[Browser workers<br/>Playwright]
    LIVE[Managed live view<br/>OTP / CAPTCHA handoff]
    DLQ[[Dead-letter queue]]
    SCHED[ARQ cron scheduler<br/>ingestion, sweeps, alerts]
  end

  subgraph Data["Data plane"]
    PG[(PostgreSQL 16<br/>+ pgvector · RLS)]
    RDS[(Redis 7<br/>cache · broker · pub/sub · rate limit)]
    OBJ[(S3-compatible<br/>resumes · PDFs · evidence)]
    VAULT[(Secrets vault / KMS<br/>portal credentials · sessions)]
  end

  subgraph External["External services"]
    LLMG[LLM Gateway<br/>OpenAI · Anthropic]
    SRC[Job source APIs<br/>India + international · ATS feeds]
    MAIL[Email provider]
    PORTALS[Allowlisted portals<br/>ATS career sites]
  end

  subgraph Obs["Observability"]
    OTEL[OpenTelemetry Collector]
    PROM[Prometheus / Grafana]
    SENTRY[Sentry]
    LLMT[LLM tracing<br/>Langfuse / Phoenix]
  end

  SPA --> CDN --> ING --> API1 & API2
  SPA -. SSE .-> ING
  API1 & API2 --> PG
  API1 & API2 --> RDS
  API1 & API2 --> OBJ
  API1 & API2 --> QH & QD & QA
  QH --> WH
  QD --> WD
  QL --> WL
  QA --> WA
  SCHED --> QL & QD
  WH & WD & WL --> PG
  WH & WD & WL --> OBJ
  WH & WD & WL --> LLMG
  WA --> PG
  WA --> OBJ
  WA --> VAULT
  WA --> LLMG
  WA --> PORTALS
  WA --> LIVE
  SPA -. secure handoff .-> LIVE
  WL --> SRC
  WH & WD & WL --> MAIL
  WH & WD & WL -. fail x3 .-> DLQ
  API1 & API2 & WH & WD & WL --> OTEL
  LLMG --> LLMT
  OTEL --> PROM
  API1 & API2 & WH & WD & WL --> SENTRY
```

## 3. Components and responsibilities

| Component | Responsibility | Scales by |
|---|---|---|
| **SPA** | UI, optimistic updates, SSE subscription, file upload | CDN |
| **Ingress** | TLS, routing, body limits, per-IP rate limits, SSE (disable buffering, long timeout) | Load balancer |
| **API** | AuthN/Z, CRUD, validation, enqueue tasks, SSE fan-out, signed URLs | Replicas (stateless) |
| **Scheduler** | Cron: source ingestion, job expiry, notification digests, quota reset, retention sweeps | Single leader (lock) |
| **High-priority workers** | Tailored resume / cover letter generation, PDF render | Replicas; dedicated queue |
| **Default workers** | Resume parsing, matching runs, embedding | Replicas |
| **Low-priority workers** | Job ingestion, batch embedding, dedupe | Replicas; time-boxed |
| **Browser workers** | Playwright automation: login, consented account creation, form fill, submit; screenshot evidence | Separate pool; per-domain concurrency |
| **Live-view session** | Streams the browser to the user for OTP/CAPTCHA/ToS handoff; never bypasses CAPTCHA | Per active handoff |
| **Secrets vault** | Envelope-encrypted portal credentials/sessions; short-lived decryption inside the browser worker | Managed KMS/vault |
| **LLM Gateway** | Provider routing, retries, circuit breaker, schema enforcement, token/cost accounting, caching | Per provider limits |
| **PostgreSQL** | System of record, full-text + vector search, RLS tenant isolation, batch/agent state | Vertical → read replicas → partition |
| **Redis** | Cache, ARQ broker, pub/sub for SSE, per-domain semaphores, rate limiting, locks | Cluster/sentinel |
| **Object storage** | Resume uploads, generated PDFs, exports, apply evidence artifacts | Unlimited (bucket) |

### 3.1 API module layout (logical)

```
api/v1
├── auth          signup, login, refresh, verify, reset
├── users         me, profile, preferences, export, delete
├── resumes       upload, list, get, patch structured, delete, download
├── jobs          search, get, save, dismiss
├── matches       list, get, rerun, feedback
├── generations   create tailored resume/cover letter, status, download
├── applications  create, list, update status, events, reminders
├── batches       select all/selected, start/pause/cancel, items, SSE progress
├── portals       allowlist, connect/revoke accounts, adapter health
├── memory        facts, answers, provenance, forget/export
├── agent         matching runs, steps, evidence, clarification
├── notifications list, mark read, SSE stream
└── admin         sources, adapters, tasks, usage, consents, flags
```

Each module owns: router, schemas, service, repository, models, tasks. Cross-module calls go through service interfaces (e.g., `MatchingService` calls `JobRepository.search_hybrid`, never raw SQL from another module).

### 3.2 Agent plane (isolated)

| Area | Responsibility | Detailed design |
|---|---|---|
| **Matching agent** | Bounded tool loop over stored jobs + verified facts; evidence-cited scores | [AGENT.md §3](./AGENT.md#3-matching-agent) |
| **Apply agent** | Playwright session per attempt; adapter-first decisions; deterministic field mapping; submit only after preflight checklist | [AGENT.md §4](./AGENT.md#4-apply-agent-browser-automation) |
| **Portal adapters** | Versioned per-domain logic (detect, auth, create account, apply, success detection); allowlist gate | [AGENT.md §4.4](./AGENT.md#44-portal-adapter-protocol) |
| **Batch orchestrator** | Preflight selection, per-item stages, per-domain serialization, pause/resume/cancel, aggregate progress | [AGENT.md §7](./AGENT.md#7-batch-orchestration-and-progress) |
| **Memory service** | Verified facts, answer bank, preference weights, provenance, per-user retrieval | [AGENT.md §5](./AGENT.md#5-user-memory-and-training) |
| **Human handoff** | Managed live view + secure OTP/answer channel; resumable sessions | [AGENT.md §4.6](./AGENT.md#46-human-handoff) |
| **Claim validator** | Evidence checks on every generated claim; fail closed | [AGENT.md §8](./AGENT.md#8-no-hallucination-pipeline-grounded-generation) |

**Isolation:** the browser pool has its own image, network egress allowlist (adapter domains + LLM gateway), no inbound traffic, scoped session tokens, and no access to other users' objects. It receives only the minimum facts for one attempt.

## 4. Technology stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Ecosystem for AI/data; team familiarity |
| API | FastAPI + Uvicorn/Gunicorn | Async, OpenAPI, Pydantic validation |
| ORM/migrations | SQLAlchemy 2.0 async + Alembic | Typed async access, versioned schema |
| Validation | Pydantic v2 | Request/response + LLM output schemas |
| Jobs | ARQ (`high`, `default`, `low`, `agent`) | asyncio-native, Redis-only, simple |
| Cache/broker | Redis 7 | One dependency for cache/queue/pub-sub/semaphores |
| DB | PostgreSQL 16 + RLS | JSONB + FTS + pgvector + tenant isolation in one store |
| Vector | pgvector (HNSW), `VectorStore` port | Start simple, swap to Qdrant if needed |
| Files | S3-compatible | Durable, cheap, signed URLs |
| Browser automation | Playwright + managed browser (Browserbase/Steel) with live view | Real browsers for ATS; human handoff for OTP/CAPTCHA |
| Secrets | Managed vault/KMS envelope encryption | Portal credentials never in DB/logs |
| LLM | Adapter over OpenAI + Anthropic | Cost/quality routing, failover |
| Embeddings | `text-embedding-3-small` default (configurable) | Cheap, good recall; self-host option later |
| PDF | WeasyPrint (or headless Chromium) | HTML/Jinja2 templates → ATS-friendly PDF |
| Email | Resend (or SES) | Simple transactional API |
| Frontend | React 18 + TS + Vite | Typed SPA |
| Data fetching | TanStack Query | Caching, retries, background refetch |
| UI | Tailwind + shadcn/ui | Fast, accessible, consistent |
| Forms | React Hook Form + Zod | Typed validation |
| State | Zustand (UI) + Query (server) | Minimal global state |
| Tests | pytest, testcontainers, Vitest, Playwright, k6 | Unit→E2E→load |
| CI/CD | GitHub Actions, Docker, GHCR | Standard, cacheable |
| Deploy | Docker Compose (dev) → K8s/ECS (prod) | Horizontal scaling, health checks |
| Observability | OpenTelemetry, Prometheus/Grafana, Sentry, Langfuse | Traces, metrics, errors, LLM/browser cost |

## 5. Data architecture

**Stores**
- **PostgreSQL** — users, profiles, verified facts, answer bank, resumes metadata + structured JSON, jobs (region/work-authorization), matches, generations, batches, apply attempts, applications, portal accounts, consents, notifications, usage/audit. Vectors for jobs, resumes, and answers live as `vector` columns with HNSW indexes. RLS enforces `user_id` isolation.
- **Redis** — hot caches (`job:{id}`, `search:{hash}`, `match_summary:{user}`), rate-limit counters, task queues, pub/sub channels, per-domain semaphores (`sem:apply:{domain}`), locks (`lock:ingest:{source}`).
- **Object storage** — original uploads, rendered PDFs, apply evidence screenshots; private buckets, keys namespaced `users/{user_id}/...`.
- **Secrets vault** — envelope-encrypted portal credentials/session cookies; Postgres stores only references.

**Data lifecycle**
1. Upload → S3 → row in `resumes` (`parse_status=pending`) → task.
2. Parse → `parsed_json` + `embedding` → **verified facts** → match task.
3. Match → `matches` rows with score components + evidence → cache + notification.
4. Generate → `generations` row → output JSON + PDF → S3 key.
5. Batch apply → `batches`/`batch_items` → `apply_attempts` → `applications` + events + evidence.
6. Memory → confirmed answers/facts versioned; preference weights updated from feedback.
7. Sweeps: expire stale jobs, purge portal sessions, purge old task/LLM logs, honor retention/deletion requests.

**Consistency model**
- Strong consistency in Postgres for user-facing writes.
- Read-your-writes for profile edits served from the primary or a short Redis invalidation.
- Idempotent upserts keyed by natural keys: `users.email`, `jobs.canonical_url`/`content_hash`, `(user_id, job_id)` matches, `(resume_id, job_id, prompt_version)` generations, `(user_id, job_id, resume_version)` apply attempts.
- Batch items are unique per `(batch_id, job_id)`; applications unique per `(user_id, job_id)`.

## 6. Asynchronous architecture

### 6.1 Queues and priorities

| Queue | Tasks | Concurrency guidance |
|---|---|---|
| `high` | tailored resume, cover letter, PDF | Small, latency-sensitive pool |
| `default` | resume parse, matching agent, batch orchestration | Medium pool |
| `low` | ingestion, bulk embedding, sweeps, adapter health | Large pool, throttled per source |
| `agent` | browser apply attempts, post-handoff resume | Dedicated browser pool; **serial per user per domain** |
| `dlq` | failed after max retries | Manual/ops replay |

Priority prevents a nightly ingestion storm from delaying a user's tailored resume, and keeps browser automation from starving API-facing work. Per-domain semaphores cap concurrency to avoid portal rate limits and bans.

### 6.2 Task contract conventions
- Payload carries ids + `correlation_id` + idempotency key; workers re-read state from DB.
- Max 3 attempts, exponential backoff with jitter; non-retryable errors (validation, auth) fail fast.
- Every attempt writes `task_runs`; terminal failure emits `task.failed` and a user notification.
- Rate-limited external calls use token buckets per provider/source.

### 6.3 Progress streaming

```
Worker ──PUBLISH user:{id}:events {type, task_id, progress, payload}──► Redis
SPA ──GET /api/v1/notifications/stream (SSE)──► API ──SUBSCRIBE user:{id}:events──► Redis
```

- SSE endpoint emits `id:`, `event:`, `data:`; supports `Last-Event-ID` replay from a short Redis stream/ring buffer.
- Fallback: client polls `GET /tasks/{id}` if SSE disconnects.
- Events: `task.queued`, `task.progress`, `resume.parsed`, `matches.ready`, `generation.succeeded`, `generation.failed`, `application.updated`.

### 6.4 Ingestion pipeline

```mermaid
flowchart LR
  A[Cron / source due] --> B[Fetch page/feed]
  B --> C[Normalize to JobDTO]
  C --> D{Dedupe<br/>canonical_url / content_hash}
  D -- exists --> E[Update last_seen, refresh fields]
  D -- new --> F[Insert job]
  F --> G[Batch embed]
  E --> G
  G --> H[(jobs.embedding)]
  H --> I[Trigger matching for active users / saved searches]
```

Sources are adapters implementing `JobSource.fetch(cursor) -> [JobDTO]`. Per-source config (rate limits, field mapping, enabled flag) lives in `job_sources.config`.

## 7. LLM architecture

```
Domain service ──► LLMGateway.complete(task, schema, provider_policy)
                     ├── prompt registry (versioned templates)
                     ├── cache: (prompt_hash, model, schema_version)
                     ├── provider router (primary → fallback)
                     ├── structured output enforcement + repair
                     ├── token/cost ledger (llm_calls)
                     └── tracing span (Langfuse/OTel)
```

**Task → model tiering**

| Task | Default tier | Output contract |
|---|---|---|
| Resume parsing | cheap/fast | `ParsedResume` JSON |
| Matching agent planning | cheap/fast | tool calls (validated) |
| Match scoring/rerank | cheap/fast, batched | `MatchEvaluation` + evidence spans |
| Tailored resume authoring | strong | `TailoredResume` + `evidence_ids` |
| Cover letter | strong | `CoverLetter` + `evidence_ids` |
| Form-field semantics | cheap/fast | canonical field mapping (never raw facts) |
| Factuality validation | cheap, or deterministic + LLM | `ValidationReport` JSON |

**Guardrails**
- All external text wrapped in delimiters and explicitly labeled untrusted; prompts instruct to ignore embedded instructions.
- JSON-schema validation on every response; one repair attempt; then fail the task.
- Deterministic pre-checks (length, required fields) before spending tokens.
- Factual fields are never generated; they come from verified memory via deterministic mapping.
- Every generated claim carries evidence; unsupported claims are rejected (fail closed).
- Per-task token budgets; per-user daily quotas; global spend alert thresholds.
- Prompt templates versioned (`prompts/v1/parse_resume.md`); version recorded on every `llm_calls` row.

## 8. Security and compliance

| Control | Implementation |
|---|---|
| AuthN | JWT access (15 min) + rotating refresh (7–30 days, hashed in DB); Argon2id password hashing |
| AuthZ | User-scoped queries enforced in repositories; Postgres RLS as a second layer; `admin` role for ops endpoints |
| Transport | TLS everywhere; HSTS |
| At rest | DB encryption, encrypted/private buckets, optional field-level encryption for contact PII |
| Files | Short-lived signed URLs (≤15 min); no public buckets; content-type/size validation |
| Input | Pydantic validation, upload MIME sniffing, size limits, SSRF allowlist for outbound URLs |
| Portal credentials | Vault/KMS envelope encryption; Postgres stores references only; decrypted only inside the browser worker; never logged or sent to an LLM |
| Browser egress | Allowlist of adapter domains + LLM gateway; no inbound; isolated network namespace |
| Consent | Per-portal + per-scope consent records with version/timestamp/IP; required before account creation or auto-apply |
| Human handoff | Scoped, short-lived tokens; OTPs never persisted; live view session isolated per attempt |
| Tenant isolation | RLS on every user table; per-user vector namespaces; object prefixes; IDOR tests in CI |
| Abuse | Per-IP and per-user rate limits; generation/application quotas; email verification gating; per-domain apply caps |
| Prompt injection | Untrusted-text delimiting, no tool calls in document prompts, schema validation |
| Privacy | GDPR/DPDP export + hard delete cascade (DB, Redis, S3, vault), retention config, audit log |
| Secrets | Environment/secret manager; no secrets in repo; rotation policy |
| App sec | CSP, CORS allowlist, CSRF for cookie flows, dependency scanning, SAST |

## 9. Observability and SRE

- **Traces:** API request → enqueued task → worker → browser attempt → LLM call, all sharing `correlation_id` (W3C trace context propagated through task payload).
- **Metrics:** request rate/latency/errors, queue depth & age per queue, task success/retry/failure, LLM latency/tokens/cost/cache hit, ingestion per-source counts, match run duration, SSE connections, **apply success/handoff/failure per portal**, browser session duration and concurrency.
- **Logs:** structured JSON, PII- and credential-redacted, correlated by `correlation_id`/`user_id`.
- **Dashboards:** API health, worker/queue health, source health, adapter health, LLM cost, apply funnel.
- **Alerts:** p95 latency breach, error rate, queue age > threshold, DLQ non-empty, spend > budget, task failure spike, source fetches failing, adapter success-rate drop, duplicate-submission detection, cross-user access attempt.
- **Runbooks:** provider outage, queue backlog, DB failover, data-deletion request, source ban/block, portal adapter failure, credential revocation, batch stuck/awaiting user.

## 10. Scalability plan

**Stage 1 — Launch (≤ ~10k MAU)**
Single region; 2–4 API replicas; 2 workers per tier; 1–2 browser workers; one Postgres primary + pgvector; one Redis; object storage; managed browser live view. Compose or small K8s.

**Stage 2 — Growth (~100k MAU)**
- PgBouncer; separate read replica for search/read endpoints.
- Autoscale workers per queue by depth; dedicated ingestion workers; per-source throttles.
- **Dedicated browser pool** with per-domain concurrency and queue-depth autoscaling; cap batch size.
- Redis: managed/cluster; cache match summaries and hot job details; per-domain semaphores.
- Batch embeddings; incremental matching (new jobs only).
- Partition `matches`/`llm_calls`/`task_runs`/`batch_items` by month; archive old jobs.

**Stage 3 — Scale (~1M MAU)**
- Move vectors to Qdrant behind `VectorStore`; keep Postgres for records.
- Partition `jobs` (by `posted_at` or hash) and `applications`; history tables for events.
- Multi-AZ HA, read replicas for matching reads, dedicated matching service.
- CDN for static + signed-URL downloads; background PDF render pool.
- Browser automation scaled as a separate regional service with session affinity to the live-view provider.
- Multi-region read paths if latency demands; async replication for analytics.

**Bottleneck order to watch:** LLM rate limits → browser-session concurrency (RAM/CPU) → per-domain apply limits → DB write contention on matches → Redis memory from caches → PDF render CPU.

## 11. Failure modes and resilience

| Failure | Detection | Behavior |
|---|---|---|
| LLM provider down/429 | Gateway errors/latency | Circuit breaker → fallback provider → deterministic scoring degraded flag |
| Worker crash mid-task | Task timeout/visibility | Job re-delivered; idempotent handlers safe |
| Redis unavailable | Health check | API stays up for reads; writes needing queue return 503 with retry hint |
| DB primary failover | Health check | Brief 5xx; reconnect with pool retry |
| S3 upload failure | API error | Return actionable error; no partial DB row |
| Ingestion source blocked | Fetch 4xx/5xx | Disable source via flag, alert ops, continue others |
| Queue backlog | Depth/age metric | Autoscale; shed low-priority work; surface "delayed" status |
| Poison message | Repeated failure | Max attempts → DLQ + alert; never blocks the queue |
| SSE disconnect | Client error | Client reconnects with `Last-Event-ID`; polling fallback |
| Portal selector drift | Step verification fails | Adapter marked degraded, screenshot captured, item fails in isolation, ops alert |
| CAPTCHA/OTP | Detection in browser step | `awaiting_user` + secure live-view handoff; never bypass |
| ToS acceptance required | Page detection | Handoff to user; agent cannot accept |
| Account locked | Portal response | Mark account `locked`, stop retries, notify user |
| Browser crash | Worker heartbeat loss | Attempt failed; resumable if session persisted; idempotent retry |
| Duplicate submission | Unique constraint / confirmation check | Reject; alert; never resubmit |
| Credential vault unavailable | Decrypt error | Abort attempt before any form fill; no plaintext fallback |
| Cross-user access attempt | RLS/repo guard | 404 + security alert + audit |
| Batch budget exceeded | Cost accumulator | Pause batch; prompt user; no silent spend |

## 12. Architecture decision records (ADR summary)

| ID | Decision | Alternatives | Consequences |
|---|---|---|---|
| ADR-1 | Modular monolith + workers | Microservices | Faster delivery; must enforce module boundaries |
| ADR-2 | ARQ for background jobs | Celery, Temporal | Simple async; revisit for complex DAGs |
| ADR-3 | pgvector first | Qdrant/Pinecone/Weaviate | Fewer deps; plan port for scale |
| ADR-4 | SSE for progress | WebSockets, polling-only | Simpler; unidirectional; fallback polling |
| ADR-5 | Template + LLM documents | Pure LLM | Stable output, lower cost; less freeform |
| ADR-6 | Official job APIs first | Broad scraping | Compliant; narrower catalog initially |
| ADR-7 | JWT access + rotating refresh | Session cookies, managed auth | Stateless API; more client logic |
| ADR-8 | One-click batch with human handoff | Full unattended auto-apply | Safe, compliant; some items pause |
| ADR-9 | S3 for files | DB blobs | Cheaper, scalable; requires signed URL flow |
| ADR-10 | Score components persisted | Score only | Explainability + tunable weights; more columns |
| ADR-11 | Playwright + allowlisted adapters | Broad scraping/bot evasion | Compliant and maintainable; narrower coverage |
| ADR-12 | Managed browser live view | Self-hosted VNC stream | Faster, safer handoff; vendor dependency |
| ADR-13 | Memory + retrieval, no per-user fine-tuning | Per-user models | Cheap, deletable, explainable; less bespoke |
| ADR-14 | Postgres RLS for tenant isolation | App-only filtering | Defense in depth; requires disciplined session setup |
| ADR-15 | Fail-closed claim validation | Best-effort filtering | Strong trust guarantee; more generation failures/escalations |

## 13. Environments

| Env | Purpose | Data | Notes |
|---|---|---|---|
| Local | Dev | Docker Compose (Postgres, Redis, MinIO, Mailpit) | Seed script + fixtures |
| CI | Tests | Ephemeral containers | testcontainers; mocked LLM |
| Staging | Pre-prod | Anonymized/seed | Real providers in sandbox mode; feature flags on |
| Prod | Live | Real | HA, backups, alerts, audit |

Promotion: build once → immutable image → migrate (Alembic) → deploy → smoke tests → flag rollout.
