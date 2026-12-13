# Feasibility Assessment — Agentic Matching, Memory & Multi-Portal Auto-Apply

Status: Decision input · Related: [AGENT](./AGENT.md), [DESIGN](./DESIGN.md), [HLD](./HLD.md), [LLD](./LLD.md), [PHASES](./PHASES.md)

## 1. Bottom line

The **product** is feasible. The **literal requirements** are not all feasible as stated:

| Requirement | Verdict | What is actually achievable |
|---|---|---|
| Job agent that matches jobs | **Feasible — high** | Tool-constrained agent over a real job index; cannot invent listings |
| No hallucination | **Feasible as "no unverified claim leaves the system" — high** | Deterministic facts + evidence-validated generation + fail-closed; absolute zero LLM error is not provable |
| Per-user memory that keeps learning | **Feasible — high** | Per-user fact store + answer bank + preference learning; no per-user model fine-tuning |
| Hold details for many users, isolated | **Feasible — high** | `user_id` scoping, Postgres RLS, per-user vector namespaces, encryption, audit |
| Jobs from all over the world (India/international) | **Feasible for curated sources — high; "all portals" — no** | APIs/RSS/ATS feeds per region; coverage limited by partnerships and ToS |
| Auto-create accounts on other portals | **Partially feasible — medium for ATS, low for major job boards** | Allowlisted ATS portals with explicit consent + human OTP; not LinkedIn/Indeed/Naukri |
| Fully automatic apply after one click | **Partially feasible — medium** | One-click start and automatic execution, with mandatory human handoff for CAPTCHA/OTP/ToS |
| Select all/selected, generate resumes, live progress | **Feasible — high** | Batch orchestrator + per-item stages + SSE |

**Hard truth:** "apply everywhere automatically" and "zero hallucination guaranteed" are marketing claims, not engineering guarantees. What you can reliably ship is: *one click, agent executes on approved portals, every fact is verified, and the user is pulled in only when a portal requires a human.*

## 2. Why "all portals" is not feasible

1. **Terms of service.** LinkedIn's User Agreement prohibits scraping and automated activity. Indeed and Naukri restrict automated access. Building evasion (fingerprint spoofing, CAPTCHA solving) would violate terms and create legal exposure.
2. **Anti-bot systems.** Major boards use CAPTCHAs, device fingerprinting, and behavioral detection. Circumvention is an arms race and a compliance problem.
3. **Account creation requires legal acceptance.** The *user* must accept a portal's terms, not your agent. The agent cannot click "I agree" on someone's behalf.
4. **Email/OTP verification.** Creating an account requires inbox access or user handoff. Reading a user's inbox is high-risk; per-user aliases are possible but some portals block them.
5. **Custom application forms.** Workday, Taleo, SuccessFactors and company-specific forms vary per employer and change frequently. Each needs an adapter and ongoing maintenance.
6. **Reputational harm.** A misfilled or duplicate application can hurt the user's candidacy. Quality gates and idempotency matter more than breadth.

**Feasible target:** a **curated allowlist** of portals where automation is permitted and forms are stable — typically ATS-hosted career pages (Greenhouse, Lever, Ashby, Workable, SmartRecruiters) — plus apply-assist everywhere else. Expand by partnership/API, not by scraping.

## 3. Why "no hallucination" must be defined precisely

LLMs are probabilistic; "zero hallucination" cannot be proven. You can guarantee:

> **No factual claim is submitted or displayed unless it is traceable to a user-confirmed fact or an exact span of a stored job description.**

Enforcement:
- Deterministic population of all factual fields (name, dates, employers, degrees, skills).
- LLM only rewrites/answers open-ended text, grounded in retrieved verified facts.
- Every claim carries evidence IDs; validators check entities, dates, numbers, and job quotes.
- One repair attempt, then **fail closed** and ask the user.
- CI gate: adversarial eval set must produce zero unsupported claims.

This gives a defensible product promise: *"We never invent experience. If we can't verify it, we ask you."*

## 4. Per-user memory: what "training" should mean

Do **not** fine-tune a model per user: expensive, slow, privacy-hostile, and impossible to delete cleanly.

Instead:
- **Explicit memory:** confirmed facts, canonical application answers, resume versions, portal accounts.
- **Preference learning:** weights adjusted from save/dismiss/apply/outcome signals.
- **Retrieval personalization:** per-user vector namespace over facts and past answers.
- **Global improvement:** consented, de-identified aggregates improve shared prompts/adapters — never cross-user personal data.

Every memory item has provenance (resume / user edit / application answer), confidence, version, and consent. Users can view, correct, export, and delete it.

## 5. Multi-user isolation

Feasible and non-negotiable:
- Every table with user data has `user_id` + Postgres Row-Level Security.
- Repository layer always sets `app.user_id`; no raw cross-user queries.
- Per-user vector namespace; per-user object-storage prefix.
- Portal credentials/sessions encrypted with per-record data keys (KMS envelope encryption); never logged.
- Admin access is read-only by default, broken-glass only, fully audited.

