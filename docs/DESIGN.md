# Product & System Design — MyJobPortal

Status: Draft v1 · Owners: Product + Engineering · Related: [HLD](./HLD.md), [LLD](./LLD.md), [AGENT](./AGENT.md), [FEASIBILITY](./FEASIBILITY.md), [FEATURES](./FEATURES.md), [PHASES](./PHASES.md)

## 1. Vision

Job seekers waste hours re-entering the same information, reading irrelevant postings, and rewriting resumes per application. MyJobPortal turns that into a single upload: parse the resume once, continuously aggregate relevant jobs, explain fit with a match score, generate an honest job-specific resume, and track every application.

**One-liner:** *Upload once. Get matched, tailored, and applied — one click, verified facts.*

## 2. Goals and non-goals

### Goals
- Frictionless onboarding: sign up → upload resume → see matched jobs in the same session.
- Aggregated, deduplicated job index from multiple permitted sources, with an **India / International** toggle.
- Per-job match percentage with an explainable, **evidence-cited** breakdown (skills, experience, location, recency).
- Job-specific resume + cover letter generated **without fabricating facts**; unverifiable claims fail closed.
- **One-click batch apply**: user selects all or selected jobs; the agent generates resumes and applies, showing live per-job progress.
- Automatic execution on **allowlisted portals**, including account creation where explicitly consented, with human handoff for OTP/CAPTCHA/ToS.
- Per-user memory: verified facts, reusable application answers, and preference learning — isolated per user, never cross-user.
- Non-blocking UX: every long operation is a background task with visible progress.
- Scalable: stateless API, independent worker tiers (including isolated browser workers), horizontally scalable queue consumers.
- Extensible: new job sources, portals, generators, and scoring models plug in behind interfaces.

### Non-goals (v1)
- Recruiter/employer job posting portal.
- **Unattended** auto-apply without user initiation/consent.
- Automation on portals whose terms prohibit it (e.g., LinkedIn, Indeed, Naukri) or CAPTCHA bypass.
- Per-user model fine-tuning (memory + retrieval + preference weights instead).
- Native mobile apps (responsive PWA first).
- Interview scheduling, payroll, or HRIS integration.

**Feasibility note:** "apply to every portal" and "zero hallucination" are not engineering guarantees. See [FEASIBILITY.md](./FEASIBILITY.md) for the bounded, compliant promise we can actually ship.

## 3. Personas

| Persona | Need | Key features |
|---|---|---|
| **Active seeker (Priya, 3 yrs exp)** | Apply to many relevant roles quickly, with one click | Resume parse, match list, batch tailor, auto-apply on approved portals, live progress, tracker |
| **Passive explorer (Arun, 8 yrs exp)** | Get alerted only to strong matches | Saved searches, fit threshold, alerts, privacy controls |
| **Career switcher (Maya)** | Understand gaps and reposition | Skill-gap analysis, cited match explanations, resume diff |
| **New grad (Sam)** | Guidance with little experience | Template suggestions, keyword coverage, interview prep (later) |
| **Global candidate (Ravi)** | Find remote/hybrid roles in India or abroad | Region toggle, visa/work-authorization filters, currency normalization |
| **Admin/Ops** | Monitor sources, portals, queues, cost, abuse | Admin console, adapter health, LLM usage, audit |

## 4. End-to-end journeys

### J1 — Onboarding and first matches
1. Sign up (email + password, or OAuth later), verify email.
2. Upload resume (PDF/DOCX). API stores it, returns `202` + `task_id`.
3. `parse_resume` extracts structured JSON (contact, summary, experience, education, skills, projects, certifications), computes embedding, updates the master profile.
4. UI shows parsed profile for confirmation/editing (fix-ups improve downstream quality).
5. User sets preferences (titles, locations, remote, salary, seniority).
6. `run_matching_agent` executes: hybrid retrieval → evidence-cited LLM rerank → stores matches → SSE event `matches.ready`.
7. UI renders ranked jobs with fit % and "why this matched" chips.

