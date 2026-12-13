import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "../../lib/api";

export function MatchesPage() {
  const queryClient = useQueryClient();
  const [minScore, setMinScore] = useState("0");
  const [taskMessage, setTaskMessage] = useState<string | null>(null);

  const resumesQuery = useQuery({ queryKey: ["resumes"], queryFn: () => api.listResumes() });
  const masterId = resumesQuery.data?.find((r) => r.parse_status === "parsed")?.id;

  const matchesQuery = useQuery({
    queryKey: ["matches", { minScore }],
    queryFn: () => api.listMatches({ min_score: minScore === "0" ? undefined : Number(minScore), limit: 20 }),
  });

  const runMutation = useMutation({
    mutationFn: () => api.runMatches(masterId),
    onSuccess: async (result) => {
      setTaskMessage(`Matching started (${result.task_id}). Results will appear below.`);
      await queryClient.invalidateQueries({ queryKey: ["matches"] });
    },
    onError: (err) => setTaskMessage(err instanceof Error ? err.message : "Could not start matching."),
  });

  return (
    <section className="page">
      <header className="page-head">
        <h1>Matches</h1>
        <p className="muted">Ranked by fit with an explainable breakdown. Scores never invent requirements.</p>
      </header>

      <div className="card filters">
        <label>
          Minimum fit
          <select value={minScore} onChange={(e) => setMinScore(e.target.value)}>
            <option value="0">Any</option>
            <option value="50">50%+</option>
            <option value="70">70%+</option>
            <option value="85">85%+</option>
          </select>
        </label>
        <button className="button" type="button" onClick={() => runMutation.mutate()} disabled={runMutation.isPending || !masterId}>
          {runMutation.isPending ? "Running…" : "Run matching"}
        </button>
        {!masterId ? <span className="muted">Upload a parsed resume first.</span> : null}
      </div>

      {taskMessage ? <p className="notice" role="status">{taskMessage}</p> : null}
      {matchesQuery.isLoading ? <p className="muted">Loading matches…</p> : null}
      {matchesQuery.isError ? <p className="error">Could not load matches.</p> : null}

      <div className="list">
        {matchesQuery.data?.items.map((match) => (
          <MatchCard key={match.id} matchId={match.id} />
        ))}
        {matchesQuery.data && matchesQuery.data.items.length === 0 ? (
          <p className="muted">No matches yet. Run matching after uploading a resume.</p>
        ) : null}
      </div>
    </section>
  );
}

function MatchCard({ matchId }: { matchId: string }) {
  const queryClient = useQueryClient();
  const matchQuery = useQuery({
    queryKey: ["match", matchId],
    queryFn: () => api.listMatches({ limit: 100 }),
    select: (page) => page.items.find((m) => m.id === matchId),
  });
  const match = matchQuery.data;
  if (!match) return null;

  const feedback = useMutation({
    mutationFn: (action: string) => api.matchFeedback(matchId, action),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["matches"] });
    },
  });

  const rationale = (match.rationale ?? {}) as { summary?: string; strengths?: unknown; concerns?: unknown };
  const breakdown = match.score_breakdown as Record<string, unknown>;

  return (
    <article className="card match-card">
      <div className="row between">
        <div>
          <h3>
            <Link to={`/app/jobs/${match.job.id}`}>{match.job.title}</Link>
          </h3>
          <p className="muted">
            {match.job.company.name} · {match.job.location ?? ""} · {match.job.remote_type}
          </p>
        </div>
        <div className="score" aria-label={`Fit ${Math.round(match.score)} percent`}>
          {Math.round(match.score)}%
        </div>
      </div>

      <p>{typeof rationale.summary === "string" ? rationale.summary : ""}</p>

      <div className="breakdown">
        {Object.entries(breakdown)
          .filter(([, value]) => value !== null && value !== undefined)
          .map(([key, value]) => (
            <span key={key} className="chip">
              {key}: {typeof value === "number" ? Math.round(value) : String(value)}
            </span>
          ))}
        {match.missing_skills.length ? (
          <span className="chip warn">Missing: {match.missing_skills.join(", ")}</span>
        ) : null}
      </div>

      <div className="actions left">
        <Link className="button small" to={`/app/generate/${match.job.id}`}>
          Tailor resume
        </Link>
        <button type="button" className="button secondary small" onClick={() => feedback.mutate("saved")}>
          Save
        </button>
        <button type="button" className="button secondary small" onClick={() => feedback.mutate("dismissed")}>
          Dismiss
        </button>
        <span className="badge">{match.status}</span>
      </div>
    </article>
  );
}
