import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, setCsrf } from "../api/client";
import { useOverview } from "../api/hooks";
import { Badge, Button } from "../components/ui";

const NAV = [
  { to: "/", label: "Overview", icon: "◫" },
  { to: "/jobs", label: "Backup Jobs", icon: "▤" },
  { to: "/repositories", label: "Repositories", icon: "▣" },
  { to: "/snapshots", label: "Snapshots", icon: "❐" },
  { to: "/restore", label: "Restore Center", icon: "⇄" },
  { to: "/verification", label: "Verification", icon: "✓" },
  { to: "/scheduling", label: "Scheduling", icon: "◷" },
  { to: "/retention", label: "Retention", icon: "⌫" },
  { to: "/storage", label: "Storage", icon: "▥" },
  { to: "/intelligence", label: "Recovery Intelligence", icon: "◈" },
  { to: "/activity", label: "Activity & Reports", icon: "≡" },
  { to: "/settings", label: "Settings", icon: "⚙" },
];

const TITLES: Record<string, string> = {
  "/": "Overview",
  "/jobs": "Backup Jobs",
  "/repositories": "Repositories",
  "/snapshots": "Snapshots",
  "/restore": "Restore Center",
  "/verification": "Verification",
  "/scheduling": "Scheduling",
  "/retention": "Retention",
  "/storage": "Storage",
  "/intelligence": "Recovery Intelligence",
  "/activity": "Activity & Reports",
  "/settings": "Settings",
};

export default function Layout() {
  const location = useLocation();
  const overview = useOverview();
  const queryClient = useQueryClient();
  const [online, setOnline] = useState(window.navigator.onLine);
  const logout = useMutation({
    mutationFn: () => api<{ authenticated: boolean }>("/auth/session", { method: "DELETE" }),
    onSettled: () => {
      setCsrf(null);
      queryClient.invalidateQueries();
    },
  });

  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);

  const posture = overview.data?.readiness.posture ?? "UNKNOWN";
  const alerts = (overview.data?.readiness.critical_findings ?? 0) + (overview.data?.readiness.warning_findings ?? 0);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <nav className="sidebar" aria-label="Main navigation">
        <div className="brand">
          <div className="brand-name">IRONCLAD</div>
          <div className="brand-tag">Protected. Verified. Recoverable.</div>
        </div>
        <div className="nav">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.to === "/"}>
              <span className="nav-icon" aria-hidden="true">
                {item.icon}
              </span>
              {item.label}
            </NavLink>
          ))}
        </div>
        <div className="sidebar-footer">
          <div>v1.0.0 · MIT</div>
          <div>{online ? "online" : "offline — showing last data"}</div>
        </div>
      </nav>
      <div className="main">
        <header className="topbar">
          <div className="topbar-title">{TITLES[location.pathname] ?? "IRONCLAD"}</div>
          <div className="topbar-actions">
            <Badge value={posture} label={`posture: ${posture.toLowerCase()}`} />
            {alerts > 0 && <span className="badge warn">{alerts} alert{alerts === 1 ? "" : "s"}</span>}
            <Button size="small" variant="ghost" onClick={() => logout.mutate()}>
              Sign out
            </Button>
          </div>
        </header>
        <main className="content" id="main-content">
          {!online && (
            <div className="banner warn mb1" role="status">
              The browser is offline. Values below may be stale.
            </div>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  );
}
