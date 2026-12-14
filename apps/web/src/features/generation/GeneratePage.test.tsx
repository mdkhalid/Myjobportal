import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { GeneratePage } from "./GeneratePage";

vi.mock("../../lib/api", () => ({
  api: {
    getJob: vi.fn(async () => ({
      id: "job-1",
      title: "Backend Engineer",
      company: { id: null, name: "Acme", logo_url: null },
      location: null,
      country: null,
      region: null,
      remote_type: "remote",
      employment_type: "full_time",
      seniority: "senior",
      salary: null,
      posted_at: null,
      tags: [],
      is_saved: false,
      description: "",
      description_html: null,
      apply_url: "https://example.com/apply",
      source: null,
      first_seen_at: null,
    })),
    listResumes: vi.fn(async () => [
      { id: "resume-1", kind: "master", title: "cv.pdf", parse_status: "parsed", parsed: null, confidence: null, version: 1, created_at: null },
    ]),
    createGeneration: vi.fn(async () => ({ generation_id: "gen-1", task_id: "gen-1", status: "succeeded" })),
    getGeneration: vi.fn(async () => ({
      id: "gen-1",
      type: "tailored_resume",
      status: "succeeded",
      job_id: "job-1",
      resume_id: "resume-1",
      result: { summary: "Backend engineer.", skills: ["Python"], experience: [] },
      validation: { passed: true },
      pdf_available: true,
      style: "modern",
      prompt_version: "tailor-v1-deterministic",
      model: "deterministic-v1",
      error: null,
      created_at: null,
      completed_at: null,
    })),
    createApplication: vi.fn(async () => ({})),
    generationDownload: vi.fn(async () => ({ url: null, expires_in: 900 })),
  },
}));

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/app/generate/job-1"]}>
        <Routes>
          <Route path="/app/generate/:jobId" element={<GeneratePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("GeneratePage styles", () => {
  it("sends the selected style and shows the generated style", async () => {
    const { api } = await import("../../lib/api");
    renderPage();

    const select = await screen.findByLabelText(/resume style/i);
    fireEvent.change(select, { target: { value: "modern" } });
    fireEvent.click(screen.getByRole("button", { name: /generate tailored resume/i }));

    await waitFor(() =>
      expect(api.createGeneration).toHaveBeenCalledWith(
        expect.objectContaining({ style: "modern", type: "tailored_resume" }),
      ),
    );
    expect(await screen.findByText("modern")).toBeInTheDocument();
  });
});
