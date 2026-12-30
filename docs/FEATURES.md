# Feature Specification — MyJobPortal

Priority: **P0** = MVP blocker · **P1** = next · **P2** = later · Phases refer to [PHASES.md](./PHASES.md).

## 1. Feature map

| ID | Feature | Priority | Phase |
|---|---|---|---|
| F-AUTH-01 | Signup, login, session | P0 | 1 |
| F-AUTH-02 | Email verification | P0 | 1 |
| F-AUTH-03 | Password reset | P0 | 1 |
| F-AUTH-04 | Token refresh & logout | P0 | 1 |
| F-AUTH-05 | Account export & deletion | P1 | 3 |
| F-AUTH-06 | Rate limiting & abuse controls | P0 | 1 |
| F-PROF-01 | Master profile | P0 | 1 |
| F-PROF-02 | Job preferences | P0 | 1 |
| F-PROF-03 | Parsed-resume review & edit | P0 | 1 |
| F-RES-01 | Resume upload | P0 | 1 |
| F-RES-02 | LLM resume parsing | P0 | 1 |
| F-RES-03 | Resume list, download, delete | P0 | 1 |
| F-RES-04 | Resume versions & diff | P1 | 2 |
| F-JOB-01 | Multi-source job ingestion | P0 | 1 |
| F-JOB-02 | Normalization & dedupe | P0 | 1 |
| F-JOB-03 | Job search & filters | P0 | 1 |
| F-JOB-04 | Job detail view | P0 | 1 |
| F-JOB-05 | Save / dismiss job | P0 | 1 |
| F-JOB-06 | Job expiry & freshness | P1 | 2 |
| F-JOB-07 | Source health & admin controls | P1 | 2 |
| F-JOB-08 | India / International / Remote-global regions | P0 | 1 |
| F-JOB-09 | Visa, authorization, currency, language normalization | P1 | 2 |
| F-MATCH-01 | Async match run | P0 | 1 |
| F-MATCH-02 | Composite match score + breakdown | P0 | 1 |
| F-MATCH-03 | Match explanations & missing skills | P0 | 1 |
| F-MATCH-04 | Rerun on profile/preference change | P0 | 1 |
| F-MATCH-05 | Match feedback | P1 | 2 |
| F-MATCH-06 | Incremental matching for new jobs | P1 | 3 |
| F-AGT-01 | Bounded matching agent (tools only) | P0 | 2 |
| F-AGT-02 | Evidence-cited rationale (job spans + facts) | P0 | 2 |
| F-AGT-03 | Agent run/step audit trail | P1 | 2 |
| F-AGT-04 | User clarification instead of guessing | P1 | 2 |
| F-GEN-01 | Tailored resume generation | P0 | 1 |
| F-GEN-02 | Factuality validation (fail closed) | P0 | 1 |
| F-GEN-03 | PDF rendering | P0 | 1 |
| F-GEN-04 | Preview & diff | P0 | 1 |
| F-GEN-05 | Cover letter | P1 | 2 |
| F-GEN-06 | Resume styles/templates | P1 | 2 |
| F-GEN-07 | Generation history & regenerate | P1 | 2 |
| F-GEN-08 | Usage quotas | P1 | 2 |
| F-GEN-09 | Batch generation from selection | P0 | 2 |
| F-BATCH-01 | Create batch (select all / selected) | P0 | 2 |
| F-BATCH-02 | Preflight (skips, portals, consent, cost) | P0 | 2 |
| F-BATCH-03 | Per-item stage pipeline + live progress | P0 | 2 |
| F-BATCH-04 | Pause / resume / cancel / retry | P1 | 2 |
| F-BATCH-05 | Batch budgets and caps | P0 | 2 |
| F-PORT-01 | Portal adapter allowlist | P0 | 2 |
| F-PORT-02 | Deterministic form filling | P0 | 2 |
| F-PORT-03 | Consented account creation | P1 | 2 |
| F-PORT-04 | OTP / CAPTCHA / ToS human handoff | P0 | 2 |
| F-PORT-05 | Apply evidence and confirmation detection | P0 | 2 |
| F-PORT-06 | Session reuse and credential vault | P0 | 2 |
| F-PORT-07 | Adapter health, drift detection, canary | P1 | 3 |
| F-MEM-01 | Verified fact store with provenance | P0 | 2 |
| F-MEM-02 | Application answer bank | P1 | 2 |
| F-MEM-03 | Preference learning from feedback | P1 | 2 |
| F-MEM-04 | Memory view / edit / forget / export | P0 | 2 |
| F-MEM-05 | Per-user isolation (RLS + namespaces) | P0 | 2 |
| F-APP-01 | Apply assist | P0 | 1 |
| F-APP-02 | Application tracker | P0 | 1 |
| F-APP-03 | Timeline & notes | P1 | 2 |
| F-APP-04 | Follow-up reminders | P1 | 3 |
| F-APP-05 | Auto-apply on approved portals | P0 | 2 |
| F-APP-06 | Unattended scheduled apply | P2 | 4 |
| F-NOTIF-01 | Real-time progress (SSE) | P0 | 1 |
| F-NOTIF-02 | In-app notifications | P0 | 1 |
| F-NOTIF-03 | Email notifications & digest | P1 | 2 |
| F-NOTIF-04 | Notification preferences | P1 | 2 |
| F-NOTIF-05 | Handoff alerts (OTP/CAPTCHA) | P0 | 2 |
| F-SEARCH-01 | Saved searches | P1 | 2 |
| F-SEARCH-02 | New-match alerts | P1 | 2 |
| F-ADM-01 | Source management | P1 | 2 |
| F-ADM-02 | Task/DLQ monitor & replay | P1 | 2 |
| F-NOTIF-03 | Partial (migration `phase2_013`): dev SMTP sender (Mailpit defaults, stdlib) + immediate transactional email for `generation.completed` when enabled + daily/weekly saved-search match digest (`send_match_digests`, ARQ cron) with unsubscribe link/token endpoint; non-security unsubscribe honored. Verification/reset/application-reminder transactional emails not wired (no auth-email flow/reminder scheduler yet); production email provider blocked |
| F-NOTIF-04 | ? Implemented (migration `phase2_013`): per-user `notification_preferences` (RLS) with per-type in-app/email channel toggles, digest frequency (`off|daily|weekly`), quiet-hours window + timezone, and non-security email unsubscribe; `GET/PUT /api/v1/notifications/preferences` + Profile-page UI. `publish_notification` enforces prefs/quiet hours (SSE suppressed during quiet hours; security emails never disableable). Per-stream cap/heartbeat limits beyond existing SSE behavior not changed |
| F-ADM-03 | LLM usage & cost dashboard | P1 | 2 |
| F-ADM-04 | User support tools | P1 | 2 |
| F-ADM-05 | Feature flags | P1 | 2 |
| F-ADM-06 | Adapter health & allowlist console | P0 | 2 |
| F-ADM-07 | Consent & agent audit console | P0 | 2 |
| F-PLAT-01 | Observability (traces/metrics/logs) | P0 | 0 |
| F-PLAT-02 | CI/CD & environments | P0 | 0 |
| F-PLAT-03 | Security baseline | P0 | 0–1 |
| F-PLAT-04 | Prompt versioning & eval harness | P1 | 2 |
| F-PLAT-05 | Product analytics & funnel | P1 | 2 |
| F-PLAT-06 | Backup/DR & retention | P1 | 3 |
| F-PLAT-07 | Claim/factuality eval gate in CI | P0 | 2 |
| F-PLAT-08 | Browser sandbox, egress allowlist, vault | P0 | 2 |

