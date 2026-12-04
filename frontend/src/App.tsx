import { Navigate, Outlet, Route, Routes, useLocation, useParams } from "react-router-dom";
import type { ReactNode } from "react";
import { agentUi, AGENT_UIS } from "@/agents/registry";
import { AppShell } from "@/components/layout/AppShell";
import { useAgents } from "@/lib/agents";
import { Alert, Spinner } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { PERM } from "@/lib/types";
import { AdministrationPage } from "@/pages/AdministrationPage";
import { AuditTrailPage } from "@/pages/AuditTrailPage";
import { ForgotPasswordPage, LoginPage, ResetPasswordPage } from "@/pages/auth";
import { DashboardPage } from "@/pages/DashboardPage";
import { MappingStudioPage } from "@/pages/MappingStudioPage";
import { OperationsCentrePage } from "@/pages/OperationsCentrePage";
import { SettingsPage } from "@/pages/SettingsPage";

function RequireAuth({ children }: { children: ReactNode }) {
  const { status, membership, user } = useAuth();
  const loc = useLocation();
  if (status === "loading") return <Spinner label="Restoring session" />;
  if (status === "signed_out") return <Navigate to="/login" replace state={{ from: loc.pathname }} />;
  if (!membership) {
    return <div className="mx-auto max-w-lg p-8"><Alert tone="warning" title="No organisation access">
      {user?.email} is not an active member of any organisation. Ask an administrator to add you.</Alert></div>;
  }
  return <>{children}</>;
}

function RequirePerm({ perm, children }: { perm: string; children: ReactNode }) {
  const { can } = useAuth();
  return can(perm) ? <>{children}</> : <Alert tone="warning" title="Access restricted">Your role does not include access to this area.</Alert>;
}

/** Agent routes render only when the organisation has the agent enabled and the user may open it. */
function AgentGate({ children }: { children: ReactNode }) {
  const { slug = "" } = useParams();
  const agents = useAgents();
  const ui = agentUi(slug);
  if (agents.isLoading) return <Spinner />;
  const info = agents.data?.find((a) => a.slug === slug);
  if (!ui || !info) return <Alert tone="warning" title="Unknown operation">This agent is not installed.</Alert>;
  if (!info.enabled) return <Alert tone="warning" title={`${info.name} is not enabled`}>An administrator can enable it under Administration.</Alert>;
  if (!info.permitted) return <Alert tone="warning" title="Access restricted">Your role does not include access to {info.name}.</Alert>;
  return <>{children}</>;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={<DashboardPage />} />
        <Route path="operations" element={<OperationsCentrePage />} />
        {AGENT_UIS.map((ui) => (
          <Route key={ui.code} path={`agents/:slug`} element={<AgentGate><Outlet /></AgentGate>}>
            {ui.routes.map((r) => (
              <Route key={r.path} path={r.path} element={r.perm ? <RequirePerm perm={r.perm}>{r.element}</RequirePerm> : r.element} />
            ))}
            <Route index element={<Navigate to={ui.nav[0].path.slice(1)} replace />} />
          </Route>
        ))}
        <Route path="mapping" element={<RequirePerm perm={PERM.MAPPING_VIEW}><MappingStudioPage /></RequirePerm>} />
        <Route path="admin" element={<RequirePerm perm={PERM.USER_VIEW}><AdministrationPage /></RequirePerm>} />
        <Route path="audit" element={<RequirePerm perm={PERM.AUDIT_VIEW}><AuditTrailPage /></RequirePerm>} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