### J2 — Tailor and apply
1. User opens a match, reviews the job and score breakdown.
2. Clicks **Tailor resume**. `generate_tailored_resume` produces structured content, a factuality validator checks every claim against the master resume, PDF is rendered, and `generation.succeeded` is emitted.
3. User previews a diff (master → tailored), edits if desired, downloads or continues.
4. **Apply assist**: system opens the job URL, provides a prefilled cover letter and the tailored PDF, and records an `application` as `submitted` once the user confirms.
5. Tracker shows status; follow-up reminders are scheduled.

### J3 — Continuous discovery
1. User saves a search ("Senior Backend, remote EU, ≥ €80k").
2. Nightly/near-real-time ingestion adds new jobs; matching runs for active users/saved searches.
3. Only matches above the user's threshold generate notifications (in-app, email digest).
4. User reviews, dismisses, saves, or applies.

### J4 — Failure and recovery
- Parse fails → task retries with backoff → after max attempts, `parse_status=failed`, user gets a clear "re-upload or paste text" fallback.
- LLM provider outage → gateway falls back to secondary provider; scoring degrades to deterministic-only and is flagged.
- PDF render failure → content is preserved; retry is offered without re-running the LLM (idempotent by generation id).
- Portal automation fails → the item fails in isolation with a reason, screenshot, and retry; the rest of the batch continues.

### J5 — One-click batch apply
1. User filters matches (e.g., ≥ 80%, India or International, remote/hybrid) and selects **all** or specific jobs.
2. Preflight shows what will happen: count, already-applied/expired skips, portals involved, account-creation needs, and estimated LLM cost.
3. User grants per-portal consent (first time) and clicks **Start applying** — this is the single authorizing action.
4. Batch orchestrator generates a tailored resume per job (validated + PDF), then the apply agent fills and submits on allowlisted portals.
5. Progress UI shows each job's stage: *Generating resume → Validating → Rendering → Opening portal → Signing in / Creating account → Filling → Waiting for you → Submitted*.
6. If a portal needs OTP, CAPTCHA, or ToS acceptance, that item pauses at **Waiting for you** with a secure handoff link; the rest continue.
7. Batch completes with per-item results; failures are retryable; tracker is updated.

### J6 — Memory and personalization
1. Agent asks an unknown application question during a handoff; user answers.
2. With consent, the answer is stored in the answer bank with provenance and reused for similar future questions.
3. User edits a fact in profile → memory version increments; future resumes/applications use the corrected fact.
4. Save/dismiss/apply/outcome signals adjust the user's preference weights; the next match run reflects them.
5. User can open **Memory**, see why the agent believes each fact, correct it, or delete it; "forget" removes it from retrieval immediately.

## 5. Functional scope

Detailed specs live in [FEATURES.md](./FEATURES.md). Agent internals live in [AGENT.md](./AGENT.md).

| Domain | Capabilities |
|---|---|
| Identity | Signup, login, email verification, password reset, refresh tokens, account deletion/export |
| Profile | Master profile, preferences, skills, links, visibility/retention settings |
| Memory | Verified facts, provenance, answer bank, preference learning, per-user isolation, forget/export |
| Resumes | Upload, parse, edit structured sections, versions, master + tailored, PDF download |
| Jobs | Ingestion from India/international sources, normalization, dedupe, region/remote/visa filters, save/dismiss |
| Matching | Agentic async matching, composite score + cited breakdown, missing skills, rerun on change |
| Generation | Tailored resume, cover letter, factuality validation, diff, PDF render |
| Apply agent | Allowlisted portal adapters, auto-fill, consented account creation, auto-submit, human handoff, audit |
| Batch | Select all/selected, preflight, per-item stage machine, pause/resume/cancel, live progress |
| Applications | Apply assist, status pipeline, events timeline, reminders, notes |
| Notifications | SSE in-app stream, email digests, handoff alerts, per-type preferences |
| Admin | Source + adapter health, queue/task monitor, LLM usage/cost, consent/audit, feature flags |

