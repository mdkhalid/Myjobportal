import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAuth } from "../../app/AuthProvider";
import { api, type AdminSourceOut } from "../../lib/api";

const ADAPTER_STATUSES = ["active", "degraded", "disabled"] as const;
const SOURCE_TYPES = ["api", "rss", "ats", "manual"] as const;

const CONSENT_SCOPES = [
  "",
  "portal_account",
  "auto_apply",
  "auto_create_accounts",
  "memory_learning",
  "data_processing",
] as const;

function shortId(value: string | null | undefined): string {
  if (!value) return "—";
  return value.length > 18 ? `${value.slice(0, 8)}…${value.slice(-4)}` : value;
}

function displayValue(value: unknown): string {
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text.length > 160 ? `${text.slice(0, 160)}…` : text;
}

export function AdminPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [message, setMessage] = useState<string | null>(null);
  const [userId, setUserId] = useState("");
  const [genLimit, setGenLimit] = useState("");
  const isAdmin = user?.role === "admin";

  const adaptersQuery = useQuery({
    queryKey: ["admin-portals"],
    queryFn: () => api.listAdaptersAdmin(),
    enabled: isAdmin,
  });

  const usageQuery = useQuery({
    queryKey: ["admin-usage"],
    queryFn: () => api.getAdminUsage(),
    enabled: isAdmin,
  });

  const patchSourceMutation = useMutation({
    mutationFn: (args: {
      id: string;
      enabled?: boolean;
      config?: Record<string, unknown>;
    }) => api.patchAdminSource(args.id, { enabled: args.enabled, config: args.config }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-sources"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      setMessage(null);
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Failed to update source."),
  });

  const createSourceMutation = useMutation({
    mutationFn: (payload: {
      name: string;
      type: string;
      config: Record<string, unknown>;
    }) => api.createAdminSource(payload),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-sources"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      setSourceName("");
      setSourceRateLimit("");
      setSourceMaxItems("");
      setSourceMapping("");
      setMessage(null);
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Failed to create source."),
  });

  const deleteSourceMutation = useMutation({
    mutationFn: (id: string) => api.deleteAdminSource(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-sources"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      setMessage("Source deleted.");
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Failed to delete source."),
  });

  const syncSourceMutation = useMutation({
    mutationFn: (id: string) => api.syncAdminSource(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-sources"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      setMessage("Source sync completed.");
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Source sync failed."),
  });

  const patchMutation = useMutation({
    mutationFn: (args: { id: string; status: string }) =>
      api.patchAdapterAdmin(args.id, args.status),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-portals"] });
      await queryClient.invalidateQueries({ queryKey: ["portals"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Adapter update failed."),
  });

  const canaryMutation = useMutation({
    mutationFn: (id: string) => api.runAdapterCanary(id),
    onSuccess: async (adapter) => {
      await queryClient.invalidateQueries({ queryKey: ["admin-portals"] });
      await queryClient.invalidateQueries({ queryKey: ["portals"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      const status = adapter.canary?.status;
      if (status === "passed") {
        setMessage(`Canary passed for ${adapter.name}.`);
      } else if (status === "drift_detected") {
        setMessage(`Canary drift detected for ${adapter.name} — active adapters are degraded.`);
      } else {
        setMessage(`Canary unsupported for ${adapter.name} (no bundled fixture).`);
      }
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Canary run failed."),
  });

  const setOverrideMutation = useMutation({
    mutationFn: (args: { id: string; limit: number }) =>
      api.setUserQuota(args.id, { monthly_generation_limit: args.limit }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-usage"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      setUserId("");
      setGenLimit("");
      setMessage(null);
    },
    onError: (err) =>
      setMessage(err instanceof Error ? err.message : "Failed to set quota override."),
  });

  const clearOverrideMutation = useMutation({
    mutationFn: (id: string) => api.clearUserQuota(id),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-usage"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
    },
    onError: (err) =>
      setMessage(err instanceof Error ? err.message : "Failed to clear override."),
  });

  const tasksQuery = useQuery({
    queryKey: ["admin-tasks"],
    queryFn: () => api.listAdminTasks(),
    enabled: isAdmin,
  });

  const replayTaskMutation = useMutation({
    mutationFn: (taskId: string) => api.replayAdminTask(taskId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-tasks"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      setMessage(null);
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Replay failed."),
  });

  // Consent & agent audit console (F-ADM-07)
  const [consentUserId, setConsentUserId] = useState("");
  const [consentScope, setConsentScope] = useState("");
  const [consentFilter, setConsentFilter] = useState<{ user_id?: string; scope?: string }>({});
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(null);
  const [bgUserId, setBgUserId] = useState("");
  const [bgReason, setBgReason] = useState("");
  const [bgTtl, setBgTtl] = useState("60");
  const [activeGrantId, setActiveGrantId] = useState<string | null>(null);
  const [bgMemory, setBgMemory] = useState<Awaited<ReturnType<typeof api.getBreakGlassMemory>> | null>(
    null,
  );
  const [sourceName, setSourceName] = useState("");
  const [sourceType, setSourceType] = useState<string>("api");
  const [sourceRateLimit, setSourceRateLimit] = useState("");
  const [sourceMaxItems, setSourceMaxItems] = useState("");
  const [feedbackLimit, setFeedbackLimit] = useState(10);
  const [flagEnvironment, setFlagEnvironment] = useState("");
  const [sourceMapping, setSourceMapping] = useState("");

  const consentsQuery = useQuery({
    queryKey: ["admin-consents", consentFilter],
    queryFn: () => api.listAdminConsents(consentFilter),
    enabled: isAdmin,
  });
  const auditQuery = useQuery({
    queryKey: ["admin-audit"],
    queryFn: () => api.listAuditLogs(),
    enabled: isAdmin,
  });
  const agentRunsQuery = useQuery({
    queryKey: ["admin-agent-runs"],
    queryFn: () => api.listAdminAgentRuns(),
    enabled: isAdmin,
  });
  const agentRunQuery = useQuery({
    queryKey: ["admin-agent-run", selectedRunId],
    queryFn: () => api.getAdminAgentRun(selectedRunId ?? ""),
    enabled: isAdmin && Boolean(selectedRunId),
  });
  const batchesQuery = useQuery({
    queryKey: ["admin-batches"],
    queryFn: () => api.listAdminBatches(),
    enabled: isAdmin,
  });

  const sourcesQuery = useQuery({
    queryKey: ["admin-sources"],
    queryFn: () => api.listAdminSources(),
    enabled: isAdmin,
  });
  const feedbackQuery = useQuery({
    queryKey: ["admin-feedback", feedbackLimit],
    queryFn: () => api.getAdminFeedbackSummary(feedbackLimit),
    enabled: isAdmin,
  });
  const flagsQuery = useQuery({
    queryKey: ["admin-flags", flagEnvironment.trim()],
    queryFn: () => api.listAdminFlags(flagEnvironment.trim() || undefined),
    enabled: isAdmin,
  });
  const patchFlagMutation = useMutation({
    mutationFn: (args: { key: string; enabled: boolean; environment: string }) =>
      api.patchAdminFlag(args.key, {
        enabled: args.enabled,
        environment: args.environment,
      }),
    onSuccess: async (flag) => {
      await queryClient.invalidateQueries({ queryKey: ["admin-flags"] });
      await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
      setMessage(
        `Feature flag ${flag.key} ${flag.enabled ? "enabled" : "disabled"} for ${flag.environment}.`,
      );
    },
    onError: (err) =>
      setMessage(err instanceof Error ? err.message : "Failed to update feature flag."),
  });
  const batchQuery = useQuery({
    queryKey: ["admin-batch", selectedBatchId],
    queryFn: () => api.getAdminBatch(selectedBatchId ?? ""),
    enabled: isAdmin && Boolean(selectedBatchId),
  });
  const grantsQuery = useQuery({
    queryKey: ["admin-break-glass"],
    queryFn: () => api.listBreakGlass(),
    enabled: isAdmin,
  });

  const invalidateAuditSurfaces = async () => {
    await queryClient.invalidateQueries({ queryKey: ["admin-audit"] });
    await queryClient.invalidateQueries({ queryKey: ["admin-consents"] });
  };

  const createGrantMutation = useMutation({
    mutationFn: () =>
      api.createBreakGlass({
        user_id: bgUserId.trim(),
        reason: bgReason.trim(),
        ttl_minutes: Number(bgTtl),
      }),
    onSuccess: async (grant) => {
      setActiveGrantId(grant.id);
      setBgMemory(null);
      await queryClient.invalidateQueries({ queryKey: ["admin-break-glass"] });
      await invalidateAuditSurfaces();
      setMessage(null);
    },
    onError: (err) =>
      setMessage(err instanceof Error ? err.message : "Could not create break-glass grant."),
  });

  const revokeGrantMutation = useMutation({
    mutationFn: (grantId: string) => api.revokeBreakGlass(grantId),
    onSuccess: async (_revoked, grantId) => {
      if (activeGrantId === grantId) {
        setActiveGrantId(null);
        setBgMemory(null);
      }
      await queryClient.invalidateQueries({ queryKey: ["admin-break-glass"] });
      await invalidateAuditSurfaces();
      setMessage(null);
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Could not revoke grant."),
  });

  const inspectMemory = async (grantId: string) => {
    try {
      const memory = await api.getBreakGlassMemory(bgUserId.trim(), grantId);
      setBgMemory(memory);
      await invalidateAuditSurfaces();
      setMessage(null);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Break-glass memory read failed.");
    }
  };

  const usage = usageQuery.data;

  return (
    <section className="page">
      <header className="page-head">
        <h1>Admin — portal adapters &amp; usage</h1>
        <p className="muted">
          Allowlist control and cost governance. Disabling an adapter stops new apply attempts
          immediately (kill switch). Seeded pilots are <code>not_recorded</code> for ToS review and
          cannot receive real submissions. Quota overrides raise, lower, or remove per-user
          monthly/daily limits.
        </p>
      </header>

      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}

      {!isAdmin ? (
        <div className="card">
          <p className="notice" role="status">
            Admin role required. Portal health, usage, and the allowlist console are only visible
            to admin accounts.
          </p>
        </div>
      ) : (
        <>
          <h2>Usage &amp; cost</h2>
          {usageQuery.isLoading ? <p className="muted">Loading usage…</p> : null}
          {usageQuery.isError ? <p className="error">Could not load usage dashboard.</p> : null}
          {usage ? (
            <>
              <div className="stat-grid">
                <div className="card stat">
                  <span className="stat-value">{usage.totals.generations}</span>
                  <span className="muted">Generations</span>
                </div>
                <div className="card stat">
                  <span className="stat-value">{usage.totals.applications}</span>
                  <span className="muted">Applications</span>
                </div>
                <div className="card stat">
                  <span className="stat-value">{usage.totals.agent_runs}</span>
                  <span className="muted">Agent runs</span>
                </div>
                <div className="card stat">
                  <span className="stat-value">${usage.totals.cost_usd.toFixed(2)}</span>
                  <span className="muted">Metered cost (month)</span>
                </div>
              </div>

              <div className="card">
                <p className="muted">
                  Budget ${(usage.budget.spent_usd ?? 0).toFixed(2)} / $
                  {(usage.budget.monthly_budget_usd ?? 0).toFixed(2)}
                  {usage.budget.percent != null ? ` · ${usage.budget.percent}% used` : ""} ·{" "}
                  {usage.users} users · {usage.totals.tokens_in + usage.totals.tokens_out} tokens
                </p>

                {usage.by_model.length ? (
                  <div className="breakdown">
                    {usage.by_model.map((m) => (
                      <span key={m.model} className="chip">
                        {m.model}: {m.generations + m.agent_runs} runs · ${m.cost_usd.toFixed(2)}
                      </span>
                    ))}
                  </div>
                ) : null}

                {usage.top_users.length ? (
                  <>
                    <h3>Top users</h3>
                    <ul>
                      {usage.top_users.map((u) => (
                        <li key={u.user_id}>
                          {u.email ?? u.user_id} — {u.generations} generations · $
                          {u.cost_usd.toFixed(2)}
                        </li>
                      ))}
                    </ul>
                  </>
                ) : null}

                <h3>Quota overrides</h3>
                <div className="row">
                  <label>
                    User ID
                    <input
                      aria-label="User ID"
                      value={userId}
                      onChange={(e) => setUserId(e.target.value)}
                      placeholder="user uuid"
                    />
                  </label>
                  <label>
                    Monthly generation limit
                    <input
                      aria-label="Monthly generation limit"
                      type="number"
                      min={1}
                      value={genLimit}
                      onChange={(e) => setGenLimit(e.target.value)}
                      placeholder="200"
                    />
                  </label>
                  <button
                    type="button"
                    className="button"
                    disabled={setOverrideMutation.isPending || !userId.trim() || !genLimit}
                    onClick={() =>
                      setOverrideMutation.mutate({ id: userId.trim(), limit: Number(genLimit) })
                    }
                  >
                    Save override
                  </button>
                </div>
                {setOverrideMutation.isError ? (
                  <p className="error" role="alert">
                    {setOverrideMutation.error instanceof Error
                      ? setOverrideMutation.error.message
                      : "Failed to set override."}
                  </p>
                ) : null}

                {usage.overrides.length ? (
                  <ul>
                    {usage.overrides.map((o) => (
                      <li key={o.user_id} className="row between">
                        <span>
                          {o.email ?? o.user_id}{" "}
                          <span className="muted">{JSON.stringify(o.overrides)}</span>
                        </span>
                        <button
                          type="button"
                          className="button secondary small"
                          disabled={clearOverrideMutation.isPending}
                          onClick={() => clearOverrideMutation.mutate(o.user_id)}
                        >
                          Clear
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="muted">No per-user overrides; global defaults apply.</p>
                )}

                {usage.notes.length ? <p className="muted">{usage.notes.join(" ")}</p> : null}
              </div>
            </>
          ) : null}

          <h2>Task monitor</h2>
          {tasksQuery.isLoading ? <p className="muted">Loading tasks…</p> : null}
          {tasksQuery.isError ? <p className="error">Could not load tasks.</p> : null}
          {tasksQuery.data?.length ? (
            <div className="list">
              {tasksQuery.data.map((task) => {
                const replayable = task.status === "failed" || task.status === "dead";
                return (
                  <article key={task.id} className="card">
                    <div className="row between">
                      <div>
                        <h3>
                          {task.task_name} <span className="muted">· {task.status}</span>
                        </h3>
                        <p className="muted">
                          attempts {task.attempts}
                          {task.error ? ` · ${task.error}` : ""}
                        </p>
                      </div>
                      {replayable ? (
                        <button
                          type="button"
                          className="button secondary small"
                          disabled={replayTaskMutation.isPending}
                          onClick={() => replayTaskMutation.mutate(task.id)}
                        >
                          Replay
                        </button>
                      ) : (
                        <span className="badge">{task.status}</span>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          ) : (
            <p className="muted">No task runs.</p>
          )}

          <h2>Consent audit</h2>
          <div className="card">
            <p className="muted">
              Full consent history by user, scope, or portal — version and timestamp included.
              Consent records are operational metadata; reading memory content still needs
              break-glass below.
            </p>
            <div className="row">
              <label>
                Consent user ID
                <input
                  aria-label="Consent user ID"
                  value={consentUserId}
                  onChange={(e) => setConsentUserId(e.target.value)}
                  placeholder="user uuid (optional)"
                />
              </label>
              <label>
                Scope{" "}
                <select
                  aria-label="Consent scope"
                  value={consentScope}
                  onChange={(e) => setConsentScope(e.target.value)}
                >
                  {CONSENT_SCOPES.map((scope) => (
                    <option key={scope || "all"} value={scope}>
                      {scope || "All"}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                className="button secondary small"
                onClick={() =>
                  setConsentFilter({
                    ...(consentUserId.trim() ? { user_id: consentUserId.trim() } : {}),
                    ...(consentScope ? { scope: consentScope } : {}),
                  })
                }
              >
                Filter consents
              </button>
            </div>
            {consentsQuery.isLoading ? <p className="muted">Loading consents…</p> : null}
            {consentsQuery.isError ? <p className="error">Could not load consent records.</p> : null}
            <ul>
              {consentsQuery.data?.map((consent) => (
                <li key={consent.id}>
                  <span className={consent.granted ? "chip" : "chip warn"}>
                    {consent.scope}: {consent.granted ? "granted" : "denied"}
                  </span>{" "}
                  {consent.user_email ?? shortId(consent.user_id)} · v{consent.version}
                  {consent.adapter_id ? ` · portal ${shortId(consent.adapter_id)}` : ""}
                  {consent.created_at
                    ? ` · ${new Date(consent.created_at).toLocaleDateString()}`
                    : ""}
                </li>
              ))}
            </ul>
            {consentsQuery.data && consentsQuery.data.length === 0 ? (
              <p className="muted">No consent records match.</p>
            ) : null}
          </div>

          <h2>Agent runs</h2>
          {agentRunsQuery.isLoading ? <p className="muted">Loading agent runs…</p> : null}
          {agentRunsQuery.isError ? <p className="error">Could not load agent runs.</p> : null}
          <div className="list">
            {agentRunsQuery.data?.map((run) => (
              <article key={run.id} className="card">
                <div className="row between">
                  <div>
                    <h3>
                      {run.kind} run <span className="muted">· {run.status}</span>
                    </h3>
                    <p className="muted">
                      {run.user_email ?? shortId(run.user_id)} · {run.model ?? "—"} ·{" "}
                      {run.steps} steps
                      {run.tokens_in != null || run.tokens_out != null
                        ? ` · ${(run.tokens_in ?? 0) + (run.tokens_out ?? 0)} tokens`
                        : ""}
                      {run.cost_usd != null ? ` · $${run.cost_usd.toFixed(2)}` : ""}
                      {run.error ? ` · ${run.error}` : ""}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="button secondary small"
                    onClick={() => setSelectedRunId(run.id)}
                  >
                    Inspect run
                  </button>
                </div>
              </article>
            ))}
          </div>
          {agentRunsQuery.data && agentRunsQuery.data.length === 0 ? (
            <p className="muted">No agent runs yet.</p>
          ) : null}
          {selectedRunId && agentRunQuery.isLoading ? (
            <p className="muted">Loading run steps…</p>
          ) : null}
          {agentRunQuery.data ? (
            <div className="card">
              <h3>Run steps (hashes only — no payloads or secrets)</h3>
              <ul>
                {agentRunQuery.data.step_records.map((step) => (
                  <li key={step.idx}>
                    <span className="chip">
                      {step.idx} · {step.tool}
                    </span>{" "}
                    evidence {step.evidence_ok == null ? "n/a" : step.evidence_ok ? "ok" : "failed"}
                    {step.latency_ms != null ? ` · ${step.latency_ms}ms` : ""} · in{" "}
                    {shortId(step.input_hash)} · out {shortId(step.output_hash)}
                  </li>
                ))}
              </ul>
              {agentRunQuery.data.step_records.length === 0 ? (
                <p className="muted">No steps recorded for this run.</p>
              ) : null}
            </div>
          ) : null}

          <h2>Batch monitor</h2>
          {batchesQuery.isLoading ? <p className="muted">Loading batches…</p> : null}
          {batchesQuery.isError ? <p className="error">Could not load batches.</p> : null}
          <div className="list">
            {batchesQuery.data?.map((batch) => (
              <article key={batch.id} className="card">
                <div className="row between">
                  <div>
                    <h3>
                      Batch <span className="muted">· {batch.status}</span>
                    </h3>
                    <p className="muted">
                      {batch.user_email ?? shortId(batch.user_id)} · {batch.succeeded}/
                      {batch.total} succeeded · {batch.failed} failed · {batch.awaiting_user}{" "}
                      awaiting user · {batch.skipped} skipped
                    </p>
                  </div>
                  <button
                    type="button"
                    className="button secondary small"
                    onClick={() => setSelectedBatchId(batch.id)}
                  >
                    View batch
                  </button>
                </div>
              </article>
            ))}
          </div>
          {batchesQuery.data && batchesQuery.data.length === 0 ? (
            <p className="muted">No batches yet.</p>
          ) : null}
          {batchQuery.data ? (
            <div className="card">
              <h3>Batch items</h3>
              <ul>
                {batchQuery.data.items.map((item) => (
                  <li key={item.id}>
                    <span className="chip">
                      {item.position} · {item.stage}
                    </span>{" "}
                    job {shortId(item.job_id)}
                    {item.message ? ` · ${item.message}` : ""}
                    {item.error ? ` · ${item.error}` : ""}
                  </li>
                ))}
              </ul>
              {batchQuery.data.items.length === 0 ? (
                <p className="muted">No items in this batch.</p>
              ) : null}
            </div>
          ) : null}

          <h2>Job sources</h2>
          <p className="muted">
            Source health, per-source metrics, and config CRUD (F-JOB-07/F-ADM-01). Enable/disable
            ingestion sources, edit rate limits and field mapping, create or delete sources, and
            trigger a manual sync.
          </p>
          <div className="card">
            <h3>Add source</h3>
            <div className="form-grid">
              <label>
                Name
                <input
                  aria-label="New source name"
                  value={sourceName}
                  onChange={(e) => setSourceName(e.target.value)}
                  placeholder="remotive"
                />
              </label>
              <label>
                Type
                <select
                  aria-label="New source type"
                  value={sourceType}
                  onChange={(e) => setSourceType(e.target.value)}
                >
                  {SOURCE_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {type}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Rate limit / min
                <input
                  aria-label="New source rate limit"
                  type="number"
                  min={1}
                  max={600}
                  value={sourceRateLimit}
                  onChange={(e) => setSourceRateLimit(e.target.value)}
                />
              </label>
              <label>
                Max items / sync
                <input
                  aria-label="New source max items"
                  type="number"
                  min={1}
                  max={500}
                  value={sourceMaxItems}
                  onChange={(e) => setSourceMaxItems(e.target.value)}
                />
              </label>
            </div>
            <label>
              Mapping (JSON, optional)
              <input
                aria-label="New source mapping"
                value={sourceMapping}
                onChange={(e) => setSourceMapping(e.target.value)}
                placeholder='{"title": "position"}'
              />
            </label>
            <button
              type="button"
              className="button small"
              disabled={createSourceMutation.isPending || !sourceName.trim()}
              onClick={() => {
                try {
                  const config = buildSourceConfig(
                    sourceRateLimit,
                    sourceMaxItems,
                    "",
                    sourceMapping,
                  );
                  createSourceMutation.mutate({
                    name: sourceName.trim(),
                    type: sourceType,
                    config,
                  });
                } catch (err) {
                  setMessage(err instanceof Error ? err.message : "Invalid source config.");
                }
              }}
            >
              Add source
            </button>
          </div>
          {sourcesQuery.isLoading ? <p className="muted">Loading sources?</p> : null}
          {sourcesQuery.isError ? <p className="error">Could not load sources.</p> : null}
          <div className="list">
            {sourcesQuery.data?.map((source) => (
              <SourceAdminCard
                key={source.id}
                source={source}
                busy={
                  patchSourceMutation.isPending ||
                  syncSourceMutation.isPending ||
                  deleteSourceMutation.isPending
                }
                onToggle={() =>
                  patchSourceMutation.mutate({ id: source.id, enabled: !source.enabled })
                }
                onSync={() => syncSourceMutation.mutate(source.id)}
                onDelete={() => deleteSourceMutation.mutate(source.id)}
                onSaveConfig={(config) => patchSourceMutation.mutate({ id: source.id, config })}
              />
            ))}
          </div>
          {sourcesQuery.data && sourcesQuery.data.length === 0 ? (
            <p className="muted">No sources registered yet.</p>
          ) : null}

          <h2>Feature flags</h2>
          <p className="muted">
            Per-environment feature flags (F-ADM-05): auto-apply, account creation, alerts, new
            sources and prompt variants. Overrides are stored by environment and audited.
          </p>
          <div
            className="row"
            style={{ gap: "0.75rem", alignItems: "flex-end", flexWrap: "wrap" }}
          >
            <label>
              Environment
              <input
                aria-label="Flag environment"
                value={flagEnvironment}
                onChange={(e) => setFlagEnvironment(e.target.value)}
                placeholder="active deployment (e.g. dev)"
              />
            </label>
            <button
              type="button"
              className="button secondary small"
              onClick={() => {
                void queryClient.invalidateQueries({ queryKey: ["admin-flags"] });
              }}
            >
              Refresh flags
            </button>
          </div>
          {flagsQuery.isLoading ? <p className="muted">Loading feature flags?</p> : null}
          {flagsQuery.isError ? (
            <p className="error">Could not load feature flags.</p>
          ) : null}
          {flagsQuery.data ? (
            <div className="list">
              {flagsQuery.data.map((flag) => (
                <div key={`${flag.environment}:${flag.key}`} className="card">
                  <div className="row between">
                    <div>
                      <h3>
                        {flag.key}{" "}
                        <span className="muted">({flag.environment})</span>
                      </h3>
                      <p className="muted">{flag.description}</p>
                      <p className="muted">
                        {flag.source === "db" ? "DB override" : "env default"} — default{" "}
                        {flag.default_enabled ? "on" : "off"}
                        {flag.updated_by ? ` — updated by ${shortId(flag.updated_by)}` : ""}
                        {flag.updated_at
                          ? ` — ${new Date(flag.updated_at).toLocaleString()}`
                          : ""}
                      </p>
                    </div>
                    <label className="row" style={{ gap: "0.4rem", alignItems: "center" }}>
                      <input
                        type="checkbox"
                        aria-label={`Toggle ${flag.key}`}
                        checked={flag.enabled}
                        disabled={patchFlagMutation.isPending}
                        onChange={(e) =>
                          patchFlagMutation.mutate({
                            key: flag.key,
                            enabled: e.target.checked,
                            environment: flag.environment,
                          })
                        }
                      />
                      <span className="badge">{flag.enabled ? "enabled" : "disabled"}</span>
                    </label>
                  </div>
                </div>
              ))}
            </div>
          ) : null}
          {flagsQuery.data && flagsQuery.data.length === 0 ? (
            <p className="muted">No feature flags returned.</p>
          ) : null}

          <h2>Match feedback</h2>
          <p className="muted">Aggregated save/dismiss/apply feedback signals (F-MATCH-05).</p>
          <div
            className="row"
            style={{ gap: "0.75rem", alignItems: "center", flexWrap: "wrap" }}
          >
            <label>
              Signals per list
              <select
                aria-label="Feedback signal limit"
                value={feedbackLimit}
                onChange={(e) => setFeedbackLimit(Number(e.target.value))}
              >
                {[5, 10, 25, 50].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="button secondary small"
              onClick={() => {
                void queryClient.invalidateQueries({ queryKey: ["admin-feedback"] });
              }}
            >
              Refresh feedback
            </button>
          </div>
          {feedbackQuery.isLoading ? <p className="muted">Loading feedback?</p> : null}
          {feedbackQuery.isError ? <p className="error">Could not load feedback summary.</p> : null}
          {feedbackQuery.data ? (
            <div className="card">
              {feedbackQuery.data.totals.length === 0 ? (
                <p className="muted">
                  No feedback yet. Saved, dismissed, viewed and applied match signals will
                  appear here.
                </p>
              ) : (
                <>
                  <div className="row" style={{ gap: "1rem", flexWrap: "wrap" }}>
                    {feedbackQuery.data.totals.map((t) => (
                      <span key={t.action} className="chip">
                        {t.action}: {t.count}
                      </span>
                    ))}
                  </div>
                  <div
                    className="row"
                    style={{
                      gap: "2rem",
                      marginTop: "0.75rem",
                      alignItems: "flex-start",
                      flexWrap: "wrap",
                    }}
                  >
                    {(
                      [
                        ["Top saved companies", feedbackQuery.data.top_saved_companies],
                        [
                          "Top dismissed companies",
                          feedbackQuery.data.top_dismissed_companies,
                        ],
                        ["Top applied companies", feedbackQuery.data.top_applied_companies],
                      ] as const
                    ).map(([title, rows]) => (
                      <div key={title}>
                        <strong>{title}</strong>
                        <ul>
                          {rows.map((c) => (
                            <li key={c.company}>
                              {c.company} ({c.count})
                            </li>
                          ))}
                          {rows.length === 0 ? (
                            <li className="muted">No signals yet.</li>
                          ) : null}
                        </ul>
                      </div>
                    ))}
                  </div>
                  <div style={{ marginTop: "0.75rem" }}>
                    <strong>Recent signals</strong>
                    <ul>
                      {feedbackQuery.data.recent_signals.map((sig) => (
                        <li key={sig.id}>
                          <span className="chip">{sig.action}</span>{" "}
                          {sig.company ?? "unknown company"}
                          {sig.job_id ? ` · job ${shortId(sig.job_id)}` : ""}{" "}
                          <span className="muted">
                            user {shortId(sig.user_id)} · weight {sig.weight.toFixed(2)}
                            {sig.created_at
                              ? ` · ${new Date(sig.created_at).toLocaleString()}`
                              : ""}
                          </span>
                        </li>
                      ))}
                      {feedbackQuery.data.recent_signals.length === 0 ? (
                        <li className="muted">No recent signals.</li>
                      ) : null}
                    </ul>
                  </div>
                </>
              )}
            </div>
          ) : null}

          <h2>Audit log</h2>
          <div className="card">
            <p className="muted">
              Append-only record of admin actions (adapter changes, quota overrides, task
              replays, break-glass grants and accesses).
            </p>
            {auditQuery.isLoading ? <p className="muted">Loading audit log…</p> : null}
            {auditQuery.isError ? <p className="error">Could not load audit log.</p> : null}
            <ul>
              {auditQuery.data?.map((row) => (
                <li key={row.id}>
                  <span className="chip">{row.action}</span> {row.entity}
                  {row.entity_id ? ` ${shortId(row.entity_id)}` : ""} · actor{" "}
                  {shortId(row.actor_id)}
                  {row.created_at ? ` · ${new Date(row.created_at).toLocaleString()}` : ""}{" "}
                  <span className="muted">{displayValue(row.metadata)}</span>
                </li>
              ))}
            </ul>
            {auditQuery.data && auditQuery.data.length === 0 ? (
              <p className="muted">No audit entries yet.</p>
            ) : null}
          </div>

          <h2>Break-glass access</h2>
          <div className="card">
            <p className="muted">
              Reading a user&apos;s memory content requires an explicit, reason-bound,
              time-limited grant. Creation, every memory read, and revocation are
              audit-logged. Grants only authorize the admin who created them, for that one
              user.
            </p>
            <div className="form-grid">
              <label>
                Break-glass user ID
                <input
                  aria-label="Break-glass user ID"
                  value={bgUserId}
                  onChange={(e) => setBgUserId(e.target.value)}
                  placeholder="user uuid"
                />
              </label>
              <label>
                Reason (min. 10 characters)
                <input
                  aria-label="Break-glass reason"
                  value={bgReason}
                  onChange={(e) => setBgReason(e.target.value)}
                  placeholder="support ticket 1234 investigation"
                />
              </label>
              <label>
                TTL{" "}
                <select
                  aria-label="Break-glass TTL"
                  value={bgTtl}
                  onChange={(e) => setBgTtl(e.target.value)}
                >
                  <option value="60">1 hour</option>
                  <option value="240">4 hours</option>
                  <option value="1440">24 hours</option>
                </select>
              </label>
            </div>
            <div className="actions left">
              <button
                type="button"
                className="button"
                disabled={
                  createGrantMutation.isPending ||
                  !bgUserId.trim() ||
                  bgReason.trim().length < 10
                }
                onClick={() => createGrantMutation.mutate()}
              >
                Create break-glass grant
              </button>
              {activeGrantId ? (
                <>
                  <button
                    type="button"
                    className="button secondary small"
                    onClick={() => void inspectMemory(activeGrantId)}
                  >
                    Inspect memory (break-glass)
                  </button>
                  <button
                    type="button"
                    className="button secondary small"
                    disabled={revokeGrantMutation.isPending}
                    onClick={() => revokeGrantMutation.mutate(activeGrantId)}
                  >
                    Revoke grant
                  </button>
                </>
              ) : null}
            </div>
            {grantsQuery.data && grantsQuery.data.length ? (
              <ul>
                {grantsQuery.data.map((grant) => (
                  <li key={grant.id}>
                    <span className="chip warn">break-glass</span> {grant.user_email ?? shortId(grant.user_id)} ·{" "}
                    {grant.reason} · expires{" "}
                    {grant.expires_at ? new Date(grant.expires_at).toLocaleString() : "—"}{" "}
                    <button
                      type="button"
                      className="button secondary small"
                      disabled={revokeGrantMutation.isPending}
                      onClick={() => revokeGrantMutation.mutate(grant.id)}
                    >
                      Revoke
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
            {bgMemory ? (
              <div>
                <p className="muted">
                  Break-glass memory read at {new Date(bgMemory.exported_at).toLocaleString()} ·{" "}
                  {bgMemory.facts.length} facts · {bgMemory.answers.length} answers ·{" "}
                  {bgMemory.events.length} events
                </p>
                <ul>
                  {bgMemory.facts.slice(0, 5).map((fact, idx) => (
                    <li key={idx}>
                      {String(fact.fact_key ?? "fact")} · {displayValue(fact.value)}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>

          <h2>Portal adapters</h2>
          {adaptersQuery.isLoading ? <p className="muted">Loading adapters…</p> : null}
          {adaptersQuery.isError ? <p className="error">Could not load adapters.</p> : null}
          <div className="list">
            {adaptersQuery.data?.map((adapter) => (
              <article key={adapter.id} className="card">
                <div className="row between">
                  <div>
                    <h3>
                      {adapter.name} <span className="muted">· {adapter.domain}</span>
                    </h3>
                    <p className="muted">
                      v{adapter.version} · {adapter.account_count} connected account
                      {adapter.account_count === 1 ? "" : "s"}
                    </p>
                  </div>
                  <span className="badge">{adapter.status}</span>
                </div>
                <div className="breakdown">
                  {adapter.capabilities.map((cap) => (
                    <span key={cap} className="chip">
                      {cap}
                    </span>
                  ))}
                  <span className="chip">ToS: {adapter.tos_review_status ?? "unknown"}</span>
                </div>
                <label>
                  Status{" "}
                  <select
                    aria-label={`Status for ${adapter.name}`}
                    value={adapter.status}
                    disabled={patchMutation.isPending}
                    onChange={(e) =>
                      patchMutation.mutate({ id: adapter.id, status: e.target.value })
                    }
                  >
                    {ADAPTER_STATUSES.map((status) => (
                      <option key={status} value={status}>
                        {status}
                      </option>
                    ))}
                  </select>
                </label>
                <div>
                  {adapter.canary ? (
                    <>
                      <p className="muted">
                        Last canary: {adapter.canary.status}
                        {adapter.canary.ran_at
                          ? ` · ${new Date(adapter.canary.ran_at).toLocaleString()}`
                          : ""}
                        {adapter.canary.fixture_version
                          ? ` · fixtures ${adapter.canary.fixture_version}`
                          : ""}
                      </p>
                      {adapter.canary.failure_reasons.length > 0 ? (
                        <ul>
                          {adapter.canary.failure_reasons.map((reason) => (
                            <li key={reason} className="error">
                              {reason}
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </>
                  ) : (
                    <p className="muted">No canary run recorded yet.</p>
                  )}
                  <button
                    type="button"
                    onClick={() => canaryMutation.mutate(adapter.id)}
                    disabled={canaryMutation.isPending}
                  >
                    {canaryMutation.isPending ? "Running canary…" : "Run canary (fixture dry-run)"}
                  </button>
                </div>
                {adapter.status === "disabled" ? (
                  <p className="muted">Disabled: new attempts are blocked at the checklist.</p>
                ) : null}
              </article>
            ))}
          </div>
          <p className="muted">
            Canary dry-runs replay bundled offline fixtures only (no live portal access). Drift
            marks active adapters degraded and is audited; re-enable manually after a passing
            canary. Per-adapter success/handoff metrics remain deferred to Phase 3.
          </p>
        </>
      )}
    </section>
  );
}

function buildSourceConfig(
  rateLimit: string,
  maxItems: string,
  timeout: string,
  mappingText: string,
): Record<string, unknown> {
  const config: Record<string, unknown> = {};
  const parseInteger = (label: string, raw: string): number | undefined => {
    if (!raw.trim()) return undefined;
    const value = Number(raw);
    if (!Number.isInteger(value)) {
      throw new Error(`${label} must be an integer.`);
    }
    return value;
  };
  const rate = parseInteger("Rate limit", rateLimit);
  if (rate !== undefined) config.rate_limit_per_minute = rate;
  const maxItemsValue = parseInteger("Max items", maxItems);
  if (maxItemsValue !== undefined) config.max_items_per_sync = maxItemsValue;
  const timeoutValue = parseInteger("Timeout", timeout);
  if (timeoutValue !== undefined) config.request_timeout_seconds = timeoutValue;
  if (mappingText.trim()) {
    let parsed: unknown;
    try {
      parsed = JSON.parse(mappingText);
    } catch {
      throw new Error("Mapping must be valid JSON.");
    }
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
      throw new Error("Mapping must be a JSON object.");
    }
    config.mapping = parsed;
  }
  return config;
}

interface SourceAdminCardProps {
  source: AdminSourceOut;
  busy: boolean;
  onToggle: () => void;
  onSync: () => void;
  onDelete: () => void;
  onSaveConfig: (config: Record<string, unknown>) => void;
}

function SourceAdminCard({
  source,
  busy,
  onToggle,
  onSync,
  onDelete,
  onSaveConfig,
}: SourceAdminCardProps) {
  const [editing, setEditing] = useState(false);
  const [rateLimit, setRateLimit] = useState("");
  const [maxItems, setMaxItems] = useState("");
  const [requestTimeout, setRequestTimeout] = useState("");
  const [mappingText, setMappingText] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const config = source.config ?? {};
  const mapping = config.mapping;
  const mappingCount =
    typeof mapping === "object" && mapping !== null && !Array.isArray(mapping)
      ? Object.keys(mapping).length
      : 0;

  const startEdit = () => {
    setRateLimit(
      config.rate_limit_per_minute != null ? String(config.rate_limit_per_minute) : "",
    );
    setMaxItems(config.max_items_per_sync != null ? String(config.max_items_per_sync) : "");
    setRequestTimeout(
      config.request_timeout_seconds != null ? String(config.request_timeout_seconds) : "",
    );
    setMappingText(mapping ? JSON.stringify(mapping) : "");
    setFormError(null);
    setEditing(true);
  };

  const saveConfig = () => {
    try {
      onSaveConfig(buildSourceConfig(rateLimit, maxItems, requestTimeout, mappingText));
      setFormError(null);
      setEditing(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Invalid source config.");
    }
  };

  return (
    <article className="card">
      <div className="row between">
        <div>
          <h3>
            {source.name} <span className="muted">· {source.type}</span>
          </h3>
          <p className="muted">
            {source.enabled ? "enabled" : "disabled"} · {source.active_job_count} active /{" "}
            {source.job_count} jobs · {source.expired_job_count} expired ·{" "}
            {source.archived_job_count} archived · {source.jobs_last_24h} new/24h ·{" "}
            {source.jobs_last_7d} new/7d
            {source.last_synced_at
              ? ` · synced ${new Date(source.last_synced_at).toLocaleString()}`
              : " · never synced"}
            {source.last_error ? ` · error: ${source.last_error}` : ""}
          </p>
        </div>
        <span className="badge">{source.health}</span>
      </div>
      <p className="muted">
        Config: rate limit{" "}
        {typeof config.rate_limit_per_minute === "number"
          ? config.rate_limit_per_minute
          : "default"}
        /min · max items{" "}
        {typeof config.max_items_per_sync === "number"
          ? config.max_items_per_sync
          : "default"}
        /sync · timeout{" "}
        {typeof config.request_timeout_seconds === "number"
          ? config.request_timeout_seconds
          : "default"}
        s · {mappingCount} mapping entries
      </p>
      <div className="row">
        <button
          type="button"
          className="button secondary small"
          disabled={busy}
          onClick={onToggle}
        >
          {source.enabled ? "Disable" : "Enable"}
        </button>
        <button
          type="button"
          className="button small"
          disabled={busy || !source.enabled}
          onClick={onSync}
        >
          Sync now
        </button>
        <button
          type="button"
          className="button secondary small"
          disabled={busy}
          onClick={() => (editing ? setEditing(false) : startEdit())}
        >
          {editing ? "Cancel edit" : "Edit config"}
        </button>
        <button
          type="button"
          className="button secondary small"
          disabled={busy}
          onClick={onDelete}
        >
          Delete
        </button>
      </div>
      {editing ? (
        <div>
          <div className="form-grid">
            <label>
              Rate limit / min
              <input
                aria-label={`${source.name} rate limit`}
                type="number"
                min={1}
                max={600}
                value={rateLimit}
                onChange={(e) => setRateLimit(e.target.value)}
              />
            </label>
            <label>
              Max items / sync
              <input
                aria-label={`${source.name} max items`}
                type="number"
                min={1}
                max={500}
                value={maxItems}
                onChange={(e) => setMaxItems(e.target.value)}
              />
            </label>
            <label>
              Timeout (s)
              <input
                aria-label={`${source.name} timeout`}
                type="number"
                min={1}
                max={300}
                value={requestTimeout}
                onChange={(e) => setRequestTimeout(e.target.value)}
              />
            </label>
          </div>
          <label>
            Mapping (JSON)
            <input
              aria-label={`${source.name} mapping`}
              value={mappingText}
              onChange={(e) => setMappingText(e.target.value)}
              placeholder='{"title": "position"}'
            />
          </label>
          {formError ? <p className="error">{formError}</p> : null}
          <button type="button" className="button small" disabled={busy} onClick={saveConfig}>
            Save config
          </button>
        </div>
      ) : null}
    </article>
  );
}
