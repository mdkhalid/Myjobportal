import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../../lib/api";

const FACT_KINDS = [
  "",
  "contact",
  "experience",
  "education",
  "skill",
  "authorization",
  "preference",
  "headline",
  "summary",
  "link",
  "project",
  "certification",
  "language",
] as const;

function displayValue(value: unknown): string {
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return text.length > 160 ? `${text.slice(0, 160)}…` : text;
}

function PreferencesCard() {
  const queryClient = useQueryClient();
  const [forgetArmed, setForgetArmed] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportStatus, setExportStatus] = useState<string | null>(null);

  const runExport = async () => {
    setExporting(true);
    setExportStatus("Preparing your export ZIP…");
    try {
      const created = await api.requestMemoryExport();
      let status = await api.getMemoryExport(created.task_id);
      let attempts = 0;
      while ((status.status === "queued" || status.status === "running") && attempts < 30) {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        attempts += 1;
        status = await api.getMemoryExport(created.task_id);
      }
      if (status.status === "failed") {
        setMessage(`Export failed.${status.error ? ` ${status.error}` : ""}`);
        setExportStatus(null);
        return;
      }
      if (status.status !== "succeeded") {
        setMessage("Export is still preparing — please try again in a moment.");
        setExportStatus(null);
        return;
      }
      const blob = await api.downloadMemoryExport(created.task_id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "memory-export.zip";
      link.click();
      URL.revokeObjectURL(url);
      setExportStatus("Export ready — check your downloads.");
    } catch {
      setMessage("Export failed.");
      setExportStatus(null);
    } finally {
      setExporting(false);
    }
  };

  const prefsQuery = useQuery({ queryKey: ["preferences"], queryFn: () => api.getPreferences() });
  const data = prefsQuery.data;

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["preferences"] });
    await queryClient.invalidateQueries({ queryKey: ["mem-export"] });
  };

  const toggleMutation = useMutation({
    mutationFn: (enabled: boolean) => api.togglePreferences(enabled),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(err instanceof Error ? err.message : "Toggle failed."),
  });

  const forgetMutation = useMutation({
    mutationFn: () => api.forgetPreferences(),
    onSuccess: async () => {
      setForgetArmed(false);
      await invalidate();
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Forget failed."),
  });

  const weightEntries = data
    ? Object.entries(data.weights).flatMap(([dim, entries]) =>
        Object.entries(entries).map(([key, value]) => ({ dim, key, value })),
      )
    : [];
  weightEntries.sort((a, b) => Math.abs(b.value) - Math.abs(a.value));

  return (
    <div className="card">
      <div className="row between">
        <h2>Preference learning</h2>
        {data ? <span className="badge">{data.enabled ? "learning on" : "learning off"}</span> : null}
      </div>
      {prefsQuery.isLoading ? <p className="muted">Loading preferences…</p> : null}
      {prefsQuery.isError ? <p className="error">Could not load preference learning state.</p> : null}
      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}
      {data ? (
        <>
          <p className="muted">
            {data.signal_count} feedback signal{data.signal_count === 1 ? "" : "s"} recorded.
            Save/dismiss/apply feedback nudges ranking by at most ±15 points, always cited on
            the match. Turning learning off stops recording and applying; manual facts and
            answers keep working.
          </p>
          {weightEntries.length ? (
            <div className="breakdown" aria-label="Learned adjustments">
              {weightEntries.slice(0, 24).map((entry) => (
                <span key={`${entry.dim}:${entry.key}`} className={entry.value < 0 ? "chip warn" : "chip"}>
                  {entry.dim} · {entry.key}: {entry.value >= 0 ? "+" : ""}
                  {entry.value.toFixed(2)}
                </span>
              ))}
            </div>
          ) : (
            <p className="muted">No learned adjustments yet — save, dismiss, or apply to matches.</p>
          )}
          {data.signals.length ? (
            <ul>
              {data.signals.slice(0, 10).map((signal) => (
                <li key={signal.id}>
                  <span className="chip">{signal.action}</span> weight {signal.weight}
                  {signal.created_at ? ` · ${new Date(signal.created_at).toLocaleDateString()}` : ""}
                </li>
              ))}
            </ul>
          ) : null}
          <div className="actions left">
            <button
              type="button"
              className="button secondary small"
              disabled={toggleMutation.isPending}
              onClick={() => toggleMutation.mutate(!data.enabled)}
            >
              {data.enabled ? "Disable learning" : "Enable learning"}
            </button>
            {forgetArmed ? (
              <button
                type="button"
                className="button small"
                disabled={forgetMutation.isPending}
                onClick={() => forgetMutation.mutate()}
              >
                Confirm forget learned preferences
              </button>
            ) : (
              <button type="button" className="button secondary small" onClick={() => setForgetArmed(true)}>
                Forget learned preferences
              </button>
            )}
            <button
              type="button"
              className="button secondary small"
              disabled={exporting}
              onClick={() => void runExport()}
            >
              {exporting ? "Exporting…" : "Export memory (ZIP)"}
            </button>
          </div>
          {exportStatus ? (
            <p className="muted" role="status">
              {exportStatus}
            </p>
          ) : null}
        </>
      ) : null}
    </div>
  );
}

