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
});