---

## 2. Identity & access

### F-AUTH-01 — Signup, login, session (P0)
**As a** new user, **I want** to create an account and log in **so that** my profile and applications are private.

Acceptance criteria
- [ ] Signup validates email format, password ≥ 10 chars, unique email (`409` otherwise).
- [ ] Passwords stored with Argon2id; never logged.
- [ ] Successful login returns access (15 min) + refresh (30 days) tokens.
- [ ] Invalid credentials return one generic `401` (no email enumeration).
- [ ] Authenticated API calls work across API replicas (stateless JWT).

### F-AUTH-02 — Email verification (P0)
- [ ] Signup sends a signed, single-use, 24h verification link.
- [ ] `POST /auth/verify-email` marks `email_verified_at`.
- [ ] Unverified users can browse but not generate/apply; UI shows a resend option (rate-limited).
- [ ] Token reuse or tampering fails with a clear, non-sensitive error.

### F-AUTH-03 — Password reset (P0)
- [ ] `forgot` always returns `202` regardless of account existence.
- [ ] Link is single-use, 1h TTL, invalidates on password change.
- [ ] Reset revokes all refresh token families for the user.

### F-AUTH-04 — Token refresh & logout (P0)
- [ ] Refresh rotates the token and revokes the old one.
- [ ] Reuse of a revoked refresh token revokes the entire family and forces re-login.
- [ ] Logout revokes the presented refresh token; is idempotent.

### F-AUTH-05 — Export & delete account (P1)
- [ ] Export produces a ZIP of profile, parsed resumes, applications, and events; async with signed download.
- [ ] Delete soft-deletes immediately (data hidden) and hard-purges within the retention window.
- [ ] Deletion cascades to resumes, matches, generations, applications, notifications, and S3 objects.
- [ ] Confirmation phrase required; audit-logged.

### F-AUTH-06 — Rate limiting (P0)
- [ ] Limits enforced per IP and per user for auth, upload, match, generation, application.
- [ ] `429` includes `Retry-After`; limits configurable per environment.

---

## 3. Profile & resumes

### F-PROF-01 — Master profile (P0)
- [ ] Profile shows parsed contact, summary, experience, education, skills, links.
- [ ] User can edit every field; edits persist to `parsed_json` with a new version.
- [ ] Profile completeness indicator with actionable gaps.
- [ ] Profile edits trigger a debounced rematch (30 s) and show "updating matches…".

### F-PROF-02 — Job preferences (P0)
- [ ] Fields: desired titles, locations, remote preference, employment types, min salary/currency, seniority, excluded companies.
- [ ] At least one desired title and one location/remote preference required for matching.
- [ ] Changing preferences re-scores matches and explains the change.

### F-PROF-03 — Parsed-resume review (P0)
- [ ] Parsed sections display with per-section confidence.
- [ ] Low-confidence sections are highlighted for review.
- [ ] User can confirm without edits or correct fields inline.
- [ ] Corrections are included in the next match run and generation.

### F-RES-01 — Resume upload (P0)
- [ ] Accepts PDF and DOCX ≤ 10 MB; rejects others with `UNSUPPORTED_FILE`.
- [ ] Validates MIME by magic bytes, not extension.
- [ ] Identical re-upload (same hash) reuses the parse and does not duplicate storage.
- [ ] Returns `202` with `resume_id` and `task_id` in < 500 ms.
- [ ] Upload progress and parse status visible in the UI.

### F-RES-02 — LLM resume parsing (P0)
- [ ] Extracts contact, headline, summary, skills, experience, education, projects, certifications, languages.
- [ ] Output validates against `ParsedResume`; dates normalized to `YYYY-MM`.
- [ ] Parse accuracy ≥ 90% field-level on the golden set; experience/skills ≥ 95%.
- [ ] Failures retry 3× then surface an actionable fallback (re-upload or paste text).
- [ ] Parse latency p95 < 60 s; emits `resume.parsed`.

### F-RES-03 — Resume list/download/delete (P0)
- [ ] Lists master and tailored resumes with status and version.
- [ ] Download uses a short-lived signed URL.
- [ ] Delete removes the DB record and S3 object; blocked if it is the only master referenced by an active application (`409`).

### F-RES-04 — Versions & diff (P1)
- [ ] Every tailored resume links to its source master and job.
- [ ] Side-by-side/section diff shows rephrased content and added/missing keywords.
- [ ] Version history is browsable; older versions downloadable.

---

## 4. Jobs

### F-JOB-01 — Multi-source ingestion (P0)
- [ ] Adapter interface `JobSource.fetch(cursor)`; Phase 1 ships 2–3 permitted sources spanning India and international/remote (e.g., Adzuna, Jooble, RemoteOK/Remotive).
- [ ] Scheduled ingestion with per-source enable flag, rate limits, region, and cursor/checkpoint.
- [ ] Failures are isolated per source; one bad source doesn't block others.
- [ ] Source attribution stored and displayed.

### F-JOB-02 — Normalization & dedupe (P0)
- [ ] Normalizes title, company, location, remote type, employment type, seniority, salary, dates.
- [ ] Dedupes by canonical URL and `content_hash`; updates `last_seen_at` for repeats.
- [ ] Invalid/expired listings are skipped, not stored as active.

### F-JOB-03 — Search & filters (P0)
- [ ] Full-text search over title + description; filters for location, country, remote, employment type, seniority, salary, posted-within, skills.
- [ ] Sort by relevance/recent/salary; cursor pagination.
- [ ] p95 < 300 ms at 100k jobs.
- [ ] Empty state suggests broadening filters.

### F-JOB-04 — Job detail (P0)
- [ ] Shows sanitized description, company, compensation, location, source, posted date, apply link.
- [ ] Shows the user's match summary if one exists.
- [ ] "Tailor resume" and "Save" actions available.

### F-JOB-05 — Save/dismiss (P0)
- [ ] Idempotent save/unsave/dismiss; saved list filterable.
- [ ] Dismissed jobs excluded from future match lists.
- [ ] Optimistic UI with rollback on failure.

### F-JOB-06 — Expiry & freshness (P1)
- [ ] Jobs not seen for N days are marked expired; past `expires_at` hidden from search.
- [ ] Freshness label ("new", "posted 2d ago") shown.

