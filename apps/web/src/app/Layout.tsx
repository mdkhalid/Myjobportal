import { Link, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "./AuthProvider";

export function Layout() {
  const { user, isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();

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
