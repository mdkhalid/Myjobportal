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
      tos_review_status: "not_recorded",
      canary: {
        status: "passed",
        ran_at: "2026-12-19T00:00:00Z",
        fixture_version: "2026-12-19",
        adapter_version: "1.0.0",
        failure_reasons: [],
        checks: [{ name: "job_board_apply:dry_run", ok: true, detail: "filled without submit" }],
      },
    },
  ]),
  patchAdapterAdmin: vi.fn(async () => ({})),
  runAdapterCanary: vi.fn(async () => ({
    id: "adapter-1",
    domain: "greenhouse.io",
    name: "Greenhouse",
    version: "1.0.0",
    status: "active",
    capabilities: ["apply"],
    account: { status: "not_connected", last_used_at: null },
    consent_required: true,
    account_count: 2,
    tos_review_status: "not_recorded",
    canary: {
      status: "passed",
      ran_at: "2026-12-19T00:00:00Z",
      fixture_version: "2026-12-19",
      adapter_version: "1.0.0",
      failure_reasons: [],
      checks: [],
    },
  })),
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
  listAdminTasks: vi.fn(async (): Promise<any[]> => []),
  replayAdminTask: vi.fn(async () => ({})),
  listAdminConsents: vi.fn(async (): Promise<any[]> => []),
  listAuditLogs: vi.fn(async (): Promise<any[]> => []),
  listAdminAgentRuns: vi.fn(async (): Promise<any[]> => []),
  getAdminAgentRun: vi.fn(async () => ({
    id: "run-1",
    user_id: "u1",
    user_email: "a@example.com",
    kind: "match",
    status: "succeeded",
    model: "deterministic-v1",
    steps: 1,
    tokens_in: 10,
    tokens_out: 5,
    cost_usd: 0,
    error: null,
    created_at: null,
    finished_at: null,
    step_records: [
      {
        idx: 0,
        tool: "search_jobs",
        input_hash: "abc123def456",
        output_hash: "fed654cba321",
        evidence_ok: true,
        latency_ms: 7,
      },
    ],
  })),
  listAdminBatches: vi.fn(async (): Promise<any[]> => []),
  getAdminBatch: vi.fn(async () => ({
    id: "batch-1",
    user_id: "u1",
    user_email: "a@example.com",
    status: "completed",
    total: 1,
    queued: 0,
    running: 0,
    succeeded: 1,
    failed: 0,
    skipped: 0,
    awaiting_user: 0,
    estimated_cost_usd: 0,
    created_at: null,
    started_at: null,
    finished_at: null,
    items: [],
  })),
  listBreakGlass: vi.fn(async (): Promise<any[]> => []),
  listAdminSources: vi.fn(async (): Promise<any[]> => []),
  patchAdminSource: vi.fn(async () => ({})),
  syncAdminSource: vi.fn(async () => ({})),
  listAdminFlags: vi.fn(async (): Promise<any[]> => []),
  patchAdminFlag: vi.fn(async () => ({})),
  getAdminFeedbackSummary: vi.fn(async (): Promise<any> => ({
    totals: [],
    top_saved_companies: [],
    top_dismissed_companies: [],
    top_applied_companies: [],
    recent_signals: [],
  })),
  createBreakGlass: vi.fn(async () => ({
    id: "grant-1",
    admin_id: "admin-1",
    user_id: "u1",
    user_email: "a@example.com",
    reason: "support ticket 1234 investigation",
    created_at: null,
    expires_at: "2026-12-16T13:00:00Z",
    revoked_at: null,
    active: true,
  })),
  revokeBreakGlass: vi.fn(async () => ({})),
  getBreakGlassMemory: vi.fn(async () => ({
    exported_at: "2026-12-16T12:00:00Z",
    facts: [{ fact_key: "contact.email", value: "ada@example.com" }],
    answers: [],
    preferences: {},
    events: [],
  })),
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
    runAdapterCanary: mocks.runAdapterCanary,
    getAdminUsage: mocks.getAdminUsage,
    setUserQuota: mocks.setUserQuota,
    clearUserQuota: mocks.clearUserQuota,
    listAdminTasks: mocks.listAdminTasks,
    replayAdminTask: mocks.replayAdminTask,
    listAdminConsents: mocks.listAdminConsents,
    listAuditLogs: mocks.listAuditLogs,
    listAdminAgentRuns: mocks.listAdminAgentRuns,
    getAdminAgentRun: mocks.getAdminAgentRun,
    listAdminBatches: mocks.listAdminBatches,
    getAdminBatch: mocks.getAdminBatch,
    listBreakGlass: mocks.listBreakGlass,
    listAdminSources: mocks.listAdminSources,
    patchAdminSource: mocks.patchAdminSource,
    syncAdminSource: mocks.syncAdminSource,
    getAdminFeedbackSummary: mocks.getAdminFeedbackSummary,
    listAdminFlags: mocks.listAdminFlags,
    patchAdminFlag: mocks.patchAdminFlag,
    createBreakGlass: mocks.createBreakGlass,
    revokeBreakGlass: mocks.revokeBreakGlass,
    getBreakGlassMemory: mocks.getBreakGlassMemory,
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
  mocks.runAdapterCanary.mockClear();
  mocks.getAdminUsage.mockClear();
  mocks.setUserQuota.mockClear();
  mocks.clearUserQuota.mockClear();
  mocks.listAdminTasks.mockClear();
  mocks.replayAdminTask.mockClear();
  mocks.listAdminConsents.mockClear();
  mocks.listAuditLogs.mockClear();
  mocks.listAdminAgentRuns.mockReset();
  mocks.listAdminAgentRuns.mockResolvedValue([]);
  mocks.listAdminBatches.mockReset();
  mocks.listAdminBatches.mockResolvedValue([]);
  mocks.listBreakGlass.mockReset();
  mocks.listBreakGlass.mockResolvedValue([]);
  mocks.createBreakGlass.mockClear();
  mocks.revokeBreakGlass.mockClear();
  mocks.getBreakGlassMemory.mockClear();
  mocks.getAdminAgentRun.mockClear();
  mocks.getAdminBatch.mockClear();
  mocks.getAdminFeedbackSummary.mockReset();
  mocks.listAdminFlags.mockReset();
  mocks.listAdminFlags.mockResolvedValue([]);
  mocks.patchAdminFlag.mockReset();
  mocks.patchAdminFlag.mockResolvedValue({
    key: "auto_apply",
    environment: "dev",
    enabled: true,
    source: "db",
    default_enabled: false,
    description: "Allow real auto-apply execution paths.",
    updated_by: null,
    updated_at: null,
  });
  mocks.getAdminFeedbackSummary.mockResolvedValue({
    totals: [],
    top_saved_companies: [],
    top_dismissed_companies: [],
    top_applied_companies: [],
    recent_signals: [],
  });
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

  it("runs the offline fixture canary and shows last result", async () => {
    renderPage();

    expect(await screen.findByText(/last canary: passed/i)).toBeInTheDocument();
    expect(screen.getByText(/ToS: not_recorded/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /run canary/i }));

    await waitFor(() => expect(mocks.runAdapterCanary).toHaveBeenCalledWith("adapter-1"));
    expect(await screen.findByText(/canary passed for greenhouse/i)).toBeInTheDocument();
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

    const userIdInput = await screen.findByLabelText(/^user id$/i);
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

  it("replays a failed task from the task monitor", async () => {
    mocks.listAdminTasks.mockResolvedValue([
      {
        id: "task-1",
        task_name: "parse_resume",
        queue: "default",
        status: "failed",
        user_id: "u1",
        attempts: 1,
        error: "Could not parse resume",
        correlation_id: "c1",
        created_at: null,
        started_at: null,
        finished_at: null,
      },
      {
        id: "task-2",
        task_name: "run_matching_agent",
        queue: "default",
        status: "succeeded",
        user_id: "u1",
        attempts: 0,
        error: null,
        correlation_id: "c2",
        created_at: null,
        started_at: null,
        finished_at: null,
      },
    ]);
    renderPage();

    expect(await screen.findByText(/task monitor/i)).toBeInTheDocument();
    expect(await screen.findByText(/parse_resume/i)).toBeInTheDocument();

    const replayButtons = await screen.findAllByRole("button", { name: /replay/i });
    expect(replayButtons).toHaveLength(1);
    fireEvent.click(replayButtons[0]);

    await waitFor(() => expect(mocks.replayAdminTask).toHaveBeenCalledWith("task-1"));
  });

  it("filters and renders the consent audit history", async () => {
    mocks.listAdminConsents.mockResolvedValue([
      {
        id: "consent-1",
        user_id: "u1",
        user_email: "a@example.com",
        scope: "memory_learning",
        adapter_id: null,
        granted: false,
        version: "preference-learning-v1",
        created_at: "2026-12-14T00:00:00Z",
      },
    ]);
    renderPage();

    expect(await screen.findByText(/memory_learning: denied/i)).toBeInTheDocument();

    fireEvent.change(await screen.findByLabelText(/consent user id/i), {
      target: { value: "u1" },
    });
    fireEvent.change(screen.getByLabelText(/consent scope/i), {
      target: { value: "memory_learning" },
    });
    fireEvent.click(screen.getByRole("button", { name: /filter consents/i }));

    await waitFor(() =>
      expect(mocks.listAdminConsents).toHaveBeenCalledWith({
        user_id: "u1",
        scope: "memory_learning",
      }),
    );
  });

  it("inspects agent run steps without payloads", async () => {
    mocks.listAdminAgentRuns.mockResolvedValue([
      {
        id: "run-1",
        user_id: "u1",
        user_email: "a@example.com",
        kind: "match",
        status: "succeeded",
        model: "deterministic-v1",
        steps: 1,
        tokens_in: 10,
        tokens_out: 5,
        cost_usd: 0,
        error: null,
        created_at: null,
        finished_at: null,
      },
    ]);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: /inspect run/i }));

    await waitFor(() => expect(mocks.getAdminAgentRun).toHaveBeenCalledWith("run-1"));
    expect(await screen.findByText(/search_jobs/)).toBeInTheDocument();
    expect(screen.getByText(/hashes only/i)).toBeInTheDocument();
  });

  it("shows the empty feedback state without signal tables", async () => {
    renderPage();

    expect(
      await screen.findByText(/no feedback yet\. saved, dismissed, viewed and applied/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/top applied companies/i)).not.toBeInTheDocument();
    await waitFor(() => expect(mocks.getAdminFeedbackSummary).toHaveBeenCalledWith(10));
  });

  it("renders feedback aggregates and recent signals and changes the limit", async () => {
    mocks.getAdminFeedbackSummary.mockResolvedValue({
      totals: [
        { action: "saved", count: 4 },
        { action: "applied", count: 2 },
      ],
      top_saved_companies: [{ company: "Acme", count: 3 }],
      top_dismissed_companies: [{ company: "Globex", count: 1 }],
      top_applied_companies: [{ company: "Initech", count: 2 }],
      recent_signals: [
        {
          id: "sig-1",
          user_id: "11111111-1111-1111-1111-111111111111",
          job_id: "22222222-2222-2222-2222-222222222222",
          action: "applied",
          weight: 1,
          company: "Initech",
          created_at: "2026-12-19T10:00:00Z",
        },
      ],
    });
    renderPage();

    expect(await screen.findByText(/top applied companies/i)).toBeInTheDocument();
    expect(screen.getByText("Acme (3)")).toBeInTheDocument();
    expect(screen.getByText("Globex (1)")).toBeInTheDocument();
    expect(screen.getByText("Initech (2)")).toBeInTheDocument();
    expect(screen.getByText("applied: 2")).toBeInTheDocument();
    expect(screen.getByText(/job 22222222/)).toBeInTheDocument();
    expect(screen.getByText(/weight 1\.00/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/feedback signal limit/i), {
      target: { value: "25" },
    });
    await waitFor(() => expect(mocks.getAdminFeedbackSummary).toHaveBeenLastCalledWith(25));
  });

  it("renders feature flags for an environment and toggles one", async () => {
    mocks.listAdminFlags.mockResolvedValue([
      {
        key: "auto_apply",
        environment: "dev",
        enabled: false,
        source: "env",
        default_enabled: false,
        description: "Allow real auto-apply execution paths.",
        updated_by: null,
        updated_at: null,
      },
      {
        key: "alerts",
        environment: "dev",
        enabled: true,
        source: "db",
        default_enabled: true,
        description: "Emit saved-search match alerts.",
        updated_by: "11111111-1111-1111-1111-111111111111",
        updated_at: "2026-12-19T00:00:00Z",
      },
    ]);
    renderPage();

    const autoApply = await screen.findByRole("checkbox", { name: /toggle auto_apply/i });
    expect(autoApply).not.toBeChecked();
    const alerts = screen.getByRole("checkbox", { name: /toggle alerts/i });
    expect(alerts).toBeChecked();
    expect(screen.getByText(/env default/i)).toBeInTheDocument();
    expect(screen.getByText(/DB override/i)).toBeInTheDocument();
    await waitFor(() =>
      expect(mocks.listAdminFlags).toHaveBeenCalledWith(undefined),
    );

    fireEvent.click(autoApply);
    await waitFor(() =>
      expect(mocks.patchAdminFlag).toHaveBeenCalledWith("auto_apply", {
        enabled: true,
        environment: "dev",
      }),
    );
    expect(
      await screen.findByText(/feature flag auto_apply enabled for dev/i),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/flag environment/i), {
      target: { value: "staging" },
    });
    await waitFor(() => expect(mocks.listAdminFlags).toHaveBeenLastCalledWith("staging"));
  });

  it("creates a break-glass grant and inspects memory under it", async () => {
    renderPage();

    fireEvent.change(await screen.findByLabelText(/break-glass user id/i), {
      target: { value: "u1" },
    });
    fireEvent.change(screen.getByLabelText(/break-glass reason/i), {
      target: { value: "support ticket 1234 investigation" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create break-glass grant/i }));

    await waitFor(() =>
      expect(mocks.createBreakGlass).toHaveBeenCalledWith({
        user_id: "u1",
        reason: "support ticket 1234 investigation",
        ttl_minutes: 60,
      }),
    );

    fireEvent.click(await screen.findByRole("button", { name: /inspect memory/i }));
    await waitFor(() =>
      expect(mocks.getBreakGlassMemory).toHaveBeenCalledWith("u1", "grant-1"),
    );
    expect(await screen.findByText(/ada@example\.com/)).toBeInTheDocument();
  });
});
