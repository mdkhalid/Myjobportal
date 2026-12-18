import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api, type AgentClarificationOut, type AgentRunDetailOut } from "../../lib/api";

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

  const [agentRun, setAgentRun] = useState<AgentRunDetailOut | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const skillGapsQuery = useQuery({ queryKey: ["skill-gaps"], queryFn: () => api.getSkillGaps() });
  const clarificationsQuery = useQuery({
    queryKey: ["clarifications"],
    queryFn: () => api.listAgentClarifications("pending"),
  });
  const agentRunsQuery = useQuery({ queryKey: ["agent-runs"], queryFn: () => api.listAgentRuns() });
  const agentRunQuery = useQuery({
    queryKey: ["agent-run", selectedRunId],
    queryFn: () => api.getAgentRun(selectedRunId as string),
    enabled: Boolean(selectedRunId),
  });
  const shownRun = agentRun ?? agentRunQuery.data ?? null;

  const agentMutation = useMutation({
    mutationFn: () => api.runAgentMatch(masterId),
    onSuccess: async (run) => {
      setAgentRun(run);
      setSelectedRunId(null);
      setTaskMessage(
        run.status === "awaiting_user"
          ? "The matching agent needs your confirmation before it can continue."
          : `Matching agent finished: ${run.status} in ${run.steps} steps.`,
      );
      await queryClient.invalidateQueries({ queryKey: ["matches"] });
      await queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
      await queryClient.invalidateQueries({ queryKey: ["skill-gaps"] });
      await queryClient.invalidateQueries({ queryKey: ["clarifications"] });
    },
    onError: (err) =>
      setTaskMessage(err instanceof Error ? err.message : "Could not run the matching agent."),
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
        <button
          className="button secondary"
          type="button"
          onClick={() => agentMutation.mutate()}
          disabled={agentMutation.isPending || !masterId}
        >
          {agentMutation.isPending ? "Agent running…" : "Run matching agent"}
        </button>
      </div>

      {skillGapsQuery.data && skillGapsQuery.data.items.length ? (
        <div className="card">
          <h2>Skill gaps</h2>
          <p className="muted">
            Most frequent missing skills across your top {skillGapsQuery.data.matches_considered}{" "}
            matches — your learning list.
          </p>
          <div className="breakdown">
            {skillGapsQuery.data.items.map((gap) => (
              <span key={gap.skill} className="chip warn">
                {gap.skill} ×{gap.count}
              </span>
            ))}
          </div>
        </div>
      ) : null}

      {clarificationsQuery.data?.length ? (
        <div className="card">
          <h2>Confirm before matching continues</h2>
          <p className="muted">
            The agent paused instead of guessing. Answer these and run the matching agent again.
          </p>
          <div className="list">
            {clarificationsQuery.data.map((clarification) => (
              <ClarificationCard key={clarification.id} clarification={clarification} />
            ))}
          </div>
        </div>
      ) : null}

      {shownRun ? (
        <div className="card">
          <div className="row between">
            <h2>Agent run</h2>
            <span className="badge">{shownRun.status}</span>
          </div>
          <p className="muted">
            {shownRun.model ?? "deterministic"} · {shownRun.steps} steps ·{" "}
            {shownRun.output && typeof shownRun.output.count === "number"
              ? `${shownRun.output.count} matches saved`
              : ""}
            {shownRun.output && typeof shownRun.output.top_score === "number"
              ? ` · top fit ${Math.round(shownRun.output.top_score as number)}%`
              : ""}
            {shownRun.error ? ` · ${shownRun.error}` : ""}
          </p>
          {shownRun.step_records?.length ? (
            <ol className="steps">
              {shownRun.step_records.map((step) => (
                <li key={step.idx} className={step.evidence_ok ? "done" : undefined}>
                  {step.tool}
                  {step.latency_ms != null ? ` · ${step.latency_ms}ms` : ""}
                  {step.evidence_ok != null ? ` · evidence ${step.evidence_ok ? "ok" : "repaired"}` : ""}
                </li>
              ))}
            </ol>
          ) : null}
        </div>
      ) : agentRunsQuery.data && agentRunsQuery.data.length ? (
        <div className="card">
          <h2>Recent agent runs</h2>
          <div className="actions left">
            {agentRunsQuery.data.slice(0, 5).map((run) => (
              <button
                key={run.id}
                type="button"
                className="button secondary small"
                onClick={() => {
                  setAgentRun(null);
                  setSelectedRunId(run.id);
                }}
              >
                {run.status} · {run.steps} steps
              </button>
            ))}
          </div>
        </div>
      ) : null}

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

function ClarificationCard({ clarification }: { clarification: AgentClarificationOut }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState("");
  const context = clarification.context ?? {};
  const rawOptions = Array.isArray(context.options) ? context.options : [];
  const options = rawOptions.filter(
    (option): option is { value: unknown; label?: string } =>
      typeof option === "object" && option !== null && "value" in option,
  );
  const inputType = context.input === "number" ? "number" : "text";

  const answerMutation = useMutation({
    mutationFn: (answer: unknown) =>
      api.answerAgentClarification(clarification.id, answer),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["clarifications"] });
      await queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });

  const submitDraft = () => {
    const trimmed = draft.trim();
    if (!trimmed) return;
    answerMutation.mutate(inputType === "number" ? Number(trimmed) : trimmed);
  };

  return (
    <article className="card match-card">
      <p>{clarification.question}</p>
      <p className="muted">{clarification.fact_key}</p>
      {options.length ? (
        <div className="actions left">
          {options.map((option, index) => (
            <button
              key={`${String(option.value)}-${index}`}
              type="button"
              className="button secondary small"
              disabled={answerMutation.isPending}
              onClick={() => answerMutation.mutate(option.value)}
            >
              {option.label ?? String(option.value)}
            </button>
          ))}
        </div>
      ) : (
        <form
          className="actions left"
          onSubmit={(event) => {
            event.preventDefault();
            submitDraft();
          }}
        >
          <input
            type={inputType}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            aria-label={clarification.question}
          />
          <button
            type="submit"
            className="button small"
            disabled={answerMutation.isPending || !draft.trim()}
          >
            Save answer
          </button>
        </form>
      )}
      {answerMutation.isError ? (
        <p className="error">
          {answerMutation.error instanceof Error
            ? answerMutation.error.message
            : "Could not save answer."}
        </p>
      ) : null}
    </article>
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
