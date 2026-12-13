import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "../../lib/api";

const STATUSES = ["draft", "ready", "submitted", "interview", "offer", "rejected", "withdrawn"] as const;

export function ApplicationsPage() {
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [noteById, setNoteById] = useState<Record<string, string>>({});

  const appsQuery = useQuery({
    queryKey: ["applications", statusFilter],
    queryFn: () => api.listApplications(statusFilter || undefined),
  });

  const patchMutation = useMutation({
    mutationFn: (args: { id: string; status?: string; note?: string }) =>
      api.patchApplication(args.id, { status: args.status, note: args.note }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["applications"] });
    },
  });

  return (
    <section className="page">
      <header className="page-head">
        <h1>Applications</h1>
        <p className="muted">Track every application and follow-up in one pipeline.</p>
      </header>

      <div className="card filters">
        <label>
          Status
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">All</option>
            {STATUSES.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </select>
        </label>
      </div>

      {appsQuery.isLoading ? <p className="muted">Loading applications…</p> : null}
      {appsQuery.isError ? <p className="error">Could not load applications.</p> : null}

      <div className="list">
        {appsQuery.data?.map((app) => (
          <article key={app.id} className="card">
            <div className="row between">
              <div>
                <h3>
                  {app.job ? <Link to={`/app/jobs/${app.job.id}`}>{app.job.title}</Link> : "Application"}
                </h3>
                <p className="muted">
                  {app.job?.company.name} · {app.method} · {app.applied_at ? new Date(app.applied_at).toLocaleDateString() : "Not submitted yet"}
                </p>
              </div>
              <span className="badge">{app.status}</span>
            </div>

            <div className="actions left">
              {STATUSES.map((status) => (
                <button
                  key={status}
                  type="button"
                  className={`button small ${app.status === status ? "" : "secondary"}`}
                  disabled={app.status === status || patchMutation.isPending}
                  onClick={() => patchMutation.mutate({ id: app.id, status })}
                >
                  {status}
                </button>
              ))}
            </div>

            <form
              className="inline-form"
              onSubmit={(e) => {
                e.preventDefault();
                patchMutation.mutate({ id: app.id, note: noteById[app.id] ?? "" });
                setNoteById((prev) => ({ ...prev, [app.id]: "" }));
              }}
            >
              <input
                value={noteById[app.id] ?? ""}
                onChange={(e) => setNoteById((prev) => ({ ...prev, [app.id]: e.target.value }))}
                placeholder="Add a note (e.g. Phone screen scheduled)"
              />
              <button className="button secondary small" type="submit">
                Add note
              </button>
            </form>
            {app.notes ? <p className="muted">{app.notes}</p> : null}
          </article>
        ))}
        {appsQuery.data && appsQuery.data.length === 0 ? (
          <p className="muted">No applications yet. Tailor a resume from Matches to record your first one.</p>
        ) : null}
      </div>
    </section>
  );
}