## 6. UX principles

- **Show progress, not spinners.** Every async action gets a task card with states: queued → running → succeeded/failed, plus an ETA-free progress hint ("Parsing resume…").
- **Explain the score.** "92% — matches 8/9 required skills, 6 yrs experience, remote." Never a bare number.
- **Trust through control.** Nothing is submitted without confirmation; generated content is previewable and facts are traceable.
- **Progressive onboarding.** Let users see value before forcing preferences/verification.
- **Mobile-first, accessible.** WCAG 2.1 AA, keyboard navigation, file upload with mobile camera/photo support.

## 7. System context (C4 Level 1)

```mermaid
flowchart LR
  U[Job Seeker] -->|HTTPS| SPA[React SPA]
  SPA -->|REST + SSE| API[FastAPI API]
  API --> PG[(PostgreSQL + pgvector)]
  API --> RDS[(Redis)]
  API --> OBJ[(Object Storage)]
  API --> Q[[Task Queue]]
  Q --> W[Workers]
  W --> PG
  W --> OBJ
  W --> LLM[LLM Gateway]
  LLM --> P1[OpenAI]
  LLM --> P2[Anthropic]
  W --> SRC[Job Sources\nAPIs / RSS / ATS feeds]
  W --> MAIL[Email Provider]
  W --> PORTALS[Allowlisted Portals\nbrowser automation]
  W --> VAULT[(Secrets Vault)]
  ADMIN[Admin] --> SPA
```

## 8. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-1 | Read API latency | p95 < 300 ms, p99 < 800 ms |
| NFR-2 | Write/upload response | `202` in < 500 ms; work is async |
| NFR-3 | Match run for 100 candidate jobs | < 2 min p95 (excluding queue wait) |
| NFR-4 | Tailored resume generation | < 90 s p95 |
| NFR-5 | Availability | 99.9% monthly for API |
| NFR-6 | Durability | RPO ≤ 15 min, RTO ≤ 1 h |
| NFR-7 | Scale | 10k MAU at launch; architecture supports 1M+ with tiered scaling |
| NFR-8 | Security | OWASP ASVS L2, encrypted PII at rest/in transit |
| NFR-9 | Privacy | GDPR export/delete ≤ 30 days; configurable retention |
| NFR-10 | Observability | Traces + metrics + structured logs; 100% tasks correlated by id |
| NFR-11 | Cost | Track $/user/month; alert on LLM spend anomalies |
| NFR-12 | Accessibility | WCAG 2.1 AA |
| NFR-13 | Idempotency | Resume/generation tasks safe to retry |
| NFR-14 | Anti-abuse | Per-user rate limits + generation quotas |
| NFR-15 | No fabricated claims | Unsupported-claim rate in shipped content = 0 (fail closed) |
| NFR-16 | Tenant isolation | RLS on all user tables; authz tests on every endpoint; zero cross-user retrieval |
| NFR-17 | Apply safety | No submission without user-initiated batch + consent; duplicate submissions = 0 |
| NFR-18 | Agent auditability | Every agent step stored with tool, hashes, evidence check, latency |
| NFR-19 | Portal compliance | Automation only on allowlisted adapters with recorded ToS review; CAPTCHA never bypassed |
| NFR-20 | Handoff latency | OTP/CAPTCHA handoff surfaced < 5 s after detection; session resumable ≥ 15 min |

## 9. Constraints and assumptions

