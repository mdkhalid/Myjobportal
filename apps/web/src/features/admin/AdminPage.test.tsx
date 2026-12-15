import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AdminPage } from "./AdminPage";

const mocks = vi.hoisted(() => ({
  role: "admin" as string,
  listAdaptersAdmin: vi.fn(async () => [
    {
      id: "adapter-1",
      domain: "greenhouse.io",
      name: "Greenhouse",
      version: "1.0.0",
      status: "active",
      capabilities: ["apply"],
      account: { status: "not_connected", last_used_at: null },
      consent_required: true,
      account_count: 2,
    },
  ]),
  patchAdapterAdmin: vi.fn(async () => ({})),
  getAdminUsage: vi.fn(async () => ({
    period: {
      month: "2026-12",
      start: "2026-12-01T00:00:00+00:00",
      reset_at: "2027-01-01T00:00:00+00:00",
    },
    users: 3,
    totals: {
      generations: 12,
      generations_succeeded: 10,
      agent_runs: 4,
      applications: 2,
      batches: 1,
      tokens_in: 0,
      tokens_out: 0,
      cost_usd: 0,
    },
    budget: { monthly_budget_usd: 50, spent_usd: 0, remaining_usd: 50, percent: 0 },
    by_model: [
      {
        model: "deterministic-v1",
        generations: 12,
        agent_runs: 0,
        tokens_in: 0,
        tokens_out: 0,
        cost_usd: 0,
      },
    ],
    by_purpose: [],
    daily: [],
    top_users: [{ user_id: "u1", email: "a@example.com", generations: 12, cost_usd: 0 }],
    overrides: [],
    notes: ["Deterministic local runs report $0 until a provider is wired."],
  })),
  setUserQuota: vi.fn(async () => ({})),
  clearUserQuota: vi.fn(async () => undefined),
}));

vi.mock("../../app/AuthProvider", () => ({
  useAuth: () => ({
    user: { id: "user-1", email: "a@example.com", full_name: "Tester", role: mocks.role },
    isAuthenticated: true,
    isLoading: false,
    login: vi.fn(),
    signup: vi.fn(),
    logout: vi.fn(),
  }),
}));

vi.mock("../../lib/api", () => ({
  api: {
    listAdaptersAdmin: mocks.listAdaptersAdmin,
    patchAdapterAdmin: mocks.patchAdapterAdmin,
    getAdminUsage: mocks.getAdminUsage,
    setUserQuota: mocks.setUserQuota,
    clearUserQuota: mocks.clearUserQuota,
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AdminPage />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  mocks.role = "admin";
  mocks.listAdaptersAdmin.mockClear();
  mocks.patchAdapterAdmin.mockClear();
  mocks.getAdminUsage.mockClear();
  mocks.setUserQuota.mockClear();
  mocks.clearUserQuota.mockClear();
});

describe("AdminPage", () => {
  it("hides the console from non-admins without querying", async () => {
    mocks.role = "user";
    renderPage();

    expect(await screen.findByText(/admin role required/i)).toBeInTheDocument();
    expect(mocks.listAdaptersAdmin).not.toHaveBeenCalled();
    expect(mocks.getAdminUsage).not.toHaveBeenCalled();
  });

  it("disables an adapter instantly (kill switch)", async () => {
    renderPage();

    const select = await screen.findByLabelText(/status for greenhouse/i);
    fireEvent.change(select, { target: { value: "disabled" } });

    await waitFor(() =>
      expect(mocks.patchAdapterAdmin).toHaveBeenCalledWith("adapter-1", "disabled"),
    );
  });

  it("renders the usage and cost dashboard for admins", async () => {
    renderPage();

    expect(await screen.findByText(/usage & cost/i)).toBeInTheDocument();
    expect(await screen.findByText(/budget/i)).toBeInTheDocument();
    expect(await screen.findByText(/top users/i)).toBeInTheDocument();
    expect(await screen.findByText(/a@example\.com/)).toBeInTheDocument();
    expect(mocks.getAdminUsage).toHaveBeenCalled();
  });

  it("sets a per-user generation quota override", async () => {
    renderPage();

    const userIdInput = await screen.findByLabelText(/user id/i);
    const limitInput = await screen.findByLabelText(/monthly generation limit/i);
    fireEvent.change(userIdInput, { target: { value: "user-123" } });
    fireEvent.change(limitInput, { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: /save override/i }));

    await waitFor(() =>
      expect(mocks.setUserQuota).toHaveBeenCalledWith("user-123", {
        monthly_generation_limit: 50,
      }),
    );
  });
});
