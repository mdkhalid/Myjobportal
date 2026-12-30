import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { CareerPage } from "./CareerPage";

vi.mock("../../lib/api", () => ({
  api: {
    getSkillRoadmap: vi.fn(async () => ({
      items: [
        {
          skill: "kubernetes",
          priority: 1,
          share: 0.57,
          why: "'kubernetes' is missing from 8 of your top 20 matches (40%)",
          actions: ["Build a small portfolio project demonstrating kubernetes end-to-end."],
        },
      ],
      matches_considered: 20,
      total_gap_mentions: 14,
      generated_by: "skill-roadmap-v1-deterministic",
    })),
    getSalaryInsights: vi.fn(async () => ({
      currency: "USD",
      sample_size: 3,
      window_days: 180,
      sources: ["remoteok"],
      band: { min: 110, p25: 110, median: 110, p75: 210, max: 300 },
      percentiles: { p10: 110, p25: 110, p50: 110, p75: 210, p90: 300 },
      warnings: ["Small sample (n=3): treat ranges as directional only."],
    })),
    getCareerPlan: vi.fn(async () => ({
      summary: "This week: close the 'kubernetes' gap.",
      days: [{ day: 1, kind: "skills", title: "Deep-dive session: kubernetes (top roadmap gap)." }],
      generated_by: "career-plan-v1-deterministic",
    })),
    getInterviewPrep: vi.fn(async () => ({
      job_id: "job-1",
      job_title: "Senior Backend Engineer",
      questions: [],
      generated_by: "interview-prep-v1-deterministic",
    })),
  },
}));

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <CareerPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("CareerPage", () => {
  it("renders roadmap, salary, and plan sections", async () => {
    renderPage();

    expect(await screen.findByText(/57% of gaps/)).toBeTruthy();
    expect(screen.getAllByText(/kubernetes/).length).toBeGreaterThan(0);
    expect(await screen.findByText(/Sample n=3/)).toBeTruthy();
    expect(screen.getByText(/Small sample/)).toBeTruthy();
    expect(await screen.findByText(/Deep-dive session: kubernetes/)).toBeTruthy();
    expect(screen.getByText(/Interview prep/)).toBeTruthy();
  });
});
