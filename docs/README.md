# MyJobPortal — Documentation Index

AI-assisted job search platform: upload a resume once, get matched to jobs from multiple sources, generate a tailored resume per job, and apply — with all heavy work running asynchronously in the background.

## Document map

| Document | Purpose | Audience |
|---|---|---|
| [DESIGN.md](./DESIGN.md) | Product design: vision, personas, journeys, scope, NFRs, risks, recommendations | Product, Eng, Design |
| [HLD.md](./HLD.md) | High-level design: C4 architecture, components, stack, deployment, scaling, security | Architects, Backend, DevOps |
| [LLD.md](./LLD.md) | Low-level design: modules, DB schema, task contracts, algorithms, sequences, FE structure | Backend, Frontend |
| [AGENT.md](./AGENT.md) | Agent subsystem: matching agent, browser apply agent, portal adapters, memory, batch apply, no-fabrication pipeline | Backend, AI, QA |
| [FEASIBILITY.md](./FEASIBILITY.md) | Honest feasibility of agentic apply, account creation, zero-hallucination, global sourcing | Product, Eng, Legal |
| [API.md](./API.md) | REST + SSE contract, auth, errors, pagination, rate limits | Backend, Frontend, QA |
| [FEATURES.md](./FEATURES.md) | Feature catalog with IDs, priorities, acceptance criteria, phase mapping | Product, QA, Eng |
| [PHASES.md](./PHASES.md) | Phase-wise delivery plan, deliverables, exit criteria, dependencies | Everyone |

Suggested reading order: `README → DESIGN → FEASIBILITY → HLD → LLD → AGENT → API → FEATURES → PHASES`.

## What the product does

```
Resume upload ──► Parse + structure (LLM) ──► Verified facts + embedding
                                                      │
                                        ┌─────────────┴─────────────┐
                                        ▼                           ▼
                              Job sources (India +           Per-user memory:
                              international APIs/RSS/ATS)    facts, answers,
                                        │                    preferences
                              Normalize ──► Dedupe ──► Embed ──► Job index
                                                      │
                                                      ▼
                                    Matching agent: hybrid recall + evidence-checked scoring
                                                      │
                                      Match list with % fit + cited explanation
                                                      │
                          User selects all / selected ──► Batch: tailored resume per job
                                                      │
                                       Validated PDF ──► Apply agent (allowlisted portals)
                                                      │
                              Auto-fill + auto-submit; human handoff for OTP/CAPTCHA/ToS
                                                      │
                                       Live per-job progress + application tracker
```

Every long operation returns `202 Accepted` with a task id; progress is streamed to the UI over SSE and mirrored by email/in-app notifications. Browser automation runs in a separate isolated worker pool and only on adapter-allowlisted domains.

## Core architectural decisions

| Area | Decision | Rationale |
|---|---|---|
| Shape | **Modular monolith + separate worker pool** | Fast to build, clear domain boundaries, workers scale independently; split into services only when a module's load profile demands it |
| Backend | Python 3.12 + FastAPI + SQLAlchemy 2.0 (async) + Pydantic v2 + Alembic | Async-native, typed, fast iteration |
| Frontend | React 18 + TypeScript + Vite + TanStack Query + Tailwind + shadcn/ui | Typed SPA, strong server-state tooling |
| Primary DB | PostgreSQL 16 | Transactional source of truth; JSONB for flexible resume sections |
| Vector store | **pgvector** (HNSW) behind a `VectorStore` interface; Qdrant later if needed | Requirement is a vector DB; pgvector avoids a second datastore at MVP scale and is swappable |
| Cache / broker / pub-sub | Redis 7 | One dependency covers caching, rate limits, queue broker, and progress events |
| Background jobs | **ARQ** (asyncio-native, Redis-only) with separate worker tiers | Matches FastAPI's event loop, simple ops; Celery/Temporal are drop-in later if DAGs/durable workflows become necessary |
| Files | S3-compatible object storage (MinIO dev, S3/R2 prod) + signed URLs | Resumes/PDFs never live in the DB |
| LLM | Provider-agnostic gateway (LiteLLM-style adapter): OpenAI + Anthropic, cheap model for extraction/scoring, stronger model for authoring | Avoid lock-in; control cost per task |
| Progress | SSE over Redis pub/sub | One-way server→client, simpler than WebSockets, works through proxies |
| Deployment | Docker Compose (dev) → Kubernetes or ECS (prod); GitHub Actions CI/CD | Horizontal scaling for API and each worker tier |
| Apply automation | Playwright in an isolated `agent` worker pool + managed live-view for human handoff; **allowlisted portals only** | Account creation and CAPTCHA/OTP need real browsers and human escalation |
| Per-user memory | Verified fact store + answer bank + preference learning; **no per-user fine-tuning** | Cheap, deletable, explainable, privacy-safe |
| No-fabrication | Deterministic facts + evidence-validated LLM output + fail-closed | "No unverified claim leaves the system" is enforceable; absolute zero LLM error is not |
| Batch apply | Parent batch + per-item stage machine, serial per portal domain | One click, live progress, no duplicate submissions |

