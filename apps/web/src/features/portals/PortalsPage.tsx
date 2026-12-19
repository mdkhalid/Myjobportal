import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type ConnectOut, type PortalOut } from "../../lib/api";

const CONSENT_VERSION = "2026-01";

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error ? err.message : fallback;
}

function PortalCard({ portal }: { portal: PortalOut }) {
  const queryClient = useQueryClient();
  const [consentVersion, setConsentVersion] = useState(CONSENT_VERSION);
  const [loginIdentifier, setLoginIdentifier] = useState("");
  const [result, setResult] = useState<ConnectOut | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["portals"] });
    await queryClient.invalidateQueries({ queryKey: ["portal-accounts"] });
    await queryClient.invalidateQueries({ queryKey: ["consents"] });
  };

  const connectMutation = useMutation({
    mutationFn: () =>
      api.connectPortal(portal.id, {
        mode: "existing",
        consent_version: consentVersion || null,
        login_identifier: loginIdentifier || null,
      }),
    onSuccess: async (out) => {
      setResult(out);
      await invalidate();
    },
    onError: (err) => setMessage(errorMessage(err, "Connect failed.")),
  });

  const createAccountMutation = useMutation({
    mutationFn: () =>
      api.connectPortal(portal.id, {
        mode: "create",
        login_identifier: loginIdentifier || null,
      }),
    onSuccess: async (out) => {
      setResult(out);
      await invalidate();
    },
    onError: (err) => setMessage(errorMessage(err, "Account creation handoff failed.")),
  });

  const revokeMutation = useMutation({
    mutationFn: () => api.revokePortal(portal.id),
    onSuccess: async () => {
      setResult(null);
      await invalidate();
    },
    onError: (err) => setMessage(errorMessage(err, "Revoke failed.")),
  });

  const consentMutation = useMutation({
    mutationFn: (args: { scope: string; granted: boolean }) =>
      api.createConsent({
        scope: args.scope,
        adapter_id: portal.id,
        version: consentVersion,
        granted: args.granted,
      }),
    onSuccess: async () => invalidate(),
    onError: (err) => setMessage(errorMessage(err, "Consent update failed.")),
  });

  const connected = portal.account.status !== "not_connected" && portal.account.status !== "revoked";
  const canCreateAccount = portal.capabilities.includes("create_account");

  return (
    <article className="card">
      <div className="row between">
        <div>
          <h3>
            {portal.name} <span className="muted">· {portal.domain} · v{portal.version}</span>
          </h3>
          <p className="muted">
            Account: <span className="badge">{portal.account.status}</span>
            {portal.account.last_used_at
              ? ` · last used ${new Date(portal.account.last_used_at).toLocaleDateString()}`
              : ""}
          </p>
        </div>
        <span className="badge">{portal.status}</span>
      </div>

      <div className="breakdown">
        {portal.capabilities.map((cap) => (
          <span key={cap} className="chip">
            {cap}
          </span>
        ))}
      </div>

      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}

      {result ? (
        <p className="notice" role="status">
          Connection {result.connection_id.slice(0, 8)}… is <strong>{result.status}</strong>.
          {result.status === "pending_verification"
            ? " Complete email/OTP verification on the portal yourself. The agent never accepts terms, and this app never accepts passwords or OTP codes."
            : result.live_view_url
              ? " Open the live view to finish sign-in."
              : " The live view is not wired yet — finish sign-in on the portal itself, then reconnect. Credentials are never entered here."}
        </p>
      ) : null}

      {portal.status === "active" ? (
        <form
          className="filters"
          onSubmit={(e) => {
            e.preventDefault();
            connectMutation.mutate();
          }}
        >
          <label>
            Consent version
            <input value={consentVersion} onChange={(e) => setConsentVersion(e.target.value)} />
          </label>
          <label>
            Login email (optional)
            <input
              value={loginIdentifier}
              onChange={(e) => setLoginIdentifier(e.target.value)}
              placeholder="you@example.com"
            />
          </label>
          <button type="submit" className="button small" disabled={connectMutation.isPending}>
            {connected ? "Reconnect" : "Connect existing account"}
          </button>
        </form>
      ) : (
        <p className="muted">This adapter is {portal.status} — new attempts are blocked.</p>
      )}

      <div className="actions left">
        <button
          type="button"
          className="button secondary small"
          disabled={consentMutation.isPending}
          onClick={() => consentMutation.mutate({ scope: "auto_apply", granted: true })}
        >
          Grant auto-apply consent
        </button>
        <button
          type="button"
          className="button secondary small"
          disabled={consentMutation.isPending}
          onClick={() => consentMutation.mutate({ scope: "auto_apply", granted: false })}
        >
          Revoke auto-apply consent
        </button>
        {connected ? (
          <button
            type="button"
            className="button secondary small"
            disabled={revokeMutation.isPending}
            onClick={() => revokeMutation.mutate()}
          >
            Revoke connection
          </button>
        ) : null}
      </div>
      <p className="muted">
        Auto-apply consent is necessary but not sufficient: real submissions also need a
        configured browser worker and a ToS-reviewed adapter.
      </p>

      {canCreateAccount && portal.status === "active" ? (
        <div>
          <h4>Consented account creation</h4>
          <p className="muted">
            Account creation requires a distinct per-portal <code>auto_create_accounts</code>{" "}
            consent in addition to <code>portal_account</code>. The agent never accepts terms
            and never receives passwords or OTP codes — you complete email/OTP verification
            yourself. Created accounts stay revocable at any time.
          </p>
          <div className="actions left">
            <button
              type="button"
              className="button secondary small"
              disabled={consentMutation.isPending}
              onClick={() =>
                consentMutation.mutate({ scope: "auto_create_accounts", granted: true })
              }
            >
              Grant account-creation consent
            </button>
            <button
              type="button"
              className="button secondary small"
              disabled={consentMutation.isPending}
              onClick={() =>
                consentMutation.mutate({ scope: "auto_create_accounts", granted: false })
              }
            >
              Revoke account-creation consent
            </button>
            <button
              type="button"
              className="button small"
              disabled={
                !portal.account_creation_enabled ||
                !portal.account_creation_consent ||
                createAccountMutation.isPending
              }
              onClick={() => createAccountMutation.mutate()}
            >
              {createAccountMutation.isPending
                ? "Starting account creation…"
                : "Create account (verify yourself)"}
            </button>
          </div>
          {!portal.account_creation_enabled ? (
            <p className="muted">
              Account creation is disabled on the server (FEATURE_ACCOUNT_CREATION=false).
            </p>
          ) : !portal.account_creation_consent ? (
            <p className="muted">
              Grant account-creation consent for this portal before starting the handoff.
            </p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

export function PortalsPage() {
  const queryClient = useQueryClient();
  const [message, setMessage] = useState<string | null>(null);

  const portalsQuery = useQuery({ queryKey: ["portals"], queryFn: () => api.listPortals() });
  const accountsQuery = useQuery({
    queryKey: ["portal-accounts"],
    queryFn: () => api.listPortalAccounts(),
  });
  const consentsQuery = useQuery({ queryKey: ["consents"], queryFn: () => api.listConsents() });

  const globalConsentMutation = useMutation({
    mutationFn: (args: { scope: string; granted: boolean }) =>
      api.createConsent({ scope: args.scope, version: CONSENT_VERSION, granted: args.granted }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["consents"] });
      await queryClient.invalidateQueries({ queryKey: ["preferences"] });
    },
    onError: (err) => setMessage(errorMessage(err, "Consent update failed.")),
  });

  return (
    <section className="page">
      <header className="page-head">
        <h1>Portals &amp; consent</h1>
        <p className="muted">
          Automation only runs on allowlisted, consented portals. Credentials are never entered
          in this app — sign-in happens on the portal (live view pending).
        </p>
      </header>

      {message ? (
        <p className="error" role="alert">
          {message}
        </p>
      ) : null}
      {portalsQuery.isLoading ? <p className="muted">Loading portals…</p> : null}
      {portalsQuery.isError ? <p className="error">Could not load portals.</p> : null}

      <div className="list">
        {portalsQuery.data?.map((portal) => <PortalCard key={portal.id} portal={portal} />)}
      </div>

      <div className="card">
        <h2>Your consents</h2>
        <div className="list">
          {consentsQuery.data?.map((consent) => (
            <div key={consent.id} className="row-card">
              <span>
                <strong>{consent.scope}</strong>{" "}
                <span className="muted">
                  v{consent.version}
                  {consent.created_at ? ` · ${new Date(consent.created_at).toLocaleDateString()}` : ""}
                </span>
              </span>
              <span className={consent.granted ? "chip" : "chip warn"}>
                {consent.granted ? "granted" : "denied"}
              </span>
            </div>
          ))}
          {consentsQuery.data && consentsQuery.data.length === 0 ? (
            <p className="muted">No consent records yet.</p>
          ) : null}
        </div>
        <div className="actions left">
          <button
            type="button"
            className="button secondary small"
            disabled={globalConsentMutation.isPending}
            onClick={() => globalConsentMutation.mutate({ scope: "memory_learning", granted: true })}
          >
            Enable memory learning consent
          </button>
          <button
            type="button"
            className="button secondary small"
            disabled={globalConsentMutation.isPending}
            onClick={() => globalConsentMutation.mutate({ scope: "memory_learning", granted: false })}
          >
            Deny memory learning consent
          </button>
        </div>
        <p className="muted">
          Denying <code>memory_learning</code> here also stops preference learning on the Memory
          page.
        </p>
      </div>

      {accountsQuery.data && accountsQuery.data.length ? (
        <div className="card">
          <h2>Connected accounts</h2>
          <ul>
            {accountsQuery.data.map((account) => (
              <li key={account.id}>
                {account.domain} — <span className="badge">{account.status}</span>
                {account.login_identifier ? ` · ${account.login_identifier}` : ""}
                {account.has_credentials ? " · vault reference stored" : " · no credentials stored"}
                {account.session_expires_at
                  ? ` · session expires ${new Date(account.session_expires_at).toLocaleString()}`
                  : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
