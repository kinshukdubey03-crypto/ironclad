import { useEffect, useState } from "react";
import { Route, Routes } from "react-router-dom";
import { useMe } from "../api/hooks";
import ErrorBoundary from "./ErrorBoundary";
import Layout from "./Layout";
import Login from "./Login";
import Overview from "../pages/Overview";
import Jobs from "../pages/Jobs";
import Repositories from "../pages/Repositories";
import Snapshots from "../pages/Snapshots";
import RestoreCenter from "../pages/RestoreCenter";
import Verification from "../pages/Verification";
import Scheduling from "../pages/Scheduling";
import Retention from "../pages/Retention";
import Storage from "../pages/Storage";
import Intelligence from "../pages/Intelligence";
import Activity from "../pages/Activity";
import Settings from "../pages/Settings";
import { Loading } from "../components/ui";

export default function App() {
  const me = useMe();
  const [signedOut, setSignedOut] = useState(false);

  useEffect(() => {
    const signedOutHandler = () => setSignedOut(true);
    const signedInHandler = () => setSignedOut(false);
    window.addEventListener("ironclad:unauthorized", signedOutHandler);
    window.addEventListener("ironclad:authenticated", signedInHandler);
    return () => {
      window.removeEventListener("ironclad:unauthorized", signedOutHandler);
      window.removeEventListener("ironclad:authenticated", signedInHandler);
    };
  }, []);

  if (me.isLoading) {
    return (
      <div className="login-shell">
        <div className="card login-card">
          <Loading label="Checking session" />
        </div>
      </div>
    );
  }

  if (me.isError || signedOut) {
    return <Login />;
  }

  return (
    <ErrorBoundary>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Overview />} />
          <Route path="jobs" element={<Jobs />} />
          <Route path="repositories" element={<Repositories />} />
          <Route path="snapshots" element={<Snapshots />} />
          <Route path="restore" element={<RestoreCenter />} />
          <Route path="verification" element={<Verification />} />
          <Route path="scheduling" element={<Scheduling />} />
          <Route path="retention" element={<Retention />} />
          <Route path="storage" element={<Storage />} />
          <Route path="intelligence" element={<Intelligence />} />
          <Route path="activity" element={<Activity />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<div className="empty">Page not found.</div>} />
        </Route>
      </Routes>
    </ErrorBoundary>
  );
}
