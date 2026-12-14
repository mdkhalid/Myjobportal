import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useAuth } from "../../app/AuthProvider";
import { api } from "../../lib/api";

const ADAPTER_STATUSES = ["active", "degraded", "disabled"] as const;

export function AdminPage() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [message, setMessage] = useState<string | null>(null);
  const isAdmin = user?.role === "admin";

  const adaptersQuery = useQuery({
    queryKey: ["admin-portals"],
    queryFn: () => api.listAdaptersAdmin(),
    enabled: isAdmin,
  });

  const patchMutation = useMutation({
    mutationFn: (args: { id: string; status: string }) => api.patchAdapterAdmin(args.id, args.status),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["admin-portals"] });
      await queryClient.invalidateQueries({ queryKey: ["portals"] });
    },
    onError: (err) =>
      setMessage(err instanceof Error ? err.message : "Adapter update failed."),
  });

  return (
    <section className="page">
      <header className="page-head">
        <h1>Admin — portal adapters</h1>
        <p className="muted">
          Allowlist control. Disabling an adapter stops new apply attempts immediately (kill
          switch). ToS review status is recorded in adapter config; seeded pilots are{" "}
          <code>not_recorded</code> and cannot receive real submissions yet.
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
            Admin role required. Portal health and the allowlist console are only visible to
            admin accounts.
          </p>
        </div>
      ) : (
        <>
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
            Canary dry-runs, drift detection, and per-adapter success metrics are deferred —
            see the Phase 2/3 notes in docs.
          </p>
        </>
      )}
    </section>
  );
}
