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
        Phase 0 foundation is ready: you are signed in as {user?.email}. Resume upload,
        matching, and batch apply arrive in the next phases.
      </p>
      <div className="actions">
        <span className="badge">Foundation ready</span>
      </div>
    </section>
  );
}
