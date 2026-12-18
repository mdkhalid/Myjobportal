import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { BatchesPage } from "./BatchesPage";

const batchDetail = {
  id: "batch-123456789",
  status: "completed",
  selection: { mode: "selected" },
  options: {},
  total: 1,
  queued: 0,
  running: 0,
  succeeded: 1,
  failed: 0,
  skipped: 0,
  awaiting_user: 0,
  estimated_cost_usd: 0,
  created_at: "2026-12-14T00:00:00Z",
  started_at: "2026-12-14T00:00:00Z",
  finished_at: "2026-12-14T00:01:00Z",
  preflight: {
    accepted: ["job-123456789"],
    exclusions: [{ job_id: "job-987654321", reason: "dismissed" }],
    total_requested: 2,
    estimated_cost_usd: 0,
    portals: ["greenhouse.io"],
    consents_required: ["greenhouse.io"],
  },
  items: [
    {
      id: "item-123456789",
      job_id: "job-123456789",
      stage: "generated",
      message: null,
      attempts: 1,
      error: null,
      resume_id: "resume-1",
      generation_id: "gen-1",
      application_id: null,
      position: 0,
      started_at: null,
      finished_at: null,
    },
  ],
};

const awaitingAttempt = {
  id: "attempt-1",
  job_id: "job-123456789",
  batch_item_id: "item-123456789",
  adapter_id: null,
  resume_version: 1,
  stage: "awaiting_user",
  dry_run: true,
  evidence: {
    dry_run: true,
    submitted: false,
    unknown_fields: ["phone"],
    fields: { email: { value: "ada@example.com", source: "fact:contact.email" } },
    checklist: { resume_generated: true, adapter_allowlisted: false },
  },
  error: null,
  created_at: null,
  updated_at: null,
};

vi.mock("../../lib/api", () => ({
  api: {
    getBatch: vi.fn(async () => batchDetail),
    createApplyAttempt: vi.fn(async () => awaitingAttempt),
    batchHandoff: vi.fn(async () => ({ ...awaitingAttempt, stage: "filling" })),
    createLiveView: vi.fn(async () => ({
      attempt_id: "attempt-1",
      session_id: "session-1",
      status: "active",
      expires_at: null,
      frame_url: "/api/v1/agent/apply/attempts/attempt-1/live-view/frame",
    })),
    liveViewFrame: vi.fn(async () => new Blob(["png"], { type: "image/png" })),
    liveViewInput: vi.fn(async () => ({ action: "fill", ok: true, final_url: "https://greenhouse.io/jobs/1", blocker: null })),
    closeLiveView: vi.fn(async () => undefined),
    listBatches: vi.fn(async () => []),
    listResumes: vi.fn(async () => []),
    listMatches: vi.fn(async () => ({ items: [], next_cursor: null, has_more: false })),
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/app/batches/batch-123456789"]}>
        <Routes>
          <Route path="/app/batches/:batchId" element={<BatchesPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("BatchesPage detail", () => {
  it("shows preflight and completes a dry-run handoff for unknown fields", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    expect(await screen.findByText(/accepted 1 of 2/i)).toBeInTheDocument();
    expect(screen.getByText(/dismissed/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /dry-run apply/i }));

    expect(await screen.findByText(/waiting for you: phone/i)).toBeInTheDocument();
    expect(screen.getByText(/fact:contact\.email/)).toBeInTheDocument();

    const phoneInput = screen.getByLabelText("phone");
    fireEvent.change(phoneInput, { target: { value: "+91 9000000000" } });
    fireEvent.click(screen.getByRole("button", { name: /submit answers/i }));

    await waitFor(() =>
      expect(api.batchHandoff).toHaveBeenCalledWith(
        "batch-123456789",
        "item-123456789",
        { phone: "+91 9000000000" },
        false,
      ),
    );
  });

  it("opens a live view, polls frames, and fills a canonical field", async () => {
    const { api } = await import("../../lib/api");
    URL.createObjectURL = vi.fn(() => "blob:frame-1");
    URL.revokeObjectURL = vi.fn(() => undefined);
    renderPage();
    await screen.findByText(/accepted 1 of 2/i);

    fireEvent.click(screen.getByRole("button", { name: /dry-run apply/i }));
    await screen.findByText(/waiting for you: phone/i);

    fireEvent.click(screen.getByRole("button", { name: /open live view/i }));
    expect(await screen.findByAltText(/live view frame/i)).toBeInTheDocument();
    expect(api.liveViewFrame).toHaveBeenCalledWith("attempt-1");

    const valueInput = screen.getByLabelText(/live view value/i);
    fireEvent.change(valueInput, { target: { value: "ada@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: /fill field/i }));

    await waitFor(() =>
      expect(api.liveViewInput).toHaveBeenCalledWith(
        "attempt-1",
        expect.objectContaining({ action: "fill", field: "email", value: "ada@example.com" }),
      ),
    );
  });
});
