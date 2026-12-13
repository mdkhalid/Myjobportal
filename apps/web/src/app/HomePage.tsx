import { Link } from "react-router-dom";

import { useAuth } from "./AuthProvider";

export function HomePage() {
  const { user, isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <section className="hero">
        <h1>Checking your session…</h1>
      </section>
    );
  }

  if (!isAuthenticated) {
    return (
      <section className="hero">
        <h1>Upload once. Get matched, tailored, and applied.</h1>
        <p>
          MyJobPortal parses your resume, finds matching jobs across India and international
          sources, generates a job-specific resume, and helps you apply — without inventing
          experience.
        </p>
        <div className="actions">
          <Link to="/signup" className="button">
            Get started
          </Link>
          <Link to="/login" className="button secondary">
            Log in
          </Link>
        </div>
      </section>
    );
  }

  return (
    <section className="hero">
      <h1>Welcome, {user?.full_name?.split(" ")[0]}</h1>
      <p>
        You are signed in as {user?.email}. Upload your resume, review matches, tailor a
        resume, and track applications.
      </p>
      <div className="actions">
        <Link to="/app" className="button">
          Open dashboard
        </Link>
        <Link to="/onboarding" className="button secondary">
          Upload resume
        </Link>
      </div>
    </section>
  );
}
