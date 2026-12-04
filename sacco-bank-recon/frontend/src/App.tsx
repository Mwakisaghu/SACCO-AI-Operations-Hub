import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { Alert, Spinner } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { PERM } from "@/lib/types";
import { AdministrationPage } from "@/pages/AdministrationPage";
import { AuditTrailPage } from "@/pages/AuditTrailPage";
import { ForgotPasswordPage, LoginPage, ResetPasswordPage } from "@/pages/auth";
import { BankAccountsPage } from "@/pages/BankAccountsPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { PlannedModulePage } from "@/pages/PlannedModulePage";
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

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={<DashboardPage />} />
        <Route path="bank-accounts" element={<RequirePerm perm={PERM.BANK_ACCOUNT_VIEW}><BankAccountsPage /></RequirePerm>} />
        <Route path="admin" element={<RequirePerm perm={PERM.USER_VIEW}><AdministrationPage /></RequirePerm>} />
        <Route path="audit" element={<RequirePerm perm={PERM.AUDIT_VIEW}><AuditTrailPage /></RequirePerm>} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="reconciliations" element={<PlannedModulePage title="Reconciliations" phase="Phases 4–5" description="Create a reconciliation for a bank account and period, run matching, review exceptions and adjustments, then submit for approval." />} />
        <Route path="imports" element={<PlannedModulePage title="Import Centre" phase="Phases 2–3" description="Upload bank statements (Excel, CSV, PDF, OCR, XML, MT940 and more) and cashbook exports, with validation reports and rejected-row explanations." />} />
        <Route path="mapping" element={<PlannedModulePage title="Mapping Studio" phase="Phase 2" description="Map source columns to standard fields, preview extracted records and save versioned, reusable import profiles." />} />
        <Route path="exceptions" element={<PlannedModulePage title="Exception Centre" phase="Phase 4" description="Investigate unpresented payments, deposits in transit, bank charges, direct credits, duplicates and discrepancies." />} />
        <Route path="reports" element={<PlannedModulePage title="Reports" phase="Phase 7" description="Excel reconciliation workbooks, PDF reconciliation statements, exception reports and supporting schedules." />} />
        <Route path="ai" element={<PlannedModulePage title="AI Assistant" phase="Phase 6" description="Claude explanations of exceptions and management commentary. Claude never changes figures, confirms matches or approves reconciliations." />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
