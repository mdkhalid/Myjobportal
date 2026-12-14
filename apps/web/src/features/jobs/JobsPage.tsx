import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api } from "../../lib/api";

export function JobsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [q, setQ] = useState(searchParams.get("q") ?? "");
  const [region, setRegion] = useState(searchParams.get("region") ?? "both");
  const [remoteType, setRemoteType] = useState(searchParams.get("remote_type") ?? "");

  const jobsQuery = useQuery({
    queryKey: ["jobs", { q, region, remoteType }],
    queryFn: () => api.listJobs({ q, region, remote_type: remoteType || undefined, limit: 20 }),
  });

  function applyFilters() {
    const next = new URLSearchParams();
    if (q) next.set("q", q);
    if (region !== "both") next.set("region", region);
    if (remoteType) next.set("remote_type", remoteType);
    setSearchParams(next);
  }

  return (
    <section className="page">
      <header className="page-head">
        <h1>Jobs</h1>
        <p className="muted">Search India, international, and remote roles from permitted sources.</p>
      </header>

      <form
        className="card filters"
        onSubmit={(e) => {
          e.preventDefault();
          applyFilters();
        }}
      >
        <label>
          Search
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Python, Backend, React…" />
        </label>
        <label>
          Region
          <select value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="both">India + International</option>
            <option value="india">India</option>
            <option value="international">International</option>
            <option value="remote_global">Remote global</option>
          </select>
        </label>
        <label>
          Work type
          <select value={remoteType} onChange={(e) => setRemoteType(e.target.value)}>
            <option value="">Any</option>
            <option value="remote">Remote</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">Onsite</option>
          </select>
        </label>
        <button className="button" type="submit">
          Search
        </button>
      </form>

      <SavedSearchesCard
        filters={{
          ...(q ? { q } : {}),
          ...(region !== "both" ? { region } : {}),
          ...(remoteType ? { remote_type: remoteType } : {}),
        }}
      />

      {jobsQuery.isLoading ? <p className="muted">Loading jobs…</p> : null}
      {jobsQuery.isError ? <p className="error">Could not load jobs. Try again.</p> : null}

      <div className="list">
        {jobsQuery.data?.items.map((job) => (
          <article key={job.id} className="card row-card">
            <div>
              <h3>
                <Link to={`/app/jobs/${job.id}`}>{job.title}</Link>
              </h3>
              <p className="muted">
                {job.company.name} · {job.location ?? "Location flexible"} · {job.remote_type} · {job.employment_type}
              </p>
              <p className="tags">
                {(job.tags ?? []).slice(0, 6).map((tag) => (
                  <span key={tag} className="chip">
                    {tag}
                  </span>
                ))}
              </p>
            </div>
            <span className="badge">{job.region ?? "global"}</span>
          </article>
        ))}
        {jobsQuery.data && jobsQuery.data.items.length === 0 ? (
          <p className="muted">No jobs match these filters yet. Try broadening the search.</p>
        ) : null}
      </div>
    </section>
  );
}