- LLM providers are external and rate-limited; must degrade gracefully and support a second provider.
- Job source availability and terms vary; ingestion is adapter-based and feature-flagged per source.
- Resume formats are messy; parsing must be validated and user-correctable.
- **Portal automation is brittle and legally sensitive.** Only allowlisted ATS portals; no CAPTCHA bypass; no automation on ToS-restricted boards (LinkedIn/Indeed/Naukri). See [FEASIBILITY.md](./FEASIBILITY.md).
- **OTP/email verification and ToS acceptance require a human.** The agent pauses; it does not impersonate acceptance.
- **Browser automation is expensive** (CPU/RAM and wall-clock); apply throughput is metered and quota-limited.
- "Zero hallucination" is implemented as "no unverified claim leaves the system"; absolute LLM correctness is not provable.
- Per-user learning is memory/retrieval/preference-based, not model fine-tuning.
- Single-region deployment initially; design avoids sticky sessions so multi-region is possible later.

## 10. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Job source ToS/legal exposure | Business/legal | Official APIs/feeds first; per-source review; robots/ToS checks; feature flags; attribution |
| LLM hallucination in resumes | User harm/trust | Deterministic factual fields; evidence-validated generation; fail closed; adversarial evals |
| Prompt injection via job descriptions | Data exfiltration/manipulation | Treat as data, delimit, ignore embedded instructions, schema-validate output, no tool access in prompts |
| LLM cost overrun | Margin | Model tiering, caching, top-K rerank, quotas, per-task budgets, spend alerts |
| Provider outage | Feature outage | Multi-provider gateway, deterministic fallback scoring, circuit breaker |
| Parse quality | Poor matches | Confidence scoring, editable profile, re-upload/paste fallback, golden-set evals |
| Queue backlog | Slow UX | Priority queues, autoscaling workers, per-tier isolation, backpressure, DLQ |
| PII breach | Severe | Encryption, least privilege, signed URLs, audit logs, deletion pipeline, pen test |
| Duplicate/low-quality jobs | Trust | Canonical URL + content hash dedupe, source quality scores, expiry sweeps |
| Auto-apply misfires | Reputation | Pre-submit checklist, dry-run adapters, per-portal consent, idempotency, audit trail |
| Portal ToS/legal action | Severe | Allowlist + documented review; no evasion; human accepts terms; disable on request |
| Credential/session theft | Severe | Vault + envelope encryption, short TTL, no passwords for LLM, revoke, audit |
| CAPTCHA/OTP dead-ends | Bad UX | Managed live view, secure handoff, resumable sessions, safe timeout |
| Cross-user memory leak | Critical | RLS, scoped repos, per-user vector namespaces, IDOR tests, audit alerts |
| Adapter rot | Reliability | Versioned adapters, canary runs, health checks, screenshots, fast disable |
| Browser cost blowout | Margin | Dedicated pool, per-domain concurrency, batch caps, metered pricing |

## 11. Recommendations / better ideas

**Architecture**
1. **Modular monolith + worker tiers.** Organize by domain (`auth`, `resumes`, `jobs`, `matching`, `generation`, `applications`, `notifications`, `ingestion`) with no cross-module DB writes. Extract services only when a module's scaling profile diverges.
2. **`VectorStore` port + pgvector default.** One datastore at MVP; HNSW index; swap to Qdrant behind the interface when index size/QPS demands it. Do not couple business code to SQL vector operators.
3. **ARQ over Celery at MVP.** Async-native, Redis-only, fewer moving parts. Add Temporal later only if you need durable, multi-step, compensating workflows.

**Product**
4. **Automate where it is permitted.** One-click batch apply is the product; restrict browser automation to an allowlist of ATS portals with documented ToS review, and use apply assist everywhere else. Never bypass CAPTCHA or accept terms for the user.
5. **Application CRM as the differentiator.** Status pipeline, event timeline, follow-up reminders, resume versions per application, and outcome analytics. This is what keeps users after the first apply.
6. **Transparent matching.** Store and display score components + missing skills + cited job evidence. Users trust and act on explainable rankings; also gives you a feedback signal (save/dismiss/applied) to tune weights.
7. **Resume diff + version history.** Show master→tailored changes so users approve edits. Strong trust feature and reduces support load.
8. **Skill-gap roadmap.** Aggregate missing skills across high-fit jobs into a learning plan — high perceived value, cheap to compute.
9. **Saved searches + threshold alerts** convert one-off visitors into retained users.
10. **Region-first sourcing.** Model India / International / Remote-global separately, with work-authorization, visa, timezone, and currency normalization — not just a free-text location filter.

