import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { JobsPage } from "./JobsPage";

vi.mock("../../lib/api", () => ({
  api: {
    listJobs: vi.fn(async () => ({ items: [], next_cursor: null, has_more: false })),
    listSavedSearches: vi.fn(async () => ({
      items: [
        {
          id: "search-1",
          name: "Remote backend 70+",
          filters: { remote_type: "remote", q: "backend" },
          min_score: 70,
          alerts_enabled: true,
          last_run_at: null,
          created_at: null,
        },
      ],
    })),
    createSavedSearch: vi.fn(async () => ({})),
    patchSavedSearch: vi.fn(async () => ({})),
    deleteSavedSearch: vi.fn(async () => undefined),
    evaluateSavedSearch: vi.fn(async () => ({
      saved_search_id: "search-1",
      candidates: 2,
      alerted: 1,
      job_ids: ["job-1"],
      last_run_at: null,
    })),
    evaluateAllSavedSearches: vi.fn(async () => ({
      searches_evaluated: 1,
      candidates: 2,
      alerted: 1,
    })),
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/app/jobs"]}>
        <Routes>
          <Route path="/app/jobs" element={<JobsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("JobsPage saved searches", () => {
  it("saves current filters as a named search", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    const nameInput = await screen.findByPlaceholderText(/remote backend 70\+/i);
    fireEvent.change(nameInput, { target: { value: "My search" } });
    fireEvent.click(screen.getByRole("button", { name: /save current filters/i }));

    await waitFor(() =>
      expect(api.createSavedSearch).toHaveBeenCalledWith(
        expect.objectContaining({ name: "My search", alerts_enabled: true }),
      ),
    );
  });

  it("evaluates a saved search and reports new alerts", async () => {
    renderPage();

    const evaluateButton = await screen.findByRole("button", { name: /^evaluate$/i });
    fireEvent.click(evaluateButton);

    expect(await screen.findByText(/1 new alert\(s\)/i)).toBeInTheDocument();
  });
});
