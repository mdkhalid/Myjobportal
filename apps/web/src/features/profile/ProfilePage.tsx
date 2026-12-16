import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, type NotificationPreferencesOut } from "../../lib/api";
import { PreferenceForm } from "../onboarding/OnboardingPage";

const NOTIFICATION_TYPES: Array<{ key: string; label: string; hint: string }> = [
  { key: "saved_search.match", label: "New job matches", hint: "Saved-search alerts" },
  { key: "match.completed", label: "Match run completed", hint: "When matching finishes" },
  { key: "generation.completed", label: "Resume generated", hint: "Generation ready (transactional)" },
  { key: "memory.export.completed", label: "Memory export", hint: "Export ready/failed" },
  { key: "agent.match.completed", label: "Agent run completed", hint: "Agent match results" },
];

function NotificationPreferencesCard() {
  const queryClient = useQueryClient();
  const prefsQuery = useQuery({
    queryKey: ["notification-preferences"],
    queryFn: () => api.getNotificationPreferences(),
  });
  const [draft, setDraft] = useState<NotificationPreferencesOut | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (prefsQuery.data) setDraft(prefsQuery.data);
  }, [prefsQuery.data]);

  const saveMutation = useMutation({
    mutationFn: (payload: NotificationPreferencesOut) => api.updateNotificationPreferences(payload),
    onSuccess: async (saved) => {
      setDraft(saved);
      setMessage("Notification preferences saved.");
      await queryClient.invalidateQueries({ queryKey: ["notification-preferences"] });
    },
    onError: (err) => setMessage(err instanceof Error ? err.message : "Could not save preferences."),
  });

  if (prefsQuery.isLoading || !draft) return <p className="muted">Loading notification preferences?</p>;
  if (prefsQuery.isError) return <p className="error">Could not load notification preferences.</p>;

  const setChannel = (type: string, field: "in_app" | "email", value: boolean) => {
    setDraft((prev) => {
      if (!prev) return prev;
      const current = prev.channels[type] ?? { in_app: true, email: false };
      return { ...prev, channels: { ...prev.channels, [type]: { ...current, [field]: value } } };
    });
  };

  return (
    <div className="card">
      <h2>Notification preferences</h2>
      <p className="muted">
        Choose in-app/email delivery per type, set quiet hours, and opt into a match digest.
        Security emails (verification/reset) are always sent.
      </p>

      <div className="list">
        {NOTIFICATION_TYPES.map((t) => {
          const ch = draft.channels[t.key] ?? { in_app: true, email: false };
          return (
            <div key={t.key} className="row between">
              <div>
                <strong>{t.label}</strong>
                <div className="muted">{t.hint}</div>
              </div>
              <div className="row">
                <label className="row">
                  <input
                    type="checkbox"
                    checked={ch.in_app}
                    onChange={(e) => setChannel(t.key, "in_app", e.target.checked)}
                    aria-label={`${t.label} in-app`}
                  />
                  In-app
                </label>
                <label className="row">
                  <input
                    type="checkbox"
                    checked={ch.email}
                    onChange={(e) => setChannel(t.key, "email", e.target.checked)}
                    aria-label={`${t.label} email`}
                  />
                  Email
                </label>
              </div>
            </div>
          );
        })}
      </div>

      <div className="form-grid" style={{ marginTop: "1rem" }}>
        <label>
          Match digest
          <select
            aria-label="Digest frequency"
            value={draft.digest_frequency}
            onChange={(e) =>
              setDraft({ ...draft, digest_frequency: e.target.value as NotificationPreferencesOut["digest_frequency"] })
            }
          >
            <option value="off">Off</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
          </select>
        </label>
        <label className="row" style={{ alignItems: "center" }}>
          <input
            type="checkbox"
            checked={draft.quiet_hours_enabled}
            onChange={(e) => setDraft({ ...draft, quiet_hours_enabled: e.target.checked })}
            aria-label="Enable quiet hours"
          />
          Enable quiet hours
        </label>
        <label>
          Quiet hours start (0-23)
          <input
            aria-label="Quiet hours start"
            type="number"
            min={0}
            max={23}
            value={draft.quiet_hours_start}
            onChange={(e) => setDraft({ ...draft, quiet_hours_start: Number(e.target.value) })}
          />
        </label>
        <label>
          Quiet hours end (0-23)
          <input
            aria-label="Quiet hours end"
            type="number"
            min={0}
            max={23}
            value={draft.quiet_hours_end}
            onChange={(e) => setDraft({ ...draft, quiet_hours_end: Number(e.target.value) })}
          />
        </label>
        <label>
          Quiet hours timezone
          <input
            aria-label="Quiet hours timezone"
            value={draft.quiet_hours_timezone}
            onChange={(e) => setDraft({ ...draft, quiet_hours_timezone: e.target.value })}
            placeholder="UTC"
          />
        </label>
        <label className="row" style={{ alignItems: "center" }}>
          <input
            type="checkbox"
            checked={draft.email_unsubscribed}
            onChange={(e) => setDraft({ ...draft, email_unsubscribed: e.target.checked })}
            aria-label="Unsubscribe non-security emails"
          />
          Unsubscribe non-security emails
        </label>
      </div>

      <div className="actions left">
        <button
          type="button"
          className="button"
          disabled={saveMutation.isPending}
          onClick={() => saveMutation.mutate(draft)}
        >
          Save notification preferences
        </button>
        {message ? <span className="muted">{message}</span> : null}
      </div>
    </div>
  );
}

export function ProfilePage() {
  const meQuery = useQuery({ queryKey: ["me"], queryFn: () => api.me() });
  const profile = meQuery.data?.profile;

  if (meQuery.isLoading) return <p className="muted">Loading profile?</p>;
  if (meQuery.isError) return <p className="error">Could not load your profile.</p>;

  return (
    <section className="page">
      <header className="page-head">
        <h1>Profile</h1>
        <p className="muted">
          {meQuery.data?.full_name} ? {meQuery.data?.email}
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
          <dd>{profile?.headline || "?"}</dd>
          <dt>Location</dt>
          <dd>{profile?.location || "?"}</dd>
          <dt>Skills</dt>
          <dd>
            {(profile?.skills ?? []).map((s) => (typeof s === "string" ? s : JSON.stringify(s))).join(", ") || "?"}
          </dd>
        </dl>
      </div>
      <NotificationPreferencesCard />
    </section>
  );
}
