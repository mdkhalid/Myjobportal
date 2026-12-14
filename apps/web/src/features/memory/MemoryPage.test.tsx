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
    exportMemoryBlob: vi.fn(async () => new Blob(["{}"])),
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

  it("confirms an unconfirmed fact and shows unconsented answer state", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    expect(await screen.findByText(/contact\.email/)).toBeInTheDocument();
    expect(screen.getByText(/no reuse/i)).toBeInTheDocument();

    const confirmButtons = screen.getAllByRole("button", { name: /^confirm$/i });
    fireEvent.click(confirmButtons[0]);

    await waitFor(() => expect(api.confirmFact).toHaveBeenCalledWith("fact-1"));
  });
});