## Top recommendations (better ideas)

These are detailed in [DESIGN.md §11](./DESIGN.md#11-recommendations--better-ideas). Summary:

1. **Modular monolith first** — don't build microservices on day one; keep module seams clean so extraction is cheap.
2. **pgvector now, Qdrant later** — implement a `VectorStore` port so the migration is a config change, not a rewrite.
3. **Source jobs legally** — official APIs (Adzuna, Jooble, Arbeitnow, RemoteOK, Greenhouse/Lever/Ashby boards) and RSS before any scraping. Scraping ToS-restricted portals is a business risk, not just a technical one.
4. **One-click batch apply, not "apply everywhere"** — generate per job and auto-apply on allowlisted ATS portals with per-portal consent. OTP/CAPTCHA/ToS always hand off to the user; unattended scheduling is a later phase.
5. **Hybrid matching with explainable scores** — BM25 + vector prefilter, LLM rerank on top-K, store the score breakdown so users see *why* a job matched.
6. **Template + LLM, not LLM-alone, for resumes** — deterministic layout/rendering, LLM only rewrites content; a factuality validator rejects fabricated claims.
7. **Cost governance from day one** — prompt/response caching, batch embeddings, model tiering, per-user quotas, token accounting per task.
8. **Versioned prompts + evaluation harness** — golden resume/job set, prompt version in every LLM record, regression tests in CI.
9. **Privacy by design** — encrypted object storage, short-lived signed URLs, retention policy, GDPR export/delete, audit log.
10. **Differentiator: application CRM** — tracker, follow-up reminders, resume diffs, skill-gap insights, saved searches with alerts.
11. **Treat job descriptions as untrusted input** — prompt-injection defenses + schema-validated LLM output.
12. **Feature flags + product analytics** — ship behind flags, measure match→apply funnel from the first release.
13. **Curate portals, don't crawl them** — auto-apply only where automation is permitted (ATS career pages); see [FEASIBILITY.md](./FEASIBILITY.md). No CAPTCHA bypass, no account creation without per-portal consent.
14. **One click ≠ zero humans** — OTP, CAPTCHA, and ToS acceptance always hand off to the user; everything else is automatic.
15. **"Training" is memory, not model weights** — per-user facts, answers, and preference weights; global improvements only from consented, de-identified data.

## Glossary

| Term | Meaning |
|---|---|
| Master resume | User's parsed, structured source-of-truth resume |
| Tailored resume | Job-specific generated resume, versioned and rendered to PDF |
| Match | A (user, job) pair with a composite score and explanation |
| Generation | Async job producing a tailored resume or cover letter |
| Application | Tracked record of applying to a job (manual, assisted, or auto) |
| Source | External origin of jobs (API, RSS, feed, scraper) |
| Ingest | Fetch → normalize → dedupe → embed → index jobs |
