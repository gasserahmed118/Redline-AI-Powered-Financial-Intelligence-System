import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { Dashboard } from "./pages/Dashboard";
import { Companies } from "./pages/Companies";
import { Reports } from "./pages/Reports";
import { RunDetail } from "./pages/RunDetail";
import { Briefing } from "./pages/Briefing";
import { Review } from "./pages/Review";
import { Activity } from "./pages/Activity";
import { Recipients } from "./pages/Recipients";
import { Settings } from "./pages/Settings";

function RedirectReport({ toTimeline = false }: { toTimeline?: boolean }) {
  const { id } = useParams();
  const target = toTimeline ? `/reports/${id}/timeline` : `/reports/${id}`;
  return <Navigate to={target} replace />;
}

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Dashboard />} />
        {/* Primary user-facing routes */}
        <Route path="companies" element={<Companies />} />
        <Route path="reports" element={<Reports />} />
        <Route path="reports/:id" element={<Briefing />} />
        <Route path="reports/:id/timeline" element={<RunDetail />} />
        <Route path="review" element={<Review />} />
        {/* Secondary destinations */}
        <Route path="activity" element={<Activity />} />
        <Route path="recipients" element={<Recipients />} />
        <Route path="settings" element={<Settings />} />
        {/* Back-compat aliases so any pre-existing bookmarks keep working */}
        <Route path="watchlist" element={<Navigate to="/companies" replace />} />
        <Route path="runs" element={<Navigate to="/reports" replace />} />
        <Route path="runs/:id" element={<RedirectReport toTimeline />} />
        <Route path="runs/:id/briefing" element={<RedirectReport />} />
        <Route path="approvals" element={<Navigate to="/review" replace />} />
        <Route path="actions" element={<Navigate to="/activity" replace />} />
        <Route path="contacts" element={<Navigate to="/recipients" replace />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
