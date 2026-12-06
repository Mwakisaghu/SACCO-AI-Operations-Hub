import { Banknote, Bot, ClipboardCheck, FileBarChart, FileUp, Landmark, TriangleAlert } from "lucide-react";
import { PlannedModulePage } from "@/pages/PlannedModulePage";
import { BR } from "@/lib/types";
import type { AgentUiManifest } from "../types";
import { BR_SLUG } from "./api";
import { BankAccountsPage } from "./pages/BankAccountsPage";
import { BankProfilesPage } from "./pages/BankProfilesPage";
import { ImportCentrePage } from "./pages/ImportCentrePage";
import { ImportDetailPage } from "./pages/ImportDetailPage";

export const bankReconciliationUi: AgentUiManifest = {
  code: "bank_reconciliation",
  slug: BR_SLUG,
  nav: [
    { path: "/reconciliations", label: "Reconciliations", icon: ClipboardCheck, perm: BR.VIEW },
    { path: "/bank-accounts", label: "Bank Accounts", icon: Banknote, perm: BR.ACCOUNTS_VIEW },
    { path: "/imports", label: "Import Centre", icon: FileUp, perm: BR.VIEW },
    { path: "/bank-profiles", label: "Bank Profiles", icon: Landmark, perm: BR.VIEW },
    { path: "/exceptions", label: "Exception Centre", icon: TriangleAlert, perm: BR.VIEW },
    { path: "/reports", label: "Reports", icon: FileBarChart, perm: BR.REPORT_VIEW },
    { path: "/ai", label: "AI Assistant", icon: Bot, perm: "ai.use" },
  ],
  routes: [
    { path: "bank-accounts", element: <BankAccountsPage />, perm: BR.ACCOUNTS_VIEW },
    { path: "imports", element: <ImportCentrePage /> },
    { path: "imports/:id", element: <ImportDetailPage /> },
    { path: "bank-profiles", element: <BankProfilesPage /> },
    { path: "reconciliations", element: <PlannedModulePage title="Reconciliations" phase="Phases 4–5" description="Create a reconciliation for a bank account and period from accepted statements and cashbooks, run matching, review exceptions and adjustments, then submit for approval." /> },
    { path: "exceptions", element: <PlannedModulePage title="Exception Centre" phase="Phase 4" description="Investigate unpresented payments, deposits in transit, bank charges, direct credits, duplicates and discrepancies." /> },
    { path: "reports", element: <PlannedModulePage title="Reports" phase="Phase 7" description="Excel reconciliation workbooks, PDF reconciliation statements, exception reports and supporting schedules." /> },
    { path: "ai", element: <PlannedModulePage title="AI Assistant" phase="Phase 6" description="Claude explanations of exceptions and management commentary. Claude never changes figures, confirms matches or approves reconciliations." /> },
  ],
};
