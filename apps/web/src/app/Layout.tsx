import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useUserEvents } from "../lib/sse";
import { useAuth } from "./AuthProvider";

export function Layout() {
  const { user, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();
  useUserEvents(isAuthenticated);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <Link to="/" className="brand">
          MyJobPortal
        </Link>
        <nav>
          {isAuthenticated ? (
            <>
              <NavLink to="/app" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Dashboard
              </NavLink>
              <NavLink to="/onboarding" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Resume
              </NavLink>
              <NavLink to="/app/jobs" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Jobs
              </NavLink>
              <NavLink to="/app/matches" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Matches
              </NavLink>
              <NavLink to="/app/batches" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Batches
              </NavLink>
              <NavLink to="/app/memory" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Memory
              </NavLink>
              <NavLink to="/app/career" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Career
              </NavLink>
              <NavLink to="/app/portals" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Portals
              </NavLink>
              {user?.role === "admin" ? (
                <NavLink to="/app/admin" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                  Admin
                </NavLink>
              ) : null}
              <NavLink to="/app/applications" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Tracker
              </NavLink>
              <NavLink to="/app/profile" className={({ isActive }) => (isActive ? "nav-active" : undefined)}>
                Profile
              </NavLink>
              <span className="muted">{user?.full_name}</span>
              <button type="button" className="link-button" onClick={handleLogout}>
                Log out
              </button>
            </>
          ) : (
            <>
              <Link to="/login">Log in</Link>
              <Link to="/signup" className="button small">
                Sign up
              </Link>
            </>
          )}
        </nav>
      </header>
      <main className="container">
        <Outlet />
      </main>
    </div>
  );
}