**AI / data**
11. **Hybrid retrieval, LLM rerank.** Vector recall alone misses exact skill acronyms; combine Postgres FTS/BM25 + vector, then rerank top 30–50 with an LLM. Cheaper and more accurate than LLM-scoring everything.
12. **Template + LLM, never LLM-alone, for documents.** Deterministic HTML/Jinja2 layout rendered by WeasyPrint/Chromium; LLM only rewrites phrasing. Output is stable, ATS-parseable, and cheap to re-render.
13. **Factuality validator with fail-closed behavior.** Extract atomic claims, verify against verified facts and exact job spans; repair once, then refuse. Non-negotiable for trust.
14. **Prompt versioning + eval harness in CI.** Golden set of resumes/jobs with expected structured output, score bands, and zero unsupported claims. Track prompt/model changes like code.
15. **LLM usage ledger.** Record model, tokens, cost, latency, cache hit per call; enforce per-user quotas and per-task token budgets.
16. **Memory, not fine-tuning.** Store verified facts, canonical answers, and preference weights per user; retrieve with strict user-scoped filters. Global improvements only from consented, de-identified data.

**Operations & security**
17. **Privacy by design.** Encrypt resumes/PDFs at rest, 15-minute signed URLs, field-level encryption for sensitive contact data if required, retention windows, GDPR/DPDP export/delete, immutable audit log.
18. **Treat all external text as untrusted.** Job descriptions and RSS content are data, never instructions; validate every LLM response against a JSON schema before persisting.
19. **Observability that includes the queue, the browser, and the model.** OpenTelemetry traces spanning API→task→browser→LLM, queue depth/latency dashboards, screenshot artifacts, LLM tracing (Langfuse/Phoenix), Sentry, SLO alerts.
20. **Feature flags + analytics from release one.** You will iterate on scoring, sources, and adapters constantly; flags let you ship safely and measure the match→apply funnel.
21. **Idempotency keys everywhere.** `(user, job, resume_version)` for apply attempts, `(resume_id, job_id, prompt_version)` for generations, `canonical_url`/`content_hash` for jobs, per-domain locks for portals.
22. **Buy the undifferentiated pieces.** Managed auth (Clerk/Auth0), email (Resend/SES), object storage, and managed browser infrastructure with live view remove low-value work; keep matching, memory, and generation in-house.

## 12. Success metrics

| Funnel stage | Metric | Target (first 90 days post-launch) |
|---|---|---|
| Activation | Signup → resume parsed | ≥ 70% |
| Value | Parsed → ≥ 1 match viewed | ≥ 80% |
| Engagement | Matches → tailored resume generated | ≥ 25% |
| Batch adoption | Users starting a batch of ≥ 2 jobs | ≥ 20% of active users |
| Apply success | Batch items reaching `submitted` | ≥ 70% (excluding human handoffs) |
| Handoff rate | Items requiring OTP/CAPTCHA/ToS help | Track and reduce per portal |
| Retention | WAU/MAU | ≥ 35% |
| Quality | Match marked relevant (save/apply) | ≥ 50% of top-10 |
| Trust | Generated resume accepted without edits | ≥ 60% |
| Safety | Unsupported claims in shipped output | 0 |
| Safety | Duplicate submissions | 0 |
| Privacy | Cross-user access incidents | 0 |
| Unit cost | LLM + browser cost per applied job | Within plan budget |
| Reliability | Task success rate | ≥ 99% |
