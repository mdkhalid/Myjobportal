import type { ReactNode } from "react";
import { createBrowserRouter, Navigate } from "react-router-dom";

import { LoginPage, SignupPage } from "../features/auth/AuthPages";
import { AdminPage } from "../features/admin/AdminPage";
import { ApplicationsPage } from "../features/applications/ApplicationsPage";
import { BatchesPage } from "../features/batches/BatchesPage";
import { CareerPage } from "../features/career/CareerPage";
import { MemoryPage } from "../features/memory/MemoryPage";
import { PortalsPage } from "../features/portals/PortalsPage";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { GeneratePage } from "../features/generation/GeneratePage";
import { JobDetailPage, JobsPage } from "../features/jobs/JobsPage";
import { MatchesPage } from "../features/matches/MatchesPage";
import { OnboardingPage } from "../features/onboarding/OnboardingPage";
import { ProfilePage } from "../features/profile/ProfilePage";
import { useAuth } from "./AuthProvider";
import { HomePage } from "./HomePage";
import { Layout } from "./Layout";

function RequireAuth({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();
  if (isLoading) return <p className="muted">Checking your session…</p>;
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <HomePage /> },
      { path: "/login", element: <LoginPage /> },
      { path: "/signup", element: <SignupPage /> },
      {
        path: "/onboarding",
        element: (
          <RequireAuth>
            <OnboardingPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app",
        element: (
          <RequireAuth>
            <DashboardPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/jobs",
        element: (
          <RequireAuth>
            <JobsPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/jobs/:jobId",
        element: (
          <RequireAuth>
            <JobDetailPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/matches",
        element: (
          <RequireAuth>
            <MatchesPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/generate/:jobId",
        element: (
          <RequireAuth>
            <GeneratePage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/applications",
        element: (
          <RequireAuth>
            <ApplicationsPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/profile",
        element: (
          <RequireAuth>
            <ProfilePage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/batches",
        element: (
          <RequireAuth>
            <BatchesPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/batches/:batchId",
        element: (
          <RequireAuth>
            <BatchesPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/memory",
        element: (
          <RequireAuth>
            <MemoryPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/career",
        element: (
          <RequireAuth>
            <CareerPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/portals",
        element: (
          <RequireAuth>
            <PortalsPage />
          </RequireAuth>
        ),
      },
      {
        path: "/app/admin",
        element: (
          <RequireAuth>
            <AdminPage />
          </RequireAuth>
        ),
      },
    ],
  },
]);