### F-JOB-07 — Source health (P1)
- [ ] Admin sees last sync, counts, error, and can enable/disable or trigger sync.
- [ ] Per-source metrics exported to dashboards.

### F-JOB-08 — India / International / Remote-global (P0)
- [ ] Region toggle: India, International, Both; persisted per user.
- [ ] Jobs carry `region`, `country`, `language`, and original + normalized salary.
- [ ] Remote/hybrid/onsite filters work across regions.
- [ ] UI states source and freshness; never implies catalog completeness.

### F-JOB-09 — Visa, authorization & currency (P1)
- [ ] Extracts work-authorization and visa-sponsorship when stated; shows "unknown" otherwise.
- [ ] Filters for sponsorship and authorization where data exists.
- [ ] Salary normalized to USD for comparison while preserving original currency.
- [ ] Language filter; timezone-overlap signal for remote roles.

---

## 5. Matching

### F-MATCH-01 — Async match run (P0)
- [ ] Triggered after parse, preference change, manual request, and new-job ingestion.
- [ ] Returns `202`; runs in background; progress visible; concurrent runs per user are deduped.
- [ ] 100 candidates scored in < 2 min p95.
- [ ] Emits `matches.ready` with count and top score.

### F-MATCH-02 — Composite score + breakdown (P0)
- [ ] Score 0–100 from semantic, skills, experience, location, seniority, recency (+ LLM adjustment).
- [ ] Breakdown persisted and returned by the API.
- [ ] Deterministic fallback works when the LLM is unavailable (flagged as degraded).
- [ ] Score is reproducible given `model_version`.

### F-MATCH-03 — Explanations & missing skills (P0)
- [ ] Each match shows strengths (≤4), concerns (≤3), summary, and missing skills.
- [ ] Explanations reference the user's actual resume, not generic text.
- [ ] No fabricated requirements; every listed skill traces to the job description.

### F-MATCH-04 — Rerun behavior (P0)
- [ ] Reruns replace scores but preserve user status (`saved`, `dismissed`, `applied`).
- [ ] Debounced; stale runs cancelled or superseded.
- [ ] Users see "matches updated" rather than duplicate entries.

### F-MATCH-05 — Feedback loop (P1)
- [ ] Save/dismiss/applied signals recorded with timestamp.
- [ ] Feedback influences sorting (at minimum: dismissed excluded, saved boosted).
- [ ] Admin can inspect feedback aggregates.

### F-MATCH-06 — Incremental matching (P1)
- [ ] New jobs match only users whose preferences overlap.
- [ ] Batch size and concurrency configurable.
- [ ] No full-table scans; query plans reviewed.

---

## 6. Generation

### F-GEN-01 — Tailored resume (P0)
- [ ] Generates job-specific content from the master only; no invented employers, titles, dates, degrees, or metrics.
- [ ] Rewrites/reorders bullets for relevance; keeps facts intact.
- [ ] Returns structured JSON + rendered PDF.
- [ ] p95 < 90 s; idempotent on `(resume, job, type, prompt_version)`.
- [ ] Below-threshold matches warn the user before generating.

### F-GEN-02 — Factuality validation (P0)
- [ ] Each generated experience entry maps to a verified fact (`source_index` / `evidence_ids`).
- [ ] Skills must exist in verified facts or be framed as learning goals — never as experience.
- [ ] Numeric metrics must appear in the source bullet/fact; otherwise prohibited.
- [ ] Violations trigger one repair attempt; persistent violations **fail closed** (no downloadable PDF).
- [ ] Validation report stored with the generation; adversarial eval gate requires zero unsupported claims.

### F-GEN-03 — PDF rendering (P0)
- [ ] Deterministic HTML→PDF; ATS-friendly single-column layout, standard headings, selectable text.
- [ ] Re-render from stored JSON without a new LLM call.
- [ ] File downloadable via signed URL; stored in object storage.

### F-GEN-04 — Preview & diff (P0)
- [ ] In-app preview before download.
- [ ] Diff highlights changes by section (rephrased, reordered, keyword added).
- [ ] User can regenerate with a different style/tone.

### F-GEN-05 — Cover letter (P1)
- [ ] Job-specific, ≤ 300 words, references real experience only.
- [ ] Same factuality validation and PDF rendering.
- [ ] Editable before attaching to an application.

### F-GEN-06 — Styles/templates (P1)
- [ ] At least classic/modern/compact; style choice persists per generation.
- [ ] Preview updates per style; all styles are ATS-parseable.

### F-GEN-07 — History & regenerate (P1)
- [ ] All generations listed per job/user with status and timestamps.
- [ ] Retry only failed generations; succeeded ones require an explicit regenerate (new version).
- [ ] Tokens/cost recorded per generation in the usage ledger.

### F-GEN-08 — Quotas (P1)
- [ ] Per-plan monthly limits for generations and applications.
- [ ] Soft warning at 80%; hard block at 100% with upgrade path.
- [ ] Quotas reset monthly; admin override supported.

### F-GEN-09 — Batch generation (P0, Phase 2)
- [ ] Generates a tailored resume per selected job before applying.
- [ ] Each item validated independently; one failure does not block the batch.
- [ ] Per-item status visible (generating/validating/rendering/succeeded/failed).
- [ ] Cost estimated before start and recorded per item.

---

## 7. Applications

### F-APP-01 — Apply assist (P0)
- [ ] One click attaches the tailored resume + cover letter and opens the job's apply URL.
- [ ] Copy-to-clipboard for cover letter and key fields.
- [ ] User must confirm submission; system records method `assisted`.
- [ ] Used for any portal outside the automation allowlist.

### F-APP-02 — Application tracker (P0)
- [ ] Create/list applications with status, job, resume, date, method.
- [ ] Status pipeline: draft → ready → submitted → interview → offer / rejected / withdrawn.
- [ ] Invalid transitions rejected with `409`.
- [ ] Board/list views with filters and search.

### F-APP-03 — Timeline & notes (P1)
- [ ] Append-only event timeline for every status change and note.
- [ ] User notes editable; events immutable.
- [ ] Timeline shows actor (user/system) and timestamp.

### F-APP-04 — Follow-up reminders (P1)
- [ ] Set `next_action_at`; due reminders appear in-app and email.
- [ ] Default suggestion after 7 days of no response.
- [ ] Completing a reminder logs an event.

### F-APP-05 — Auto-apply on approved portals (P0, Phase 2)
- [ ] User starts a batch; agent fills and submits on allowlisted adapters.
- [ ] Per-portal consent required before first automated application.
- [ ] Account creation only when explicitly enabled and consented.
- [ ] OTP/CAPTCHA/ToS pauses the item and hands control to the user.
- [ ] Pre-submit checklist must pass; ambiguous confirmation = failure, not success.
- [ ] Full audit trail (steps, screenshots, confirmation hash); kill switch per adapter.
- [ ] No page outside the adapter allowlist can be navigated to.

