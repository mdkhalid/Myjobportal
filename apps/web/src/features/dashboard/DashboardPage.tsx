import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { useAuth } from "../../app/AuthProvider";
import { api } from "../../lib/api";

export function DashboardPage() {
  const { user } = useAuth();
  const resumes = useQuery({ queryKey: ["resumes"], queryFn: () => api.listResumes() });
  const matches = useQuery({ queryKey: ["matches", {}], queryFn: () => api.listMatches({ limit: 5 }) });
  const applications = useQuery({ queryKey: ["applications"], queryFn: () => api.listApplications() });

  const hasResume = (resumes.data?.length ?? 0) > 0;
  const matchCount = matches.data?.items.length ?? 0;
  const appCount = applications.data?.length ?? 0;

  return (
    <section className="page">
      <header className="page-head">
        <h1>Welcome{user?.full_name ? `, ${user.full_name.split(" ")[0]}` : ""}</h1>
        <p className="muted">Your job search at a glance.</p>
      </header>

      <div className="stat-grid">
        <div className="card stat">
          <span className="stat-value">{hasResume ? "Ready" : "Missing"}</span>
          <span className="muted">Resume</span>
          {!hasResume ? (
            <Link to="/onboarding" className="button small">
              Upload resume
            </Link>
          ) : null}
        </div>
        <div className="card stat">
          <span className="stat-value">{matchCount}</span>
          <span className="muted">Top matches</span>
          <Link to="/app/matches" className="button secondary small">
            View matches
          </Link>
        </div>
        <div className="card stat">
          <span className="stat-value">{appCount}</span>
          <span className="muted">Applications</span>
          <Link to="/app/applications" className="button secondary small">
            Open tracker
          </Link>
        </div>
      </div>

      <div className="card">
        <h2>Next steps</h2>
        <ol className="steps">
          <li className={hasResume ? "done" : ""}>Upload and confirm your resume</li>
          <li className={matchCount > 0 ? "done" : ""}>Run matching and review fit scores</li>
          <li>Tailor a resume for a strong match</li>
          <li>Apply and track follow-ups</li>
        </ol>
        <div className="actions left">
          <Link to="/onboarding" className="button">
            Continue setup
          </Link>
          <Link to="/app/jobs" className="button secondary">
            Browse jobs
          </Link>
        </div>
      </div>
    </section>
  );
}
