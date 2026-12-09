import { Activity, BarChart3, Brain, ClipboardList, FileBarChart, FileUp, LayoutDashboard, LineChart, ListTree, MessageSquareText, ShieldCheck } from "lucide-react";
import { type ComponentType, lazy, Suspense } from "react";
import { Spinner } from "@/components/ui";
import type { AgentUiManifest } from "../types";
import { FR_SLUG } from "./api";
import { FR } from "./types";

// Pages load on first use, so the rest of the hub does not download this agent (or its charts) up front.
function page<M>(load: () => Promise<M>, name: keyof M & string) {
  const C = lazy(async () => ({ default: (await load())[name] as ComponentType }));
  return <Suspense fallback={<Spinner />}><C /></Suspense>;
}

export const financialReportingUi: AgentUiManifest = {
  code: "financial_reporting",
  slug: FR_SLUG,
  nav: [
    { path: "/dashboard", label: "Dashboard", icon: LayoutDashboard, perm: FR.VIEW },
    { path: "/intelligence", label: "Financial Intelligence", icon: Brain, perm: FR.ANALYST_VIEW },
    { path: "/analyst", label: "Financial Analyst", icon: MessageSquareText, perm: FR.ANALYST_VIEW },
    { path: "/forecasts", label: "Forecasts & Scenarios", icon: LineChart, perm: FR.ANALYST_VIEW },
    { path: "/monitoring", label: "Monitoring", icon: Activity, perm: FR.ANALYST_VIEW },
    { path: "/imports", label: "Data Imports", icon: FileUp, perm: FR.VIEW },
    { path: "/mapping", label: "Account Mapping", icon: ListTree, perm: FR.VIEW },
    { path: "/runs", label: "Reporting Runs", icon: BarChart3, perm: FR.VIEW },
    { path: "/validation", label: "Validation Centre", icon: ShieldCheck, perm: FR.VIEW },
    { path: "/reports", label: "Reports", icon: FileBarChart, perm: FR.REPORT_VIEW },
    { path: "/template", label: "Reporting Template", icon: ClipboardList, perm: FR.VIEW },
  ],
  routes: [
    { path: "dashboard", element: page(() => import("./pages/DashboardPage"), "FrDashboardPage") },
    { path: "imports", element: page(() => import("./pages/ImportsPage"), "ImportsPage") },
    { path: "imports/:id", element: page(() => import("./pages/ImportDetailPage"), "ImportDetailPage") },
    { path: "mapping", element: page(() => import("./pages/MappingPage"), "MappingPage") },
    { path: "runs", element: page(() => import("./pages/RunsPage"), "RunsPage") },
    { path: "runs/:id", element: page(() => import("./pages/RunWorkspacePage"), "RunWorkspacePage") },
    { path: "validation", element: page(() => import("./pages/ValidationPage"), "ValidationPage") },
    { path: "reports", element: page(() => import("./pages/ReportsPage"), "FrReportsPage"), perm: FR.REPORT_VIEW },
    { path: "template", element: page(() => import("./pages/TemplatePage"), "TemplatePage") },
    { path: "intelligence", element: page(() => import("./analyst/pages/IntelligencePage"), "IntelligencePage"), perm: FR.ANALYST_VIEW },
    { path: "analyst", element: page(() => import("./analyst/pages/AnalystPage"), "AnalystPage"), perm: FR.ANALYST_VIEW },
    { path: "forecasts", element: page(() => import("./analyst/pages/ForecastsPage"), "ForecastsPage"), perm: FR.ANALYST_VIEW },
    { path: "forecasts/:id", element: page(() => import("./analyst/pages/ForecastDetailPage"), "ForecastDetailPage"), perm: FR.ANALYST_VIEW },
    { path: "monitoring", element: page(() => import("./analyst/pages/MonitoringPage"), "MonitoringPage"), perm: FR.ANALYST_VIEW },
    { path: "analyses/:id", element: page(() => import("./analyst/pages/AnalysisPage"), "AnalysisPage"), perm: FR.ANALYST_VIEW },
  ],
};
