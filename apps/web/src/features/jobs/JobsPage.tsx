import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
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