function FactsCard() {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftValue, setDraftValue] = useState("");

  const factsQuery = useQuery({
    queryKey: ["facts", kind],
    queryFn: () => api.listFacts(kind || undefined),
  });

  const invalidate = async () => queryClient.invalidateQueries({ queryKey: ["facts"] });
  const confirmMutation = useMutation({
    mutationFn: (id: string) => api.confirmFact(id),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(err instanceof Error ? err.message : "Confirm failed."),
  });
  const updateMutation = useMutation({
    mutationFn: ({ id, value }: { id: string; value: unknown }) =>
      api.updateFact(id, { value, source: "user_edit" }),
    onSuccess: async () => {
      setEditingId(null);
      setDraftValue("");
      setMessage(null);
      await invalidate();
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Update failed."),
  });
  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteFact(id),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(err instanceof Error ? err.message : "Delete failed."),
  });

  const startEdit = (fact: { id: string; value: unknown }) => {
    setMessage(null);
    setEditingId(fact.id);
    setDraftValue(typeof fact.value === "string" ? fact.value : JSON.stringify(fact.value, null, 2));
  };

  const saveEdit = (fact: { id: string; value: unknown }) => {
    let value: unknown = draftValue;
    if (typeof fact.value !== "string") {
      try {
        value = JSON.parse(draftValue);
      } catch {
        setMessage("Value must be valid JSON for this fact.");
        return;
      }
    }
    updateMutation.mutate({ id: fact.id, value });
  };

  return (
    <div className="card">
      <div className="row between">
        <h2>Verified facts</h2>
        <label>
          Kind{" "}
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            {FACT_KINDS.map((k) => (
              <option key={k || "all"} value={k}>
                {k || "All"}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="muted">Only confirmed facts are used in generation and form filling.</p>
      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}
      {factsQuery.isLoading ? <p className="muted">Loading facts…</p> : null}
      {factsQuery.isError ? <p className="error">Could not load facts.</p> : null}
      <div className="list">
        {factsQuery.data?.items.map((fact) => (
          <article key={fact.id} className="row-card">
            <div>
              <strong>{fact.fact_key}</strong>{" "}
              <span className="muted">
                {fact.kind} · {fact.source} · v{fact.version}
              </span>
              {editingId === fact.id ? (
                <label style={{ display: "block", marginTop: "0.5rem" }}>
                  <span className="muted">Value{typeof fact.value === "string" ? "" : " (JSON)"}</span>
                  <textarea
                    aria-label={`Edit value for ${fact.fact_key}`}
                    value={draftValue}
                    onChange={(e) => setDraftValue(e.target.value)}
                    rows={typeof fact.value === "string" ? 2 : 5}
                    style={{ width: "100%", marginTop: "0.25rem" }}
                  />
                </label>
              ) : (
                <p>{displayValue(fact.value)}</p>
              )}
            </div>
            <div className="actions left">
              {fact.confirmed_at ? (
                <span className="chip">confirmed</span>
              ) : (
                <button
                  type="button"
                  className="button small"
                  disabled={confirmMutation.isPending}
                  onClick={() => confirmMutation.mutate(fact.id)}
                >
                  Confirm
                </button>
              )}
              {editingId === fact.id ? (
                <>
                  <button
                    type="button"
                    className="button small"
                    disabled={updateMutation.isPending}
                    onClick={() => saveEdit(fact)}
                  >
                    Save
                  </button>
                  <button
                    type="button"
                    className="button secondary small"
                    onClick={() => {
                      setEditingId(null);
                      setDraftValue("");
                    }}
                  >
                    Cancel
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="button secondary small"
                  onClick={() => startEdit(fact)}
                >
                  Edit
                </button>
              )}
              <button
                type="button"
                className="button secondary small"
                disabled={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate(fact.id)}
              >
                Forget
              </button>
            </div>
          </article>
        ))}
        {factsQuery.data && factsQuery.data.items.length === 0 ? (
          <p className="muted">No facts yet. Uploading a resume creates unconfirmed facts to review.</p>
        ) : null}
      </div>
    </div>
  );
}

function AnswersCard() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [submittedSearch, setSubmittedSearch] = useState("");
  const [question, setQuestion] = useState("");
  const [answerText, setAnswerText] = useState("");
  const [answerType, setAnswerType] = useState("text");
  const [consent, setConsent] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const answersQuery = useQuery({
    queryKey: ["answers", submittedSearch],
    queryFn: () => api.listAnswers(submittedSearch || undefined),
  });

  const invalidate = async () => queryClient.invalidateQueries({ queryKey: ["answers"] });
  const createMutation = useMutation({
    mutationFn: () =>
      api.createAnswer({
        question_text: question,
        answer: answerType === "boolean" ? answerText === "true" : answerText,
        answer_type: answerType,
        consent_to_reuse: consent,
      }),
    onSuccess: async () => {
      setQuestion("");
      setAnswerText("");
      setConsent(false);
      await invalidate();
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Could not save answer."),
  });
  const confirmMutation = useMutation({
    mutationFn: (id: string) => api.confirmAnswer(id),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(err instanceof Error ? err.message : "Confirm failed."),
  });
  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteAnswer(id),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(err instanceof Error ? err.message : "Delete failed."),
  });

  return (
    <div className="card">
      <h2>Application answer bank</h2>
      <p className="muted">
        Only confirmed <em>and</em> consented answers are ever reused. Unconfirmed or
        unconsented answers are never auto-filled.
      </p>
      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}
      <form
        className="filters"
        onSubmit={(e) => {
          e.preventDefault();
          setSubmittedSearch(search);
        }}
      >
        <label>
          Search similar questions
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Are you authorized to work…?"
          />
        </label>
        <button type="submit" className="button secondary small">
          Search
        </button>
      </form>

      <div className="list" style={{ marginTop: "1rem" }}>
        {answersQuery.data?.items.map((answer) => (
          <article key={answer.id} className="row-card">
            <div>
              <strong>{answer.question_text}</strong>
              <p>
                {displayValue(answer.answer)}{" "}
                <span className="muted">
                  · {answer.answer_type} · used {answer.use_count}×
                  {answer.score != null ? ` · similarity ${answer.score.toFixed(2)}` : ""}
                </span>
              </p>
            </div>
            <div className="actions left">
              <span className={answer.confirmed_at ? "chip" : "chip warn"}>
                {answer.confirmed_at ? "confirmed" : "unconfirmed"}
              </span>
              <span className={answer.consent_to_reuse ? "chip" : "chip warn"}>
                {answer.consent_to_reuse ? "reuse consented" : "no reuse"}
              </span>
              {!answer.confirmed_at ? (
                <button
                  type="button"
                  className="button small"
                  disabled={confirmMutation.isPending}
                  onClick={() => confirmMutation.mutate(answer.id)}
                >
                  Confirm
                </button>
              ) : null}
              <button
                type="button"
                className="button secondary small"
                disabled={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate(answer.id)}
              >
                Forget
              </button>
            </div>
          </article>
        ))}
        {answersQuery.data && answersQuery.data.items.length === 0 ? (
          <p className="muted">No answers yet.</p>
        ) : null}
        {answersQuery.isError ? <p className="error">Could not load answers.</p> : null}
      </div>

      <form
        className="form-grid"
        onSubmit={(e) => {
          e.preventDefault();
          createMutation.mutate();
        }}
      >
        <label>
          Question
          <input value={question} onChange={(e) => setQuestion(e.target.value)} required />
        </label>
        <label>
          Answer
          <input value={answerText} onChange={(e) => setAnswerText(e.target.value)} required />
        </label>
        <label>
          Type
          <select value={answerType} onChange={(e) => setAnswerType(e.target.value)}>
            <option value="text">text</option>
            <option value="boolean">boolean (true/false)</option>
            <option value="number">number</option>
            <option value="choice">choice</option>
          </select>
        </label>
        <label>
          <span>
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} /> I
            consent to reuse this answer
          </span>
        </label>
        <button type="submit" className="button small" disabled={createMutation.isPending}>
          Save answer (unconfirmed)
        </button>
      </form>
    </div>
  );
}

export function MemoryPage() {
  return (
    <section className="page">
      <header className="page-head">
        <h1>Memory</h1>
        <p className="muted">
          What the system believes about you — with provenance. Confirm, edit, or forget anything
          here; forgotten items leave retrieval immediately.
        </p>
      </header>
      <PreferencesCard />
      <FactsCard />
      <AnswersCard />
    </section>
  );
}