## 6. Legal, compliance and policy constraints

| Area | Constraint | Design response |
|---|---|---|
| Portal ToS | Automation may be prohibited | Allowlist with documented review; no evasion; disable on request |
| Consent | Account creation + applying are consequential | Explicit per-portal consent, recorded with version/timestamp/IP |
| Terms acceptance | User must accept, not agent | Agent pauses; user accepts in portal/live view |
| Credentials | High-risk secret | Vault, envelope encryption, optional session-only mode, revoke/delete |
| Email/OTP | Inbox access is sensitive | User-assisted OTP by default; optional alias inbox with consent |
| GDPR/DPDP | Third-party personal data | DPA with vendors, retention limits, export/delete, purpose limitation |
| Employment law | Some jurisdictions regulate automated applications | Legal review per launch region; disclose automation to user |
| CAPTCHA | Bypass may violate terms | Human handoff only; never solve programmatically |
| Discrimination | Automated screening/apply must be fair | No protected-attribute inference; bias review; user controls |

## 7. Cost and scale reality

Browser automation is **10–100× more expensive per action** than API calls:

- Each concurrent browser session consumes hundreds of MB; long-running apply flows need isolation and timeouts.
- Per-portal concurrency limits prevent bans; a single user's batch should apply serially per domain.
- CAPTCHA/OTP handoffs introduce waiting time and partial sessions — sessions must be resumable.
- LLM costs: one tailored resume + validation per selected job; batch of 50 multiplies spend.
- Recommendation: managed browser infrastructure initially (Browserbase/Steel/Browserless with live view), dedicated `agent` worker pool, hard per-batch budgets, paid-plan quotas.

## 8. Recommended scope, staged

| Stage | Scope | Automation level |
|---|---|---|
| **A** | Batch generation + apply assist on any portal | Manual submit, one-click prep |
| **B** | Deterministic form filling on 3–5 ATS portals, no account creation | Auto-fill, user submits |
| **C** | Account creation with per-portal consent + OTP handoff on those ATS portals | Auto-apply, human for OTP/CAPTCHA |
| **D** | Broader adapters + managed live-view + session reuse | Auto-apply on approved portals |
| **E** | Partner/API integrations for major boards | Compliant coverage, no scraping |

Ship A in the MVP, B–C only after the validation/consent/audit foundation is proven, D when adapter maintenance is staffed, E by partnership.

## 9. Risks introduced by these requirements

| Risk | Severity | Mitigation |
|---|---|---|
| Wrong application submitted | High | Pre-submit validation, field confidence thresholds, user review for new portals, idempotency |
| Fabricated claim reaches a portal | High | Evidence validation, fail-closed, no LLM for factual fields |
| Credential/session breach | High | Vault, envelope encryption, short TTL, no logging, revoke, optional no-password mode |
| Portal ban/account lock | Medium | Rate limits, allowlist, human-like pacing, stop on anomalies, never evade detection |
| ToS/legal action | High | Legal review per portal, consent records, no scraping of prohibited sites, opt-out |
| Cross-user data leak | Critical | RLS, scoped repos, per-user namespaces, authz tests, audit |
| Browser automation cost blowout | Medium | Budgets, quotas, batching, per-domain concurrency, model tiering |
| Adapter rot (site changes) | High | Versioned adapters, health checks, canary runs, fast disable, screenshots on failure |
| OTP/CAPTCHA dead-ends | Medium | Resumable sessions, clear handoff UX, timeout + safe failure |
| User distrust of memory | Medium | Transparent memory UI, provenance, edit/delete, consent |

## 10. Decisions needed before build

1. **Portal allowlist** — which 3–5 ATS portals first, and who owns the per-portal legal review?
2. **Credential policy** — store encrypted credentials, or session-cookies only, or require user login each time?
3. **OTP policy** — user-assisted only, or opt-in inbox/alias automation?
4. **Consent UX** — per-portal checkbox, global auto-apply setting, or both? (Recommend both, per-portal first time.)
5. **Pricing/quotas** — browser automation must be metered; what is included per plan?
6. **Launch regions** — India-first, international-first, or both? Affects source partnerships and legal review.
7. **Automation disclosure** — how explicitly do we tell users what the agent will do before they click?

## 11. Feasibility scorecard

| Dimension | Score (1–5) | Confidence |
|---|---|---|
| Agentic matching | 5 | High |
| Grounded, no-fabrication generation | 4 | High, with fail-closed |
| Per-user memory/isolation | 5 | High |
| Global job aggregation | 4 | High for curated sources |
| ATS auto-fill | 3 | Medium |
| ATS account creation | 2.5 | Medium-low |
| Major job-board automation | 1 | Low / avoid |
| Batch orchestration + progress | 5 | High |
| Cost at scale | 3 | Medium; needs metering |

**Recommendation:** proceed, but reframe the promise: *"One click. Verified facts. Approved portals. You're only interrupted when a human is required."* Build Stage A now, Stage B–C behind a strict allowlist, and never market "apply to every portal automatically."
