import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { api, type ParsedResume } from "../../lib/api";

export function OnboardingPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resumeId, setResumeId] = useState<string | null>(null);

  const resumesQuery = useQuery({ queryKey: ["resumes"], queryFn: () => api.listResumes() });
  const meQuery = useQuery({ queryKey: ["me"], queryFn: () => api.me() });

  const uploadMutation = useMutation({
    mutationFn: (selected: File) => api.uploadResume(selected),
    onSuccess: async (result) => {
      setResumeId(result.resume_id);
      await queryClient.invalidateQueries({ queryKey: ["resumes"] });
      await queryClient.invalidateQueries({ queryKey: ["me"] });
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Upload failed."),
  });

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!file) {
      setError("Choose a PDF or DOCX resume to continue.");
      return;
    }
    uploadMutation.mutate(file);
  }

  const activeResumeId = resumeId ?? resumesQuery.data?.[0]?.id ?? null;
  const activeResume = resumesQuery.data?.find((r) => r.id === activeResumeId) ?? resumesQuery.data?.[0];
  const parsed = activeResume?.parsed as ParsedResume | null | undefined;

  return (
    <section className="page">
      <header className="page-head">
        <h1>Upload your resume</h1>
        <p className="muted">
          We parse it once, extract verified facts, and reuse them for matching and every
          tailored resume. Nothing is invented.
        </p>
      </header>

      <form className="card" onSubmit={onSubmit}>
        <label className="dropzone">
          <span>{file ? file.name : "Choose PDF or DOCX (max 10 MB)"}</span>
          <input
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </label>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        <button className="button" type="submit" disabled={uploadMutation.isPending}>
          {uploadMutation.isPending ? "Parsing resume…" : "Upload and parse"}
        </button>
      </form>

      {resumesQuery.isLoading ? <p className="muted">Loading resumes…</p> : null}

      {activeResume ? (
        <div className="card">
          <div className="row between">
            <h2>{activeResume.title ?? "Resume"}</h2>
            <span className="badge">{activeResume.parse_status}</span>
          </div>
          {parsed?.contact ? (
            <dl className="kv">
              <dt>Name</dt>
              <dd>{parsed.contact.name || "—"}</dd>
              <dt>Email</dt>
              <dd>{parsed.contact.email || "—"}</dd>
              <dt>Phone</dt>
              <dd>{parsed.contact.phone || "—"}</dd>
              <dt>Skills</dt>
              <dd>{(parsed.skills ?? []).join(", ") || "—"}</dd>
              <dt>Confidence</dt>
              <dd>{parsed.confidence ? `${Math.round((parsed.confidence.overall ?? 0) * 100)}%` : "—"}</dd>
            </dl>
          ) : (
            <p className="muted">Parsing finished without structured contact details. You can edit them below.</p>
          )}
          <ResumeQuickEdit resumeId={activeResume.id} parsed={(parsed ?? {}) as ParsedResume} />
        </div>
      ) : (
        <p className="muted">No resume yet. Upload one to see your parsed profile here.</p>
      )}

      <div className="card">
        <h2>Preferences</h2>
        <p className="muted">Used for matching and region filtering. You can change these anytime in Profile.</p>
        <PreferenceForm
          initial={meQuery.data?.profile}
          onSaved={() => navigate("/app")}
        />
      </div>
    </section>
  );
}

function ResumeQuickEdit({ resumeId, parsed }: { resumeId: string; parsed: ParsedResume }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(parsed.contact?.name ?? "");
  const [email, setEmail] = useState(parsed.contact?.email ?? "");
  const [phone, setPhone] = useState(parsed.contact?.phone ?? "");
  const [skills, setSkills] = useState((parsed.skills ?? []).join(", "));

  const mutation = useMutation({
    mutationFn: () =>
      api.patchResume(resumeId, {
        ...parsed,
        contact: { ...(parsed.contact ?? {}), name, email, phone },
        skills: skills.split(",").map((s) => s.trim()).filter(Boolean),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["resumes"] });
      await queryClient.invalidateQueries({ queryKey: ["me"] });
    },
  });

  return (
    <form
      className="form-grid"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <label>
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Email
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      </label>
      <label>
        Phone
        <input value={phone} onChange={(e) => setPhone(e.target.value)} />
      </label>
      <label>
        Skills (comma separated)
        <input value={skills} onChange={(e) => setSkills(e.target.value)} />
      </label>
      {mutation.isError ? <p className="error">Could not save. Please try again.</p> : null}
      <button className="button secondary" type="submit" disabled={mutation.isPending}>
        {mutation.isPending ? "Saving…" : "Save corrections"}
      </button>
    </form>
  );
}

export function PreferenceForm({
  initial,
  onSaved,
}: {
  initial?: { desired_titles?: string[]; remote_pref?: string; min_salary?: number | null; salary_currency?: string | null } | null;
  onSaved?: () => void;
}) {
  const queryClient = useQueryClient();
  const [titles, setTitles] = useState((initial?.desired_titles ?? []).join(", "));
  const [remotePref, setRemotePref] = useState(initial?.remote_pref ?? "unknown");
  const [minSalary, setMinSalary] = useState(initial?.min_salary ? String(initial.min_salary) : "");
  const [currency, setCurrency] = useState(initial?.salary_currency ?? "");

  const mutation = useMutation({
    mutationFn: () =>
      api.patchProfile({
        desired_titles: titles.split(",").map((s) => s.trim()).filter(Boolean),
        remote_pref: remotePref,
        min_salary: minSalary ? Number(minSalary) : null,
        salary_currency: currency || null,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["me"] });
      onSaved?.();
    },
  });

  return (
    <form
      className="form-grid"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <label>
        Desired titles (comma separated)
        <input value={titles} onChange={(e) => setTitles(e.target.value)} placeholder="Backend Engineer, Senior Developer" />
      </label>
      <label>
        Remote preference
        <select value={remotePref} onChange={(e) => setRemotePref(e.target.value)}>
          <option value="unknown">Any</option>
          <option value="remote">Remote</option>
          <option value="hybrid">Hybrid</option>
          <option value="onsite">Onsite</option>
        </select>
      </label>
      <label>
        Minimum salary
        <input value={minSalary} onChange={(e) => setMinSalary(e.target.value)} inputMode="numeric" placeholder="80000" />
      </label>
      <label>
        Currency
        <input value={currency} onChange={(e) => setCurrency(e.target.value)} placeholder="INR / EUR / USD" />
      </label>
      {mutation.isError ? <p className="error">Could not save preferences.</p> : null}
      <button className="button" type="submit" disabled={mutation.isPending}>
        {mutation.isPending ? "Saving…" : "Save preferences"}
      </button>
    </form>
  );
}
