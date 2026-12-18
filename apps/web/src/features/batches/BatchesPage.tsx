import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";

import {
  api,
  type ApplyAttemptOut,
  type BatchDetailOut,
  type BatchItemOut,
  type QuotaMetric,
} from "../../lib/api";

function shortId(id: string): string {
  return id.length > 8 ? `${id.slice(0, 8)}…` : id;
}

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

export function BatchesPage() {
  const { batchId } = useParams();
  if (batchId) return <BatchDetail batchId={batchId} />;
  return <BatchListAndCreate />;
}

function BatchListAndCreate() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [mode, setMode] = useState("selected");
  const [minScore, setMinScore] = useState("70");
  const [limit, setLimit] = useState("10");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [message, setMessage] = useState<string | null>(null);

  const batchesQuery = useQuery({ queryKey: ["batches"], queryFn: () => api.listBatches() });
  const resumesQuery = useQuery({ queryKey: ["resumes"], queryFn: () => api.listResumes() });
  const masterId = resumesQuery.data?.find((r) => r.parse_status === "parsed")?.id;
  const matchesQuery = useQuery({
    queryKey: ["matches", "batch-picker"],
    queryFn: () => api.listMatches({ limit: 50 }),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createBatch({
        resume_id: masterId ?? null,
        selection:
          mode === "selected"
            ? { mode: "selected", job_ids: [...selected] }
            : { mode: "all", min_score: Number(minScore) || null },
        options: { limit: Number(limit) || null },
      }),
    onSuccess: async (batch) => {
      await queryClient.invalidateQueries({ queryKey: ["batches"] });
      navigate(`/app/batches/${batch.id}`);
    },
    onError: (err) => setMessage(errorMessage(err, "Could not create batch.")),
  });

  const canCreate =
    Boolean(masterId) && (mode === "all" || selected.size > 0) && !createMutation.isPending;

  return (
    <section className="page">
      <header className="page-head">
        <h1>Batch generation</h1>
        <p className="muted">
          Create a draft batch from selected matches (or all matches above a score), review the
          preflight, then start generation. Nothing is submitted from here; apply attempts run
          per item below.
        </p>
      </header>

      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}

      <div className="card">
        <h2>New batch</h2>
        {!masterId ? <p className="muted">Upload and parse a resume first (Resume tab).</p> : null}
        <div className="filters">
          <label>
            Selection
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="selected">Selected matches</option>
              <option value="all">All matches ≥ score</option>
            </select>
          </label>
          {mode === "all" ? (
            <>
              <label>
                Minimum score
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={minScore}
                  onChange={(e) => setMinScore(e.target.value)}
                />
              </label>
              <label>
                Limit
                <input type="number" min={1} max={50} value={limit} onChange={(e) => setLimit(e.target.value)} />
              </label>
            </>
          ) : (
            <span className="muted">{selected.size} selected</span>
          )}
          <button type="button" className="button" disabled={!canCreate} onClick={() => createMutation.mutate()}>
            {createMutation.isPending ? "Creating…" : "Create draft batch"}
          </button>
        </div>

        {mode === "selected" ? (
          <div className="list" style={{ marginTop: "1rem" }}>
            {matchesQuery.data?.items.map((match) => (
              <label key={match.id} className="row-card">
                <span>
                  <input
                    type="checkbox"
                    aria-label={`Select ${match.job.title}`}
                    checked={selected.has(match.job.id)}
                    onChange={(e) => {
                      setSelected((prev) => {
                        const next = new Set(prev);
                        if (e.target.checked) next.add(match.job.id);
                        else next.delete(match.job.id);
                        return next;
                      });
                    }}
                  />{" "}
                  {match.job.title} — {match.job.company.name}
                </span>
                <span className="score">{Math.round(match.score)}%</span>
              </label>
            ))}
            {matchesQuery.data && matchesQuery.data.items.length === 0 ? (
              <p className="muted">No matches yet. Run matching from the Matches tab.</p>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="list">
        {batchesQuery.data?.map((batch) => (
          <article key={batch.id} className="card">
            <div className="row between">
              <div>
                <h3>
                  <Link to={`/app/batches/${batch.id}`}>Batch {shortId(batch.id)}</Link>
                </h3>
                <p className="muted">
                  {batch.created_at ? new Date(batch.created_at).toLocaleString() : ""}
                </p>
              </div>
              <span className="badge">{batch.status}</span>
            </div>
            <div className="breakdown">
              <span className="chip">total {batch.total}</span>
              <span className="chip">succeeded {batch.succeeded}</span>
              <span className="chip warn">failed {batch.failed}</span>
              <span className="chip warn">awaiting {batch.awaiting_user}</span>
              <span className="chip">skipped {batch.skipped}</span>
            </div>
          </article>
        ))}
        {batchesQuery.data && batchesQuery.data.length === 0 ? (
          <p className="muted">No batches yet. Create one from your matches above.</p>
        ) : null}
        {batchesQuery.isLoading ? <p className="muted">Loading batches…</p> : null}
        {batchesQuery.isError ? <p className="error">Could not load batches.</p> : null}
      </div>
    </section>
  );
}

function BatchDetail({ batchId }: { batchId: string }) {
  const queryClient = useQueryClient();
  const [message, setMessage] = useState<string | null>(null);
  const [attempts, setAttempts] = useState<Record<string, ApplyAttemptOut>>({});
  const [handoffValues, setHandoffValues] = useState<Record<string, Record<string, string>>>({});
  const [reuseConsent, setReuseConsent] = useState<Record<string, boolean>>({});

  const batchQuery = useQuery({
    queryKey: ["batch", batchId],
    queryFn: () => api.getBatch(batchId),
    refetchInterval: (query) => {
      const status = (query.state.data as BatchDetailOut | undefined)?.status;
      return status === "running" || status === "queued" ? 3000 : false;
    },
  });
  const batch = batchQuery.data;

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["batch", batchId] });
    await queryClient.invalidateQueries({ queryKey: ["batches"] });
    await queryClient.invalidateQueries({ queryKey: ["applications"] });
  };

  const actionMutation = useMutation({
    mutationFn: (action: "start" | "pause" | "resume" | "cancel") => {
      if (action === "start") return api.startBatch(batchId);
      if (action === "pause") return api.pauseBatch(batchId);
      if (action === "resume") return api.resumeBatch(batchId);
      return api.cancelBatch(batchId);
    },
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(errorMessage(err, "Batch action failed.")),
  });

  const retryMutation = useMutation({
    mutationFn: (itemId: string) => api.retryBatchItem(batchId, itemId),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(errorMessage(err, "Retry failed.")),
  });

  const attemptMutation = useMutation({
    mutationFn: (args: { itemId: string; dryRun: boolean }) =>
      api.createApplyAttempt(batchId, args.itemId, args.dryRun),
    onSuccess: async (attempt, args) => {
      setAttempts((prev) => ({ ...prev, [args.itemId]: attempt }));
      await invalidate();
    },
    onError: (err) => setMessage(errorMessage(err, "Apply attempt failed.")),
  });

  const handoffMutation = useMutation({
    mutationFn: (itemId: string) =>
      api.batchHandoff(batchId, itemId, handoffValues[itemId] ?? {}, reuseConsent[itemId] ?? false),
    onSuccess: async (attempt, itemId) => {
      setAttempts((prev) => ({ ...prev, [itemId]: attempt }));
      await invalidate();
    },
    onError: (err) => setMessage(errorMessage(err, "Handoff failed — sensitive values are never accepted here.")),
  });

  if (batchQuery.isLoading) return <p className="muted">Loading batch…</p>;
  if (batchQuery.isError || !batch)
    return (
      <section className="page">
        <p className="error">Could not load this batch.</p>
        <Link to="/app/batches">← All batches</Link>
      </section>
    );

  const busy = actionMutation.isPending;

  return (
    <section className="page">
      <header className="page-head">
        <Link to="/app/batches">← All batches</Link>
        <h1 style={{ marginTop: "0.5rem" }}>Batch {shortId(batch.id)}</h1>
        <p className="muted">
          Status <span className="badge">{batch.status}</span> · total {batch.total} · succeeded{" "}
          {batch.succeeded} · failed {batch.failed} · skipped {batch.skipped} · awaiting you{" "}
          {batch.awaiting_user}
          {batch.estimated_cost_usd != null ? ` · est. $${batch.estimated_cost_usd.toFixed(2)}` : ""}
        </p>
      </header>

      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}

      <div className="actions left">
        {batch.status === "draft" ? (
          <button type="button" className="button" disabled={busy} onClick={() => actionMutation.mutate("start")}>
            Start generation
          </button>
        ) : null}
        {batch.status === "running" ? (
          <button type="button" className="button secondary" disabled={busy} onClick={() => actionMutation.mutate("pause")}>
            Pause
          </button>
        ) : null}
        {batch.status === "paused" ? (
          <button type="button" className="button" disabled={busy} onClick={() => actionMutation.mutate("resume")}>
            Resume
          </button>
        ) : null}
        {["draft", "running", "paused", "queued"].includes(batch.status) ? (
          <button type="button" className="button secondary" disabled={busy} onClick={() => actionMutation.mutate("cancel")}>
            Cancel
          </button>
        ) : null}
      </div>

      {batch.preflight ? (
        <div className="card">
          <h2>Preflight</h2>
          <p className="muted">
            Accepted {batch.preflight.accepted.length} of {batch.preflight.total_requested} ·
            estimated cost ${batch.preflight.estimated_cost_usd.toFixed(2)}
          </p>
          {batch.preflight.quota ? (
            <p className="muted">
              Remaining quota:{" "}
              {quotaRemaining(batch.preflight.quota.quotas.monthly_generation_limit)} generations ·{" "}
              {quotaRemaining(batch.preflight.quota.quotas.monthly_application_limit)} applications ·{" "}
              {quotaRemaining(batch.preflight.quota.quotas.daily_batch_limit)} batches today ·{" "}
              {batch.preflight.quota.sufficient ? "sufficient" : "insufficient"}
            </p>
          ) : null}
          <p className="muted">
            Portals: {(batch.preflight.portals ?? []).join(", ") || "none"}
            {batch.preflight.consents_required?.length
              ? ` · consent required: ${batch.preflight.consents_required.join(", ")}`
              : " · no portal consent needed"}
          </p>
          {batch.preflight.exclusions.length ? (
            <ul>
              {batch.preflight.exclusions.map((ex, idx) => (
                <li key={`${ex.job_id}-${idx}`}>
                  <Link to={`/app/jobs/${ex.job_id}`}>{shortId(ex.job_id)}</Link>: {ex.reason}
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">No exclusions.</p>
          )}
        </div>
      ) : null}

      <div className="list">
        {batch.items.map((item) => (
          <BatchItemCard
            key={item.id}
            item={item}
            attempt={attempts[item.id]}
            handoffValue={(field) => handoffValues[item.id]?.[field] ?? ""}
            onHandoffChange={(field, value) =>
              setHandoffValues((prev) => ({
                ...prev,
                [item.id]: { ...(prev[item.id] ?? {}), [field]: value },
              }))
            }
            reuseConsent={reuseConsent[item.id] ?? false}
            onReuseChange={(value) => setReuseConsent((prev) => ({ ...prev, [item.id]: value }))}
            onRetry={() => retryMutation.mutate(item.id)}
            onDryRun={() => attemptMutation.mutate({ itemId: item.id, dryRun: true })}
            onRealApply={() => attemptMutation.mutate({ itemId: item.id, dryRun: false })}
            onHandoff={() => handoffMutation.mutate(item.id)}
            busy={retryMutation.isPending || attemptMutation.isPending || handoffMutation.isPending}
          />
        ))}
        {batch.items.length === 0 ? <p className="muted">This batch has no items.</p> : null}
      </div>
    </section>
  );
}

function quotaRemaining(metric?: QuotaMetric): string {
  if (!metric || metric.limit === null) return "unlimited";
  return String(metric.remaining ?? Math.max(0, metric.limit - metric.used));
}

interface ItemCardProps {
  item: BatchItemOut;
  attempt?: ApplyAttemptOut;
  handoffValue: (field: string) => string;
  onHandoffChange: (field: string, value: string) => void;
  reuseConsent: boolean;
  onReuseChange: (value: boolean) => void;
  onRetry: () => void;
  onDryRun: () => void;
  onRealApply: () => void;
  onHandoff: () => void;
  busy: boolean;
}

function BatchItemCard(props: ItemCardProps) {
  const { item, attempt } = props;
  const evidence = (attempt?.evidence ?? {}) as Record<string, unknown>;
  const unknownFields = Array.isArray(evidence.unknown_fields)
    ? (evidence.unknown_fields as string[])
    : [];
  const checklist = (evidence.checklist ?? {}) as Record<string, unknown>;
  const fields = (evidence.fields ?? {}) as Record<string, { source?: string }>;
  const browser = (evidence.browser ?? null) as Record<string, unknown> | null;
  const canDryRun = item.stage === "generated" || item.stage === "filling";
  const showHandoff = attempt?.stage === "awaiting_user" && unknownFields.length > 0;

  return (
    <article className="card">
      <div className="row between">
        <div>
          <h3>
            <Link to={`/app/jobs/${item.job_id}`}>Job {shortId(item.job_id)}</Link>
          </h3>
          <p className="muted">
            #{item.position + 1} · attempts {item.attempts}
            {item.message ? ` · ${item.message}` : ""}
          </p>
        </div>
        <span className="badge">{item.stage}</span>
      </div>

      {item.error ? <p className="error">{item.error}</p> : null}

      <div className="actions left">
        {item.stage === "failed" ? (
          <button type="button" className="button secondary small" disabled={props.busy} onClick={props.onRetry}>
            Retry item
          </button>
        ) : null}
        {canDryRun ? (
          <button type="button" className="button secondary small" disabled={props.busy} onClick={props.onDryRun}>
            Dry-run apply
          </button>
        ) : null}
        {canDryRun ? (
          <button
            type="button"
            className="button secondary small"
            disabled={props.busy}
            onClick={props.onRealApply}
            title="Requires auto-apply consent and a ToS-reviewed adapter"
          >
            Attempt real apply
          </button>
        ) : null}
        {item.generation_id ? (
          <Link className="button secondary small" to={`/app/generate/${item.job_id}`}>
            View generation
          </Link>
        ) : null}
        {item.application_id ? <span className="chip">application recorded</span> : null}
      </div>

      {attempt ? (
        <div style={{ marginTop: "1rem" }}>
          <p>
            Apply attempt: <span className="badge">{attempt.stage}</span>{" "}
            <span className="muted">
              {attempt.dry_run ? "dry run" : "real run"} · resume v{attempt.resume_version}
            </span>
          </p>
          {attempt.error ? <p className="error">{attempt.error}</p> : null}
          {evidence.submitted === true ? (
            <p className="notice" role="status">
              Submitted — confirmation recorded
              {typeof evidence.confirmation_hash === "string"
                ? ` (${shortId(evidence.confirmation_hash)})`
                : ""}
            </p>
          ) : null}
          {browser ? (
            <p className="muted">
              Browser: {String(browser.outcome ?? "")}
              {browser.blocker ? ` · blocked on ${String(browser.blocker)} (live view not wired yet)` : ""}
              {browser.screenshot_key ? ` · screenshot ${String(browser.screenshot_key).split("/").pop()}` : ""}
            </p>
          ) : null}
          {Object.keys(fields).length ? (
            <p className="muted">
              {Object.entries(fields)
                .map(([name, meta]) => `${name} ← ${meta?.source ?? "?"}`)
                .join(" · ")}
            </p>
          ) : null}
          {Object.keys(checklist).length ? (
            <div className="breakdown" aria-label="Pre-submit checklist">
              {Object.entries(checklist).map(([key, value]) => (
                <span key={key} className={value ? "chip" : "chip warn"}>
                  {value ? "✓" : "✗"} {key}
                </span>
              ))}
            </div>
          ) : null}

          {attempt.stage !== "submitted" ? <LiveViewPanel attemptId={attempt.id} /> : null}

          {showHandoff ? (
            <form
              className="form-grid"
              onSubmit={(e) => {
                e.preventDefault();
                props.onHandoff();
              }}
            >
              <p className="muted" style={{ gridColumn: "1 / -1" }}>
                Waiting for you: {unknownFields.join(", ")}. Sensitive values (OTP, passwords,
                CAPTCHA) are never entered here — those happen in the portal/live view.
              </p>
              {unknownFields.map((field) => (
                <label key={field}>
                  {field}
                  <input
                    aria-label={field}
                    value={props.handoffValue(field)}
                    onChange={(e) => props.onHandoffChange(field, e.target.value)}
                  />
                </label>
              ))}
              <label>
                <span>
                  <input
                    type="checkbox"
                    checked={props.reuseConsent}
                    onChange={(e) => props.onReuseChange(e.target.checked)}
                  />{" "}
                  Save these answers for reuse (consented answer bank)
                </span>
              </label>
              <button type="submit" className="button small" disabled={props.busy}>
                Submit answers
              </button>
            </form>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

function LiveViewPanel({ attemptId }: { attemptId: string }) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [expiresAt, setExpiresAt] = useState<string | null>(null);
  const [frameUrl, setFrameUrl] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [fillField, setFillField] = useState("email");
  const [fillValue, setFillValue] = useState("");
  const frameUrlRef = useRef<string | null>(null);

  const fetchFrame = async () => {
    try {
      const blob = await api.liveViewFrame(attemptId);
      const url = URL.createObjectURL(blob);
      if (frameUrlRef.current) URL.revokeObjectURL(frameUrlRef.current);
      frameUrlRef.current = url;
      setFrameUrl(url);
    } catch {
      // Session may have expired; polling will surface it via the next action.
    }
  };

  useEffect(() => {
    if (!sessionId) return;
    void fetchFrame();
    const timer = window.setInterval(() => void fetchFrame(), 2000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, attemptId]);

  useEffect(
    () => () => {
      if (frameUrlRef.current) URL.revokeObjectURL(frameUrlRef.current);
    },
    [],
  );

  const openMutation = useMutation({
    mutationFn: () => api.createLiveView(attemptId),
    onSuccess: (data) => {
      setSessionId(data.session_id);
      setExpiresAt(data.expires_at);
      setMessage("Live view open — complete any OTP/CAPTCHA step in the portal page, then resume the attempt.");
    },
    onError: (err) =>
      setMessage(errorMessage(err, "Could not open live view (needs a reviewed adapter + configured worker).")),
  });

  const closeMutation = useMutation({
    mutationFn: () => api.closeLiveView(attemptId),
    onSuccess: () => {
      setSessionId(null);
      setFrameUrl(null);
      setMessage("Live view closed.");
    },
    onError: (err) => setMessage(errorMessage(err, "Could not close live view.")),
  });

  const fillMutation = useMutation({
    mutationFn: () => api.liveViewInput(attemptId, { action: "fill", field: fillField, value: fillValue }),
    onSuccess: async () => {
      setFillValue("");
      await fetchFrame();
    },
    onError: (err) =>
      setMessage(errorMessage(err, "Fill refused — sensitive values are typed in the portal page only.")),
  });

  return (
    <div style={{ marginTop: "1rem" }}>
      {message ? (
        <p className="notice" role="status">
          {message}
        </p>
      ) : null}
      {!sessionId ? (
        <div className="actions left">
          <button
            type="button"
            className="button secondary small"
            disabled={openMutation.isPending}
            onClick={() => openMutation.mutate()}
          >
            Open live view
          </button>
          <span className="muted">Needs a ToS-reviewed adapter, auto-apply consent, and a configured browser worker.</span>
        </div>
      ) : (
        <div>
          {frameUrl ? (
            <img
              src={frameUrl}
              alt="Live view frame"
              style={{ maxWidth: "100%", border: "1px solid #e2e8f0", borderRadius: "0.5rem" }}
            />
          ) : (
            <p className="muted">Waiting for first frame…</p>
          )}
          <p className="muted">
            Session active{expiresAt ? ` until ${new Date(expiresAt).toLocaleTimeString()}` : ""}.
            Type OTP/password values directly in the portal page — never through this panel.
          </p>
          <form
            className="inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              fillMutation.mutate();
            }}
          >
            <select aria-label="Live view field" value={fillField} onChange={(e) => setFillField(e.target.value)}>
              <option value="full_name">full_name</option>
              <option value="email">email</option>
              <option value="phone">phone</option>
              <option value="location">location</option>
            </select>
            <input
              aria-label="Live view value"
              value={fillValue}
              onChange={(e) => setFillValue(e.target.value)}
              placeholder="Value to fill"
            />
            <button type="submit" className="button secondary small" disabled={fillMutation.isPending}>
              Fill field
            </button>
            <button
              type="button"
              className="button secondary small"
              disabled={closeMutation.isPending}
              onClick={() => closeMutation.mutate()}
            >
              Close live view
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
