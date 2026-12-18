import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { MemoryPage } from "./MemoryPage";

let learningEnabled = true;

vi.mock("../../lib/api", () => ({
  api: {
    getPreferences: vi.fn(async () => ({
      enabled: learningEnabled,
      weights: { company: { acme: -0.5 }, skill: { python: 0.75 } },
      signal_count: 3,
      signals: [
        {
          id: "sig-1",
          job_id: "job-1",
          action: "dismissed",
          weight: -1,
          features: {},
          created_at: "2026-12-14T00:00:00Z",
        },
      ],
      updated_at: null,
    })),
    togglePreferences: vi.fn(async (enabled: boolean) => {
      learningEnabled = enabled;
      return {
        enabled,
        weights: {},
        signal_count: 3,
        signals: [],
        updated_at: null,
      };
    }),
    forgetPreferences: vi.fn(async () => undefined),
    listFacts: vi.fn(async () => ({
      items: [
        {
          id: "fact-1",
          kind: "contact",
          fact_key: "contact.email",
          value: "ada@example.com",
          source: "resume",
          confidence: 0.9,
          confirmed_at: null,
          version: 1,
          superseded_by: null,
          last_used_at: null,
          created_at: null,
          updated_at: null,
        },
      ],
    })),
    confirmFact: vi.fn(async () => ({})),
    updateFact: vi.fn(async () => ({})),
    deleteFact: vi.fn(async () => undefined),
    listAnswers: vi.fn(async () => ({
      items: [
        {
          id: "answer-1",
          question_text: "Are you authorized to work in the EU?",
          question_key: "key-1",
          answer: true,
          answer_type: "boolean",
          source: "application_answer",
          consent_to_reuse: false,
          confirmed_at: null,
          version: 1,
          last_used_at: null,
          use_count: 0,
          score: null,
          created_at: null,
          updated_at: null,
        },
      ],
    })),
    confirmAnswer: vi.fn(async () => ({})),
    deleteAnswer: vi.fn(async () => undefined),
    createAnswer: vi.fn(async () => ({})),
    requestMemoryExport: vi.fn(async () => ({ task_id: "task-1", status: "queued" })),
    getMemoryExport: vi.fn(async () => ({
      task_id: "task-1",
      status: "succeeded",
      download_url: "/api/v1/memory/export/task-1/download",
      expires_at: "2026-12-23T00:00:00Z",
      counts: { facts: 1, answers: 0, consents: 0, preference_signals: 3, events: 1 },
      error: null,
      created_at: null,
      started_at: null,
      finished_at: null,
    })),
    downloadMemoryExport: vi.fn(async () => new Blob(["zip-bytes"])),
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryPage />
    </QueryClientProvider>,
  );
}

describe("MemoryPage", () => {
  it("renders learned weights and toggles learning off", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    expect(await screen.findByText(/learning on/i)).toBeInTheDocument();
    expect(screen.getByText(/company · acme: -0\.50/)).toBeInTheDocument();
    expect(screen.getByText(/skill · python: \+0\.75/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /disable learning/i }));

    await waitFor(() => expect(api.togglePreferences).toHaveBeenCalledWith(false));
    expect(await screen.findByText("learning off")).toBeInTheDocument();
  });

  it("requests, polls, and downloads the async memory export ZIP", async () => {
    const { api } = await import("../../lib/api");
    URL.createObjectURL = vi.fn(() => "blob:memory-export");
    URL.revokeObjectURL = vi.fn(() => undefined);
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: /export memory \(zip\)/i }));

    await waitFor(() => expect(api.requestMemoryExport).toHaveBeenCalled());
    await waitFor(() => expect(api.getMemoryExport).toHaveBeenCalledWith("task-1"));
    await waitFor(() => expect(api.downloadMemoryExport).toHaveBeenCalledWith("task-1"));
    expect(await screen.findByText(/export ready/i)).toBeInTheDocument();
    expect(clickSpy).toHaveBeenCalled();
    clickSpy.mockRestore();
  });

  it("confirms an unconfirmed fact and shows unconsented answer state", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    expect(await screen.findByText(/contact\.email/)).toBeInTheDocument();
    expect(screen.getByText(/no reuse/i)).toBeInTheDocument();

    const confirmButtons = screen.getAllByRole("button", { name: /^confirm$/i });
    fireEvent.click(confirmButtons[0]);

    await waitFor(() => expect(api.confirmFact).toHaveBeenCalledWith("fact-1"));
  });

  it("edits a fact value in place", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    expect(await screen.findByText(/contact\.email/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^edit$/i }));
    const input = screen.getByLabelText(/edit value for contact\.email/i);
    fireEvent.change(input, { target: { value: "ada.new@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: /^save$/i }));

    await waitFor(() =>
      expect(api.updateFact).toHaveBeenCalledWith("fact-1", {
        value: "ada.new@example.com",
        source: "user_edit",
      }),
    );
  });
});
