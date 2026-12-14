import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { api } from "../../lib/api";

export function GeneratePage() {
  const { jobId } = useParams();
  const queryClient = useQueryClient();
  const [generationId, setGenerationId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [style, setStyle] = useState("classic");

  const jobQuery = useQuery({ queryKey: ["job", jobId], queryFn: () => api.getJob(jobId ?? ""), enabled: Boolean(jobId) });
  const resumesQuery = useQuery({ queryKey: ["resumes"], queryFn: () => api.listResumes() });
  const master = resumesQuery.data?.find((r) => r.parse_status === "parsed");

  const generationQuery = useQuery({
    queryKey: ["generation", generationId],
    queryFn: () => api.getGeneration(generationId ?? ""),
    enabled: Boolean(generationId),
    refetchInterval: (query) => {
      const status = (query.state.data as { status?: string } | undefined)?.status;
      return status === "queued" || status === "running" ? 2000 : false;
    },
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createGeneration({
        job_id: jobId ?? "",
        resume_id: master?.id ?? "",
        type: "tailored_resume",
        style,
      }),
    onSuccess: async (result) => {
      setGenerationId(result.generation_id);
      setMessage("Generating your tailored resume…");
      await queryClient.invalidateQueries({ queryKey: ["generations"] });
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Generation failed."),
  });

  const applyMutation = useMutation({
    mutationFn: () =>
      api.createApplication({
        job_id: jobId ?? "",
        resume_id: master?.id ?? null,
        generation_id: generationId,
        method: "assisted",
      }),
    onSuccess: async () => {
      setMessage("Application recorded in your tracker.");
      await queryClient.invalidateQueries({ queryKey: ["applications"] });
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Could not record application."),
  });

  const downloadMutation = useMutation({
    mutationFn: () => api.generationDownload(generationId ?? ""),
    onSuccess: (data) => {
      if (data.url) window.open(data.url, "_blank", "noopener,noreferrer");
    },
  });

  const generation = generationQuery.data;
  const result = (generation?.result ?? {}) as {
    summary?: string;
    skills?: string[];
    experience?: Array<Record<string, unknown>>;
    keyword_coverage?: { matched?: string[]; missing?: string[] };
  };

  return (
    <section className="page">
      <header className="page-head">
        <h1>Tailor resume</h1>
        <p className="muted">
          {jobQuery.data ? `${jobQuery.data.title} · ${jobQuery.data.company.name}` : "Loading job…"}
        </p>
      </header>

      {!master ? (
        <p className="error">
          Upload and parse a resume first. <Link to="/onboarding">Go to onboarding</Link>
        </p>
      ) : null}

      <div className="card">
        <p>
          We generate from your verified facts only, validate every claim, and fail closed if
          anything cannot be verified.
        </p>
        <div className="actions left">
          <label>
            Style{" "}
            <select aria-label="Resume style" value={style} onChange={(e) => setStyle(e.target.value)}>
              <option value="classic">Classic</option>
              <option value="modern">Modern</option>
              <option value="compact">Compact</option>
            </select>
          </label>
          <button
            type="button"
            className="button"
            onClick={() => createMutation.mutate()}
            disabled={!master || createMutation.isPending}
          >
            {createMutation.isPending ? "Generating…" : "Generate tailored resume"}
          </button>
          {generation?.status === "succeeded" ? (
            <>
              <button type="button" className="button secondary" onClick={() => downloadMutation.mutate()}>
                Download PDF
              </button>
              <button type="button" className="button secondary" onClick={() => applyMutation.mutate()}>
                Record application
              </button>
            </>
          ) : null}
        </div>
        {message ? <p className="notice" role="status">{message}</p> : null}
        {generation?.status === "failed" ? (
          <p className="error" role="alert">
            Generation failed validation: {generation.error ?? "Unverified claims were rejected."}
          </p>
        ) : null}
      </div>

      {result.summary || (result.skills?.length ?? 0) > 0 ? (
        <div className="card">
          <h2>Preview</h2>
          <p className="muted">
            Style: <span className="badge">{generation?.style ?? style}</span> — content is
            identical across styles; only layout changes (all ATS-parseable, single column).
          </p>
          {result.summary ? <p>{result.summary}</p> : null}
          {result.skills?.length ? (
            <>
              <h3>Skills</h3>
              <p className="tags">
                {result.skills.map((skill) => (
                  <span key={skill} className="chip">
                    {skill}
                  </span>
                ))}
              </p>
            </>
          ) : null}
          {result.keyword_coverage?.missing?.length ? (
            <p className="muted">Missing keywords: {result.keyword_coverage.missing.join(", ")}</p>
          ) : null}
          {(result.experience ?? []).map((exp, index) => (
            <div key={index} className="exp-block">
              <h4>
                {String(exp.title ?? "")} — {String(exp.company ?? "")}
              </h4>
              <ul>
                {(Array.isArray(exp.bullets) ? exp.bullets : []).map((bullet, bulletIndex) => (
                  <li key={bulletIndex}>{String(bullet)}</li>
                ))}
              </ul>
            </div>
          ))}
          <Link to="/app/applications" className="button secondary">
            Open tracker
          </Link>
        </div>
      ) : null}
    </section>
  );
}
