import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DashboardPage } from "./DashboardPage";

const mocks = vi.hoisted(() => ({
  getMyUsage: vi.fn(async () => ({
    period: {
      month: "2026-12",
      start: "2026-12-01T00:00:00+00:00",
      reset_at: "2027-01-01T00:00:00+00:00",
    },
    totals: {
      generations: 3,
      generations_succeeded: 3,
      agent_runs: 1,
      applications: 2,
      batches: 1,
      tokens_in: 0,
      tokens_out: 0,
      cost_usd: 0,
    },
    quotas: {
      monthly_generation_limit: {
        limit: 200,
        used: 3,
        remaining: 197,
        percent: 1.5,
        warning: false,
        exceeded: false,
        period: "monthly",
        reset_at: "2027-01-01T00:00:00+00:00",
      },
      monthly_application_limit: {
        limit: 300,
        used: 2,
        remaining: 298,
        percent: 0.7,
        warning: false,
        exceeded: false,
        period: "monthly",
        reset_at: "2027-01-01T00:00:00+00:00",
      },
      daily_batch_limit: {
        limit: 50,
        used: 1,
        remaining: 49,
        percent: 2,
        warning: false,
        exceeded: false,
        period: "daily",
        reset_at: "2026-12-16T00:00:00+00:00",
      },
    },
    daily: [],
    notes: [],
  })),
  listResumes: vi.fn(async () => []),
  listMatches: vi.fn(async () => ({ items: [] })),
  listApplications: vi.fn(async () => []),
}));

vi.mock("../../app/AuthProvider", () => ({
  useAuth: () => ({
    user: { id: "u1", email: "t@example.com", full_name: "Tester", role: "user" },
    isAuthenticated: true,
    isLoading: false,
  }),
}));

vi.mock("../../lib/api", () => ({
  api: {
    getMyUsage: mocks.getMyUsage,
    listResumes: mocks.listResumes,
    listMatches: mocks.listMatches,
    listApplications: mocks.listApplications,
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <DashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  Object.values(mocks).forEach((fn) => {
    if (typeof fn === "function" && "mockClear" in fn) (fn as { mockClear: () => void }).mockClear();
  });
});

describe("DashboardPage usage card", () => {
  it("renders quota usage for the current user", async () => {
    renderPage();

    expect(await screen.findByText(/usage & limits/i)).toBeInTheDocument();
    expect(await screen.findByText(/tailored resumes/i)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/3\s*\/\s*200/)).toBeInTheDocument());
    expect(mocks.getMyUsage).toHaveBeenCalled();
  });
});