### F-APP-06 — Unattended scheduled apply (P2, Phase 4)
- [x] Scheduled batches (e.g., weekly) on approved portals only.
- [x]  Still requires a standing user consent and a visible on/off control.
- [x]  Hard caps and budget ceiling; auto-pauses on anomaly or repeated failure.

---

## 8. Agent, batch, portals & memory

### F-AGT-01 — Bounded matching agent (P0, Phase 2)
- [ ] Agent accesses data only through registered tools; no free-form DB/browser access.
- [ ] Bounded steps (≤ 8), token/cost budget per run, deterministic fallback.
- [ ] Persistence rejects job IDs not returned by `search_jobs`.
- [ ] Every run and step recorded in `agent_runs` / `agent_steps`.

### F-AGT-02 — Evidence-cited rationale (P0, Phase 2)
- [ ] Every strength/gap cites a resume fact ID and an exact job-description span.
- [ ] Validator rejects claims whose quote is not an exact substring at the stored offsets.
- [ ] Invalid evaluations are repaired once, then replaced by deterministic rationale.

### F-AGT-03 — Agent audit trail (P1, Phase 2)
- [ ] Tool, input hash, output hash, evidence result, and latency stored per step.
- [ ] Admin can inspect a run; no raw secrets or OTPs appear.

### F-AGT-04 — Clarification instead of guessing (P1, Phase 2)
- [ ] Missing or conflicting facts create a clarification request, not an assumption.
- [ ] Agent halts the affected step until the user confirms.

### F-GEN-09 — Batch generation (P0, Phase 2)
- [ ] Generates a tailored resume per selected job before applying.
- [ ] Each generation validated independently; one failure doesn't block others.
- [ ] Progress visible per job; results stored per generation.

### F-BATCH-01 — Create batch (P0, Phase 2)
- [ ] Modes: selected jobs or all jobs matching current filters (server-resolved snapshot).
- [ ] Max 25 items default, hard cap 50; excess reported as `over_limit`.
- [ ] Batch is a draft until the user clicks Start.

### F-BATCH-02 — Preflight (P0, Phase 2)
- [ ] Reports counts and exclusions: expired, already applied, dismissed, over limit.
- [ ] Lists portals involved and which need consent/account creation.
- [ ] Shows estimated LLM/browser cost; blocks if quota is insufficient.

### F-BATCH-03 — Per-item stage pipeline + progress (P0, Phase 2)
- [ ] Stages: generating → validating → rendering → preparing → auth → filling → awaiting_user → submitting → submitted/failed/skipped/cancelled.
- [ ] SSE emits per-item updates and aggregate counters; UI never fabricates a percentage.
- [ ] One item's failure never stops the batch.

### F-BATCH-04 — Pause / resume / cancel / retry (P1, Phase 2)
- [ ] Pause stops scheduling; in-flight items finish or abort safely.
- [ ] Resume continues from stored item stages.
- [ ] Cancel stops queued items; retry only failed items and is idempotent.

### F-BATCH-05 — Budgets and caps (P0, Phase 2)
- [ ] Per-batch cost estimate and ceiling; pause when exceeded.
- [ ] Per-user daily batch count and per-adapter daily application caps.
- [ ] No silent spend; user is prompted.

### F-PORT-01 — Portal adapter allowlist (P0, Phase 2)
- [ ] Navigation blocked unless the domain has an enabled adapter.
- [ ] Each adapter has a documented ToS review and a version.
- [ ] Disabling an adapter stops new attempts immediately.

### F-PORT-02 — Deterministic form filling (P0, Phase 2)
- [ ] Canonical field mapping from verified facts; answer bank second; LLM only for free text.
- [ ] No guessed required facts; unknown values trigger handoff.
- [ ] Uploads only the PDF generated for that job.

### F-PORT-03 — Consented account creation (P1, Phase 2)
- [ ] Requires explicit per-portal consent and `auto_create_accounts` enabled.
- [ ] User completes email/OTP verification; agent never accepts terms.
- [ ] Accounts stored as vault references; revocable at any time.

### F-PORT-04 — Human handoff (P0, Phase 2)
- [ ] Handles OTP, email verification, CAPTCHA, ToS acceptance, ambiguous questions.
- [ ] Item moves to `awaiting_user` with a secure live-view/OTP channel.
- [ ] Resumes after input; expires safely without submitting.

### F-PORT-05 — Evidence and confirmation (P0, Phase 2)
- [ ] Screenshots at key steps; confirmation id/hash stored.
- [ ] Missing confirmation marks the item failed with "needs review".
- [ ] Duplicate submissions blocked by unique constraint + pre-check.

### F-PORT-06 — Session reuse and vault (P0, Phase 2)
- [ ] Credentials/sessions envelope-encrypted; Postgres stores references only.
- [ ] Decryption only inside the browser worker for one attempt.
- [ ] Session TTL and revocation enforced; purge job cleans expired material.

### F-PORT-07 — Adapter health and drift (P1, Phase 3)
- [ ] Canary runs detect selector drift; adapter marked degraded and alerted.
- [ ] Success/failure/handoff metrics per adapter; fast disable and rollback.

### F-MEM-01 — Verified fact store (P0, Phase 2)
- [ ] Facts have source, confidence, version, and confirmation status.
- [ ] Only confirmed facts are used in generation or form filling.
- [ ] Conflicting facts are flagged; latest confirmed wins.

### F-MEM-02 — Answer bank (P1, Phase 2)
- [ ] Stores canonical questions and confirmed answers with consent.
- [ ] Reuses answers for similar questions; user can edit/delete.
- [ ] Unconfirmed or unconsented answers are never reused.

### F-MEM-03 — Preference learning (P1, Phase 2)
- [ ] Save/dismiss/apply signals adjust ranking weights per user.
- [ ] Dismissed companies/roles are respected; no cross-user learning.
- [ ] Global improvements only from consented, de-identified aggregates.

### F-MEM-04 — Memory controls (P0, Phase 2)
- [ ] View facts/answers with provenance and last use.
- [ ] Edit, confirm, forget (immediate removal from retrieval), and export.
- [ ] Learning can be disabled while manual answers still work.

### F-MEM-05 — Per-user isolation (P0, Phase 2)
- [ ] RLS on every user-scoped table; repositories set `app.user_id` per session.
- [ ] Vector queries always filter by `user_id`; per-user object prefixes.
- [ ] IDOR tests on every user-scoped endpoint; cross-user access alerts.

## 9. Notifications & search

### F-NOTIF-01 — Real-time progress (P0)
- [ ] SSE stream delivers task queued/progress/completed events per user.
- [ ] Reconnect with `Last-Event-ID`; polling fallback via `GET /tasks/{id}`.
- [ ] Heartbeat every 20 s; max 3 concurrent streams per user.
- [ ] UI shows a task center with states and retry actions.
- [ ] Batch events include per-item stage, aggregate counts, and handoff-required alerts.

