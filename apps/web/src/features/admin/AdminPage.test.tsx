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
});

describe("AdminPage", () => {
  it("hides the console from non-admins without querying", async () => {
    mocks.role = "user";
    renderPage();

    expect(await screen.findByText(/admin role required/i)).toBeInTheDocument();
    expect(mocks.listAdaptersAdmin).not.toHaveBeenCalled();
  });

  it("disables an adapter instantly (kill switch)", async () => {
    renderPage();

    const select = await screen.findByLabelText(/status for greenhouse/i);
    fireEvent.change(select, { target: { value: "disabled" } });

    await waitFor(() =>
      expect(mocks.patchAdapterAdmin).toHaveBeenCalledWith("adapter-1", "disabled"),
    );
  });
});
