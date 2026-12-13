import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import { PreferenceForm } from "../onboarding/OnboardingPage";

export function ProfilePage() {
  const meQuery = useQuery({ queryKey: ["me"], queryFn: () => api.me() });
  const profile = meQuery.data?.profile;

  if (meQuery.isLoading) return <p className="muted">Loading profile…</p>;
  if (meQuery.isError) return <p className="error">Could not load your profile.</p>;

  return (
    <section className="page">
      <header className="page-head">
        <h1>Profile</h1>
        <p className="muted">
          {meQuery.data?.full_name} · {meQuery.data?.email}
        </p>
      </header>
      <div className="card">
        <h2>Job preferences</h2>
        <PreferenceForm initial={profile} />
      </div>
      <div className="card">
        <h2>Parsed profile</h2>
        <dl className="kv">
          <dt>Headline</dt>
          <dd>{profile?.headline || "—"}</dd>
          <dt>Location</dt>
          <dd>{profile?.location || "—"}</dd>
          <dt>Skills</dt>
          <dd>
            {(profile?.skills ?? []).map((s) => (typeof s === "string" ? s : JSON.stringify(s))).join(", ") || "—"}
          </dd>
        </dl>
      </div>
    </section>
  );
}