### F-NOTIF-02 — In-app notifications (P0)
- [ ] Bell with unread count; list, mark read, mark all.
- [ ] Deep links to the relevant match/generation/application.

### F-NOTIF-03 — Email notifications (P1)
- [ ] Transactional: verification, reset, generation ready, application reminder.
- [ ] Digest for new matches (daily/weekly per preference).
- [ ] Unsubscribe link honored for non-security mail.

### F-NOTIF-04 — Preferences (P1)
- [ ] Per-type channel toggles (in-app/email) and digest frequency.
- [ ] Security emails cannot be disabled.

### F-SEARCH-01 — Saved searches (P1)
- [ ] Save current filters with a name; list/edit/delete.
- [ ] Each search has a minimum-score threshold and alert toggle.

### F-SEARCH-02 — New-match alerts (P1)
- [ ] Scheduled evaluation of saved searches against new jobs.
- [ ] Only jobs above threshold generate alerts; dedupe per job per user.
- [ ] Alerts respect notification preferences and quiet hours.

## 10. Platform & admin

### F-ADM-01 — Source management (P1)
- [ ] CRUD source config (rate limits, mapping, enabled), trigger sync, view health.

### F-ADM-02 — Task monitor (P1)
- [ ] Filter task runs by status/name/user; inspect payload/error; replay dead tasks.
- [ ] Replay is idempotent and audit-logged.

### F-ADM-03 — LLM usage (P1)
- [ ] Tokens/cost by purpose, model, and user; cache-hit rate; spend vs budget.
- [ ] Alerts on anomaly; per-user quota override.

### F-ADM-04 — User support (P1)
- [ ] Search users, view account state (no raw resume contents by default), force verify, delete on request.
- [ ] All access audit-logged.

### F-ADM-05 — Feature flags (P1)
- [x] Per-environment flags for auto-apply, account creation, alerts, new sources, prompt variants.
  - DB-backed `feature_flags` store keyed by `(environment, key)` with validated lowercase labels and env-setting/static-default fallback (migration `phase2_017`, RLS reads open, writes require an authenticated session + `require_admin`).
  - `GET /admin/flags?environment=` returns `key/environment/enabled/source(default|db)/default_enabled/description/updated_by/updated_at`; `PATCH /admin/flags/{key}` stores overrides and writes `feature_flag.updated` audit metadata (`environment`, `key`, `enabled`, `previous_enabled`, `previous_source`, IP) atomically.
  - Runtime consumers: `auto_apply` gates real apply attempts (`auto_apply_disabled` checklist violation) and live view (`409 AUTO_APPLY_DISABLED`), dry runs unchanged; `account_creation` gates `mode=create` and `account_creation_enabled`; `alerts` gates saved-search alert emission; `new_sources` gates adapters opting in via `requires_new_sources_flag` (`409 NEW_SOURCES_DISABLED`; existing sources unaffected); `prompt_variants` selects the deterministic `tailor-v2-variant` prompt version and summary template (still validator-checked).
  - Existing deployment switches (e.g. `FEATURE_BROWSER_WORKER`) remain runtime env settings.
- [x] Flag state visible in admin; changes audit-logged.
  - AdminPage Feature flags section with environment input/refresh, per-flag enabled/source/default/updated metadata, and audited toggle with cache invalidation.

### F-ADM-06 — Adapter health & allowlist (P0, Phase 2)
- [ ] List adapters with version, capabilities, status, last success, and failure reasons.
- [ ] Enable/disable instantly; canary dry-run before re-enabling.
- [ ] Drift alerts and per-adapter success/handoff metrics.

### F-ADM-07 — Consent & agent audit (P0, Phase 2)
- [ ] View consent records by user/portal/scope with version and timestamp.
- [ ] Inspect agent runs/steps (no secrets/OTPs); batch outcomes per item.
- [ ] Break-glass access for user data is explicit and audit-logged.

### F-PLAT-01 — Observability (P0)
- [ ] Traces span API→task→browser→LLM with `correlation_id`.
- [ ] Dashboards: API latency/errors, queue depth/age, task success, source/adapter health, LLM/browser cost.
- [ ] Alerts route to on-call; runbooks documented.

### F-PLAT-02 — CI/CD (P0)
- [ ] Lint, typecheck, unit/integration tests, migrations up/down, Docker build on every PR.
- [ ] Immutable images; staging then prod promotion; smoke tests post-deploy.

### F-PLAT-03 — Security baseline (P0)
- [ ] OWASP controls, authz/IDOR tests, signed URLs, encrypted storage, secrets manager, dependency scanning.
- [ ] Vault-backed portal credentials; egress allowlist for browser workers.
- [ ] Pen-test checklist completed before public launch.

### F-PLAT-04 — Prompt versioning & evals (P1)
- [ ] Prompts versioned in repo; version stored on every LLM call.
- [ ] Golden-set eval runs in CI for parse accuracy, score bands, and zero factuality violations.

### F-PLAT-05 — Analytics (P1)
- [ ] Funnel events: signup, parse success, first match, generation, batch start, submit.
- [ ] Consent-aware collection; dashboards for activation/retention/cost.

### F-PLAT-06 — Backup/DR & retention (P1)
- [ ] Automated DB backups with restore drills; S3 versioning/lifecycle.
- [ ] Retention jobs purge task/LLM logs, portal sessions, and deleted accounts; documented RPO/RTO.

### F-PLAT-07 — Claim/factuality eval gate (P0, Phase 2)
- [ ] Adversarial fixtures: inflated titles, wrong dates, invented employers/metrics, prompt injection, conflicting facts.
- [ ] CI fails if unsupported claims or fabricated entities > 0.
- [ ] Production sampled audits and a kill switch for prompts.

### F-PLAT-08 — Browser sandbox & vault (P0, Phase 2)
- [ ] Separate worker image, no inbound traffic, egress allowlist (adapters + LLM gateway).
- [ ] Scoped per-attempt tokens; no user API token in the browser.
- [ ] Vault envelope encryption; decryption only at use time; purge on revoke/delete.

## 11. Definition of Done (all features)

- Acceptance criteria met and covered by automated tests.
- API documented and typed client regenerated.
- Observability: logs/metrics/traces added where relevant.
- Error paths produce user-safe messages with stable codes.
- AuthZ verified for every new endpoint (no IDOR).
- Feature flag wrapped if risky; rollback path documented.
- Docs updated (API/LLD/FEATURES) and reviewed.

## 12. Implementation status (2026-12-19)

Phase 0–1 features are implemented as recorded in the phase notes. Phase 2 backend slices landed this session; criteria above remain the target contract — statuses below call out partial/deferred parts honestly rather than ticking boxes.

