import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PortalsPage } from "./PortalsPage";

vi.mock("../../lib/api", () => ({
  api: {
    listPortals: vi.fn(async () => [
      {
        id: "adapter-1",
        domain: "greenhouse.io",
        name: "Greenhouse",
        version: "1.0.0",
        status: "active",
        capabilities: ["apply", "guest_apply"],
        account: { status: "not_connected", last_used_at: null },
        consent_required: true,
        account_creation_enabled: false,
        account_creation_consent: false,
      },
    ]),
    listPortalAccounts: vi.fn(async () => []),
    listConsents: vi.fn(async () => []),
    createConsent: vi.fn(async () => ({})),
    connectPortal: vi.fn(async () => ({
      connection_id: "conn-1",
      status: "needs_login",
      live_view_url: null,
      expires_at: null,
      verification_required: false,
      handoff_reason: null,
    })),
    revokePortal: vi.fn(async () => undefined),
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <PortalsPage />
    </QueryClientProvider>,
  );
}

describe("PortalsPage", () => {
  it("grants auto-apply consent for the adapter", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    expect(await screen.findByText(/Greenhouse/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /grant auto-apply consent/i }));

    await waitFor(() =>
      expect(api.createConsent).toHaveBeenCalledWith(
        expect.objectContaining({
          scope: "auto_apply",
          adapter_id: "adapter-1",
          granted: true,
        }),
      ),
    );
  });

  it("connects an existing account and explains the missing live view", async () => {
    renderPage();
    await screen.findByText(/Greenhouse/);

    fireEvent.click(screen.getByRole("button", { name: /connect existing account/i }));

    expect(await screen.findByText(/live view is not wired yet/i)).toBeInTheDocument();
  });

  it("requires account-creation consent and starts pending verification handoff", async () => {
    const { api } = await import("../../lib/api");
    const ashby = {
      id: "adapter-2",
      domain: "ashbyhq.com",
      name: "Ashby",
      version: "1.0.0",
      status: "active",
      capabilities: ["apply", "create_account"],
      account: { status: "not_connected", last_used_at: null },
      consent_required: true,
      account_creation_enabled: true,
      account_creation_consent: false,
    };
    vi.mocked(api.listPortals).mockResolvedValueOnce([ashby]).mockResolvedValueOnce([ashby]);
    vi.mocked(api.connectPortal).mockResolvedValueOnce({
      connection_id: "conn-2",
      status: "pending_verification",
      live_view_url: null,
      expires_at: null,
      verification_required: true,
      handoff_reason: "email_or_otp_verification",
    });
    renderPage();

    expect(await screen.findByText(/Ashby/)).toBeInTheDocument();
    const createButton = screen.getByRole("button", { name: /create account/i });
    expect(createButton).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: /grant account-creation consent/i }));
    await waitFor(() =>
      expect(api.createConsent).toHaveBeenCalledWith(
        expect.objectContaining({
          scope: "auto_create_accounts",
          adapter_id: "adapter-2",
          granted: true,
        }),
      ),
    );
  });

  it("starts create-account handoff for consented ashby", async () => {
    const { api } = await import("../../lib/api");
    const ashby = {
      id: "adapter-2",
      domain: "ashbyhq.com",
      name: "Ashby",
      version: "1.0.0",
      status: "active",
      capabilities: ["apply", "create_account"],
      account: { status: "not_connected", last_used_at: null },
      consent_required: true,
      account_creation_enabled: true,
      account_creation_consent: true,
    };
    vi.mocked(api.listPortals).mockResolvedValueOnce([ashby]).mockResolvedValueOnce([ashby]);
    vi.mocked(api.connectPortal).mockResolvedValueOnce({
      connection_id: "conn-2",
      status: "pending_verification",
      live_view_url: null,
      expires_at: null,
      verification_required: true,
      handoff_reason: "email_or_otp_verification",
    });
    renderPage();

    await screen.findByText(/Ashby/);
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));

    await waitFor(() =>
      expect(api.connectPortal).toHaveBeenCalledWith(
        "adapter-2",
        expect.objectContaining({ mode: "create" }),
      ),
    );
    expect(
      await screen.findByText(/complete email\/otp verification on the portal yourself/i),
    ).toBeInTheDocument();
  });
});