function SavedSearchesCard({ filters }: { filters: Record<string, string> }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [minScore, setMinScore] = useState("70");
  const [alertsEnabled, setAlertsEnabled] = useState(true);
  const [message, setMessage] = useState<string | null>(null);

  const searchesQuery = useQuery({
    queryKey: ["saved-searches"],
    queryFn: () => api.listSavedSearches(),
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["saved-searches"] });
    await queryClient.invalidateQueries({ queryKey: ["notifications"] });
  };

  const createMutation = useMutation({
    mutationFn: () =>
      api.createSavedSearch({
        name,
        filters,
        min_score: Number(minScore) || 0,
        alerts_enabled: alertsEnabled,
      }),
    onSuccess: async () => {
      setName("");
      setMessage("Saved search created. Evaluate it now or wait for the scheduled check.");
      await invalidate();
    },
    onError: (err) =>
      setMessage(err instanceof Error ? err.message : "Could not save this search."),
  });

  const evaluateMutation = useMutation({
    mutationFn: (id: string) => api.evaluateSavedSearch(id),
    onSuccess: async (result) => {
      setMessage(
        `${result.candidates} candidate(s) at/above threshold, ${result.alerted} new alert(s).`,
      );
      await invalidate();
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Evaluation failed."),
  });

  const evaluateAllMutation = useMutation({
    mutationFn: () => api.evaluateAllSavedSearches(),
    onSuccess: async (result) => {
      setMessage(
        `Evaluated ${result.searches_evaluated} saved search(es): ${result.alerted} new alert(s).`,
      );
      await invalidate();
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Evaluation failed."),
  });

  const patchMutation = useMutation({
    mutationFn: (args: { id: string; alerts_enabled: boolean }) =>
      api.patchSavedSearch(args.id, { alerts_enabled: args.alerts_enabled }),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(err instanceof Error ? err.message : "Update failed."),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteSavedSearch(id),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(err instanceof Error ? err.message : "Delete failed."),
  });

  return (
    <div className="card">
      <div className="row between">
        <h2>Saved searches &amp; alerts</h2>
        <button
          type="button"
          className="button secondary small"
          disabled={evaluateAllMutation.isPending}
          onClick={() => evaluateAllMutation.mutate()}
        >
          Evaluate all now
        </button>
      </div>
      <p className="muted">
        Alerts fire (deduped, in-app) when a match at/above the minimum score satisfies the
        saved filters. The worker also evaluates every 30 minutes.
      </p>
      {message ? (
        <p className="notice" role="status">
          {message}
        </p>
      ) : null}
      <form
        className="filters"
        onSubmit={(e) => {
          e.preventDefault();
          createMutation.mutate();
        }}
      >
        <label>
          Name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Remote backend 70+"
            required
          />
        </label>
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
          <span>
            <input
              type="checkbox"
              checked={alertsEnabled}
              onChange={(e) => setAlertsEnabled(e.target.checked)}
            />{" "}
            Alerts enabled
          </span>
        </label>
        <button type="submit" className="button secondary small" disabled={createMutation.isPending}>
          Save current filters
        </button>
      </form>

      <div className="list" style={{ marginTop: "1rem" }}>
        {searchesQuery.data?.items.map((search) => (
          <article key={search.id} className="row-card">
            <div>
              <strong>{search.name}</strong>{" "}
              <span className="muted">
                ≥{search.min_score}% ·{" "}
                {Object.entries(search.filters)
                  .map(([k, v]) => `${k}=${String(v)}`)
                  .join(", ") || "any filters"}
                {search.last_run_at
                  ? ` · last run ${new Date(search.last_run_at).toLocaleDateString()}`
                  : ""}
              </span>
            </div>
            <div className="actions left">
              <span className={search.alerts_enabled ? "chip" : "chip warn"}>
                {search.alerts_enabled ? "alerts on" : "alerts off"}
              </span>
              <button
                type="button"
                className="button secondary small"
                disabled={evaluateMutation.isPending}
                onClick={() => evaluateMutation.mutate(search.id)}
              >
                Evaluate
              </button>
              <button
                type="button"
                className="button secondary small"
                disabled={patchMutation.isPending}
                onClick={() =>
                  patchMutation.mutate({ id: search.id, alerts_enabled: !search.alerts_enabled })
                }
              >
                {search.alerts_enabled ? "Turn alerts off" : "Turn alerts on"}
              </button>
              <button
                type="button"
                className="button secondary small"
                disabled={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate(search.id)}
              >
                Delete
              </button>
            </div>
          </article>
        ))}
        {searchesQuery.data && searchesQuery.data.items.length === 0 ? (
          <p className="muted">No saved searches yet.</p>
        ) : null}
        {searchesQuery.isError ? <p className="error">Could not load saved searches.</p> : null}
      </div>
    </div>
  );
}

export function JobDetailPage() {
  const { jobId } = useParams();
  const id = jobId ?? "";
  const jobQuery = useQuery({ queryKey: ["job", id], queryFn: () => api.getJob(id), enabled: Boolean(id) });

  if (jobQuery.isLoading) return <p className="muted">Loading job…</p>;
  if (jobQuery.isError || !jobQuery.data) return <p className="error">Job not found.</p>;
  const job = jobQuery.data;

  return (
    <section className="page">
      <header className="page-head">
        <h1>{job.title}</h1>
        <p className="muted">
          {job.company.name} · {job.location ?? ""} · {job.remote_type} · {job.employment_type}
        </p>
      </header>
      <div className="card">
        <h2>Description</h2>
        <div className="description">{job.description_html ? <div dangerouslySetInnerHTML={{ __html: job.description_html }} /> : <p style={{ whiteSpace: "pre-wrap" }}>{job.description}</p>}</div>
        <div className="actions left">
          <a className="button" href={job.apply_url} target="_blank" rel="noreferrer">
            Apply on source site
          </a>
          <Link className="button secondary" to="/app/matches">
            See matches
          </Link>
        </div>
      </div>
    </section>
  );
}