| Feature | Status |
|---|---|
| F-JOB-04 | Implemented; job-detail 500 fixed (`cda9942`) with regression test |
| F-MEM-01 | ✅ Implemented (versioning, provenance, confirmation; sync is upsert-only — keys absent from a later parse are left for the user to forget) |
| F-MEM-02 | ✅ Implemented: deterministic token similarity + **vector reuse landed** (answers embed at write; exact-key → vector ≥0.75 → token fallback; HNSW `phase5_001`; DB-verified 2026-12-30) |
| F-MEM-03 | ✅ Implemented (migration `phase2_007`): per-user signals (applied 1.0 / saved 0.6 / dismissed −1.0 / viewed 0.1 / unsaved −0.6) aggregated to bounded company/skill/remote/seniority/employment/region adjustments, applied in matching + agent scoring as a capped ±15pt cited adjustment; **consented de-identified global aggregates landed** (`global_preference_aggregates`, migration `phase5_004`): scalar dimensions only, k-anonymity threshold (default 5 distinct users), capped ±3pt blend cited as `global_adjustment`, admin `GET /admin/preferences/global`; only users with granted `memory_learning` consent + learning enabled contribute. DB check in `tests/run_global_prefs_check.py` (DB-verified 2026-12-30) |
| F-MEM-04 | ✅ Facts/answers view/edit/confirm/forget implemented + Memory page UI (`/app/memory`, incl. preference toggle/weights/forget and async ZIP export: `POST /memory/export` 202 + owner-scoped status polling + owner-only download, 7-day expiry, manifest/facts/answers/consents/preferences/events ZIP, audit event + notification); fact edit-in-place UI supports editing values (string/JSON) via PATCH; expired-export object cleanup runs opportunistically on expired download and via hourly ARQ `purge_memory_exports_task` sweep (clears storage object + `file_key`, keeps audit/status row) |
| F-MATCH-05 | ✅ Implemented: save/dismiss/applied signals recorded with timestamps and feature snapshots; dismissed jobs excluded from match lists, saved/dismissed-company signals adjust ranking via F-MEM-03. Admin `GET /admin/feedback/summary` (admin-only, `limit` 1-50) returns action totals, top saved/dismissed/applied companies and a recent-signal feed; AdminPage Match feedback card adds a limit selector, refresh, empty state, three company leaderboards, and recent signals with action/short ids/weight/timestamp; consented global aggregates landed (`phase5_004`, scalar dims, k≥5, ±3pt blend); date-window filters remain deferred |
| F-MEM-05 | Partial (cutover groundwork landed, `phase5_002`): RLS policies on all user-scoped tables (+ parent-scoped events/steps), `myjobportal_app` LOGIN-capable + FORCE ROW LEVEL SECURITY on all RLS tables, `DATABASE_URL_APP`/`RLS_FORCE` settings (`docs/RLS_CUTOVER.md` runbook). Remaining: ops flips the DSN/password at deploy; every query also scoped by `user_id` + IDOR 404 tests |
| F-AGT-01 | Partial: bounded tool-only loop with deterministic default planner + **optional bounded LLM planner** (terms/fetch_limit/sort only, clamped to ≤8 terms / 50–200 fetch; remote+country hard filters always profile-derived in SQL; audited `plan` step with planner provenance) + optional bounded LLM rerank (top-10, 70/30 blend, evidence re-validated, `llm_rerank` audit step; `0b8637b`/`87703f1`/plan slice). Free-form LLM tool-choice remains deferred by design (bounded plan surface instead) |
| F-RES-02 (LLM) | Partial ✅ (2026-12-28): LLM structured extraction merged under the deterministic parse (contact never overwritten, empty sections filled, full fallback on error; `FEATURE_LLM_PARSE` + key-gated). Golden-set eval harness landed (`app/modules/resumes/parse_eval.py`, 3 fixtures): deterministic baseline overall 0.905 / skills 0.33 (honest report, `--strict` gate mode via `tests.run_parse_eval`); live ≥90% LLM accuracy run still blocked on a real key |
| F-MEM-02 (embeddings) | ✅ Implemented (2026-12-28, migration `phase5_001`): answers embed at write time (best-effort); reuse precedence exact-key → vector similarity (`VECTOR_REUSE_THRESHOLD` 0.75, per-user SQL scoping + confirmed/consented gates) → token similarity fallback. HNSW cosine index on `application_answers.embedding` |
| F-PLAT-04 (LLM gateway) | ✅ Provider-agnostic gateway landed (`0b8637b`): OpenAI-compatible chat/embeddings over httpx, primary/fallback selection, fail-closed errors, key/flag gating; **Anthropic chat provider landed** (Messages API, JSON extraction via prefill+fence stripping, per-provider model resolution `chat_model_for`; embeddings stay OpenAI-routed) |
| F-CAREER-01 (Phase 5 skill roadmap) | ✅ Landed (2026-12-29): `GET /career/skill-roadmap` aggregates missing skills across top matches (dismissed excluded) into a prioritized, explained plan with deterministic actions; optional LLM action enrichment rewrites text only (skills/order/counts immutable, fallback silent). DB check in `tests/run_roadmap_check.py` (DB-verified 2026-12-30) |
| F-CAREER-02 (Phase 5 salary insights) | ✅ Landed (2026-12-29): `GET /career/salary-insights` aggregates active-job posted salary midpoints (currency + window + optional title/region filters) into nearest-rank band/percentiles with `sample_size`, `window_days`, `sources`, and small-sample warnings — never bare precise claims. DB check in `tests/run_salary_check.py` (DB-verified 2026-12-30) |
| F-CAREER-03 (Phase 5 interview prep) | ✅ Landed (2026-12-29): `GET /career/interview-prep/{job_id}` derives technical (matched skills), gap (missing skills), behavioral (confirmed experience), and closing questions deterministically; STAR scaffolds cite confirmed fact IDs and real bullets only — no invented stories. Optional LLM pass rephrases question text only (grounding immutable, silent fallback). DB check in `tests/run_interview_check.py` (DB-verified 2026-12-30) |
| F-CAREER-04 (Phase 5 career agent) | ✅ Landed (2026-12-29): `GET /career/plan` composes a bounded 7-day plan from the skill roadmap, salary insights, and top matches (deterministic; optional LLM label polish only, kinds/days immutable). On-demand, no persistence/scheduling in this slice. DB check in `tests/run_career_plan_check.py` (DB-verified 2026-12-30) |
| F-CAREER-UI (Phase 5 frontend) | ✅ Landed (2026-12-30): Career page at `/app/career` (nav + route + typed API client) rendering skill roadmap, salary insights (currency/title filters, sample-size warnings shown), weekly plan, and interview prep by job ID with STAR scaffolds. Web tests 28/28 + production build green |
| F-AGT-02 | ✅ Implemented (exact-span + confirmed-fact validation; invalid → deterministic fallback) |
| F-AGT-03 | Partial: run/step audit persisted, user-readable via `GET /agent/match-runs/{id}` and surfaced on the Matches page (recent runs + step/evidence view); admin inspection console deferred |
| F-AGT-04 | ✅ Implemented (migration `phase2_014`): missing required matching facts (`preference.remote_pref`, `contact.country`, `preference.years_experience`) and resume-vs-confirmed fact conflicts create bounded (`≤5`/run), deduped `agent_clarifications` instead of assumptions; the agent records an `ask_user` step, sets the run `awaiting_user`, and saves no matches until the user answers. `GET /agent/clarifications?status=` + `POST /agent/clarifications/{id}/answer` validate answers, create confirmed `user_edit` facts, mirror profile-backed keys, and suppress re-asking resolved conflicts; Matches page clarification inbox; agent-clarification notification. Apply-field unknown handoff remains the separate `awaiting_user` handoff path |
| F-GEN-09 | ✅ Generation-only batch implemented; apply-after-generate is the portal slice |
| F-BATCH-01 | ✅ Implemented (selected/all snapshot; default 25, hard cap 50, `over_limit` reported) |
| F-BATCH-02 | ✅ Implemented (2026-12-18): preflight reports accepted/exclusions (expired, already applied, dismissed, duplicate, over limit), sorted unique `portals` (normalized apply_url domains), `consents_required` (active allowlisted adapters missing `portal_account` or `auto_apply` consent), deterministic cost estimate, and a quota readout (`quotas`, `accepted`, `sufficient`, `shortfalls`) persisted on the batch snapshot; budget ceiling enforced and insufficient quota blocks creation with `402 QUOTA_EXCEEDED` + shortfall details. Batches page shows portals/consent and quota readouts. Cost stays $0/item until a paid generation/browser provider is wired |
| F-BATCH-03 | Partial: generation stages + per-item SSE implemented; apply stages execute via the guarded browser driver when configured+reviewed (dry-run default), streaming live view deferred |
| F-BATCH-04 | Partial: pause (draft/queued only — execution is inline), resume, cancel, retry implemented |
| F-BATCH-05 | Partial: per-batch ceiling check at $0/item deterministic cost + per-user daily batch-creation cap enforced (configurable, admin-overridable, `402`); per-adapter live application cap and real-spend pause await the reviewed pilot worker |
| F-PORT-01 | Partial: allowlist guard + instant disable implemented; per-adapter ToS review still `not_recorded` for pilot adapters |
| F-PORT-02 | Partial: deterministic canonical filling (facts → answer bank) + live-page filling by the guarded driver implemented; per-line upload uses only the generated PDF (driver-level upload wiring lands with the first reviewed adapter) |
| F-PORT-03 | Partial (migration `phase2_016`, 2026-12-19): distinct per-portal `auto_create_accounts` consent scope + `portal_account` consent both required for `POST /portals/{id}/connect` `mode=create`; additionally gated by adapter `create_account` capability and `FEATURE_ACCOUNT_CREATION=true` (default off, fail-closed). Request schema rejects credential/OTP fields (`422`); create parks the account at `pending_verification` with `verification_required` + `handoff_reason=email_or_otp_verification` (agent never accepts terms; user completes email/OTP on portal; only worker vault session save flips `active`). Accounts keep vault refs only; revoke purges refs and denies both consents. PortalsPage exposes grant/revoke account-creation consent + handoff button/guidance. **Batch wiring landed (2026-12-30):** `auto_create_accounts` batch option now drives preflight `account_creations_required` (capability+flag+consent per domain) and a fail-closed start guard (`409 ACCOUNT_CREATION_CONSENT_REQUIRED`); option off never blocks on creation. Remaining: live-view-driven verification flow for new accounts; live pilot still ToS-review blocked |
| F-PORT-04 | ✅ Implemented (single-node): unknown-field + blocker handoff parks at `awaiting_user`; live-view sessions stream frames (UI polls 2s) for human OTP/CAPTCHA/ToS completion in the portal page itself, canonical fill/same-domain navigate via API, sensitive values refused, inputs audited without values, resume via session-backed driver. Multi-replica browser pool deferred to Phase 3 |
| F-PORT-05 | Partial: evidence (fields/checklist/unknowns/browser steps/screenshot/confirmation hash) recorded, duplicates prevented; submitted only on explicit confirmation (ambiguous = failed needs-review). Screenshot storage failures never un-submit a confirmed attempt |
| F-PORT-06 | Partial (migration `phase2_015` + 2026-12-18): envelope-encrypted vault (`app/integrations/vault`, AES-256-GCM per-record DEK + KEK wrap, scope-bound AAD, `local_dev` provider; external providers fail closed); portal accounts store only `vault://local_dev/...` refs + `session_expires_at`; worker-only save/load hooks validate attempt ownership and fail closed (`403`/`404`/`503`), expired sessions purge on load and via hourly ARQ `purge_portal_sessions_task`, revoke deletes vault blobs. PlaywrightBrowserDriver now loads stored portal `storage_state` into a guarded context and captures refreshed state; apply service fail-closes on vault load errors, passes stored state on real runs, and re-saves refreshed state (evidence `session_reused`/`session_saved`), fixture-tested. Remaining: external KMS/vault provider wiring; live pilot still ToS-review blocked |
| F-APP-05 | Partial: guarded driver execution implemented behind `FEATURE_BROWSER_WORKER` + ToS-reviewed adapter + `auto_apply` consent; seeded pilots are unreviewed so live pilot still blocked (`adapter_tos_not_reviewed` / `browser_worker_not_configured`) |
| F-ADM-06 | Partial (2026-12-19 canary/drift slice): list with version/capabilities/status/`tos_review_status`/persisted `canary`, instant enable/disable (`/admin/portals`) with admin console UI (`/app/admin`). `POST /admin/portals/{id}/canary` replays bundled offline fixtures through the guarded dry-run state machine (no live portal access): checks apply capability, domain fixture match, URL allowlist guard, `filled` outcome without submit, and expected canonical fields matched by labels; drift auto-degrades an active adapter (disabled stays disabled; passing canary never auto-re-enables), audited `adapter.canary_passed/drift_detected/unsupported`; AdminPage shows last result/failure reasons + run button. Remaining: external drift alert routing and per-adapter success/handoff metrics (F-PORT-07); live pilot still ToS-review blocked |
| F-ADM-05 | ✅ Implemented (migration `phase2_017`, 2026-12-19): `feature_flags` DB override table keyed by `(environment, key)` with env-setting/static-default fallback; admin `GET /admin/flags?environment=` + `PATCH /admin/flags/{key}` (`require_admin`, environment labels `[a-z0-9][a-z0-9_-]{0,31}`, unknown key `404 FLAG_NOT_FOUND`, audited `feature_flag.updated` with previous state/IP); consumers for `auto_apply` (real apply checklist violation `auto_apply_disabled`, live view `409 AUTO_APPLY_DISABLED`; dry runs unaffected), `account_creation` (connect `mode=create` + portal readout), `alerts` (saved-search alert emission), `new_sources` (adapters with `requires_new_sources_flag`, `409 NEW_SOURCES_DISABLED`), `prompt_variants` (deterministic `tailor-v2-variant` prompt/summary path); AdminPage Feature flags section with environment query, state/source/default metadata and audited toggle. Deployment switches like `FEATURE_BROWSER_WORKER` remain env settings |
| F-ADM-07 | ✅ Implemented (migration `phase2_012`): append-only `audit_logs` (RLS by actor, app-role SELECT/INSERT only) + `break_glass_grants`; admin consents history by user/portal/scope, audit-log list, agent run/step + batch per-item inspection (no secrets/payloads); reason-bound time-limited break-glass gating user-memory reads with per-access auditing; adapter/quota/replay writes audited; AdminPage console sections (consents, agent runs, batches, audit log, break-glass) |
| F-GEN-06 | ✅ Implemented (migration `phase2_008`): classic/modern/compact persisted per generation, validated, in idempotency key; honored in single + batch generation; Generate page picker. Identical content across styles |
| F-SEARCH-01 | ✅ Implemented (migration `phase2_009` groundwork existed): saved-search CRUD at `/searches/saved` with validated filters + min score; Jobs-page panel |
| F-SEARCH-02 | ✅ Implemented: manual/per-search/evaluate-all + ARQ cron (30 min) evaluation, threshold-gated, deduped per search+job via `saved_search_alerts`, in-app notifications. Email digests/quiet hours ⬜ deferred (F-NOTIF-03/04) |
| F-PLAT-07 | ✅ Implemented for the deterministic path: strengthened validator (provenance dates/titles, bullet years/metrics, summary numbers, skills/technologies, education/projects) + 14-fixture adversarial eval (`generation/eval.py`) with 0 unsupported shipped claims, enforced in CI. LLM-provider fixtures join when a provider is wired; production sampled audits/kill switch deferred |
| F-BATCH-03 (UI) | ✅ Batch control room shipped (`/app/batches`): preflight, lifecycle, retry, per-item attempts + handoff; SSE invalidation on `batch.*` events |
| F-PORT-01/04 (UI) | ✅ Portals page shipped (`/app/portals`): connect/revoke + consent controls; live view still not wired (explicit messaging) |
| F-GEN-08 | ✅ Implemented (phase2_011): monthly generation/application quotas + daily batch cap; 80% warning and `exceeded` in `GET /usage/me`; hard `402 QUOTA_EXCEEDED` on new generations/applications/batch creation; calendar-month reset via the period window; per-user admin override. Plan/billing UI and upgrade flow deferred to Phase 4 |
| F-ADM-03 | ✅ Implemented (phase2_011): `GET /admin/llm/usage` totals + by-model/purpose + top users + budget-vs-actual + overrides; `POST/DELETE /admin/users/{id}/quota` with an admin console UI in `/app/admin`; cache-hit rate, anomaly alerts, and browser-spend metering deferred (no paid LLM/browser provider reports cost yet) |
| F-ADM-02 | ✅ Implemented: `GET /admin/tasks` filters + `GET /admin/tasks/{id}` detail, `POST /admin/tasks/{id}/replay` for failed/dead tasks (allowlisted idempotent `parse_resume` handler, 409 state/`REPLAY_UNSUPPORTED` type guards, `payload.replays` audit); Admin console Task monitor with a Replay button. Generic ARQ/DLQ re-enqueue for unsupported types and a dedicated `audit_logs` table deferred |
| F-JOB-07 | ✅ Implemented (2026-12-18): admin source list/detail returns health (`ok/error/disabled/never_synced`), last sync/error, total/active/expired/archived job counts, `jobs_last_24h`, `jobs_last_7d`, and validated config; enable/disable + manual sync remain. Metrics are API/AdminPage readouts rather than an external metrics-export pipeline |
| F-ADM-01 | ✅ Implemented (2026-12-18): full source-config CRUD on `/admin/sources` — `GET` list/detail, `POST` create, `PATCH` update (`name`/`type`/`enabled`/`config`), `DELETE` (jobs survive with `source_id = null`), all audited; config validates rate limits (`rate_limit_per_minute`, `max_items_per_sync`, `request_timeout_seconds`) and `mapping` canonical→source fields. AdminPage source cards show metrics and edit/create/delete config |
| F-ADM-04 / F-BATCH-05 (Phase 4 kill switch) | ✅ Implemented (2026-12-21, migration `phase4_002`): `AppStatus.killed` is terminal with `killed_at` persisted; `PATCH /applications/{id}?status=killed` and idempotent `POST /applications/{id}/kill` clear `next_action_at` and audit `status_changed` + `killed` events (with reason/killed_by); `schedule_followup` refuses killed applications (`409 APPLICATION_KILLED`); unattended apply preflight fails closed with `application_killed` for real and dry runs. Reversal requires a new application — the switch is intentionally terminal |
| F-ADM-04 (user lookup) | ✅ Landed (2026-12-30): `GET /admin/users?q=&status=` metadata-only search (email/name/status/verification + resume/match/application/generation counts; no resume/memory content) and `PATCH /admin/users/{id}` (status ∈ pending/active/suspended, force-verify/unverify) — both admin-only + audited (`user.searched`/`user.updated`); memory reads remain break-glass-gated. DB check in `tests/run_admin_users_check.py` (DB-verified 2026-12-30) |
| F-BILL-01 (Phase 4) | ✅ Implemented (2026-12-21, migration `phase4_001`): plan catalog + per-user subscription + monthly quota-usage counters + invoices + idempotent webhook log, all with RLS/app-role grants; admin plan/invoice/subscription CRUD under `/admin/billing` (`require_admin` + audit), user `/billing/me/quota`, `/billing/me/check-limit`, `/billing/me/applications`, `/billing/me/invoices`; `BILLING_WEBHOOK_SECRET` guarded webhook receiver (fail-closed 503 when unset). Plan quota `0` = unlimited; no subscription falls back to F-GEN-08/F-ADM-03 settings defaults. Also fixed broken `get_settings`/`func` imports in the followup hard-cap path. UI upgrade flow and payment-provider integration remain external/deferred plan catalog + per-user subscription + monthly quota-usage counters + invoices + idempotent webhook log, all with RLS/app-role grants; admin plan/invoice/subscription CRUD under `/admin/billing` (`require_admin` + audit), user `/billing/me/quota`, `/billing/me/check-limit`, `/billing/me/applications`, `/billing/me/invoices`; `BILLING_WEBHOOK_SECRET` guarded webhook receiver (fail-closed 503 when unset). Plan quota `0` = unlimited; no subscription falls back to F-GEN-08/F-ADM-03 settings defaults. Also fixed broken `get_settings`/`func` imports in the followup hard-cap path. UI upgrade flow and payment-provider integration remain external/deferred |
