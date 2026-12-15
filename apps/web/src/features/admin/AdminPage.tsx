import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAuth } from "../../app/AuthProvider";
import { api } from "../../lib/api";

const ADAPTER_STATUSES = ["active", "degraded", "disabled"] as const;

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

  const patchMutation = useMutation({
    mutationFn: (args: { id: string; status: string }) =>
      api.patchAdapterAdmin(args.id, args.status),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-portals"] });
      await queryClient.invalidateQueries({ queryKey: ["portals"] });
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Adapter update failed."),
  });

  const setOverrideMutation = useMutation({
    mutationFn: (args: { id: string; limit: number }) =>
      api.setUserQuota(args.id, { monthly_generation_limit: args.limit }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-usage"] });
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
      setMessage(null);
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Replay failed."),
  });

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
                {adapter.status === "disabled" ? (
                  <p className="muted">Disabled: new attempts are blocked at the checklist.</p>
                ) : null}
              </article>
            ))}
          </div>
          <p className="muted">
            Canary dry-runs, drift detection, and per-adapter success metrics are deferred — see
            the Phase 2/3 notes in docs.
          </p>
        </>
      )}
    </section>
  );
}
