import { BookOpen, CalendarClock, Database, History, Settings, Sparkles } from "lucide-react";
import { type ComponentType, lazy, Suspense } from "react";
import { Spinner } from "@/components/ui";
import type { AgentUiManifest } from "../types";
import { FA_SLUG } from "./api";
import { FA } from "./types";

// Pages load on first use, so the rest of the hub does not download this agent (or its charts) up front.
function page<M>(load: () => Promise<M>, name: keyof M & string) {
  const C = lazy(async () => ({ default: (await load())[name] as ComponentType }));
  return <Suspense fallback={<Spinner />}><C /></Suspense>;
}

export const financialAnalystUi: AgentUiManifest = {
  code: "financial_analyst",
  slug: FA_SLUG,
  nav: [
    { path: "/workspace", label: "Workspace", icon: Sparkles, perm: FA.VIEW },
    { path: "/history", label: "History", icon: History, perm: FA.VIEW },
    { path: "/schedules", label: "Schedules", icon: CalendarClock, perm: FA.VIEW },
    { path: "/data", label: "Data", icon: Database, perm: FA.VIEW },
    { path: "/instructions", label: "Instructions", icon: BookOpen, perm: FA.VIEW },
    { path: "/settings", label: "Settings", icon: Settings, perm: FA.VIEW },
  ],
  routes: [
    { path: "workspace", element: page(() => import("./pages/WorkspacePage"), "WorkspacePage") },
    { path: "runs/:id", element: page(() => import("./pages/RunPage"), "RunPage") },
    { path: "history", element: page(() => import("./pages/HistoryPage"), "HistoryPage") },
    { path: "compare", element: page(() => import("./pages/HistoryPage"), "ComparePage") },
    { path: "schedules", element: page(() => import("./pages/SchedulesPage"), "SchedulesPage") },
    { path: "data", element: page(() => import("./pages/DataPage"), "DataPage") },
    { path: "instructions", element: page(() => import("./pages/InstructionsPage"), "InstructionsPage") },
    { path: "settings", element: page(() => import("./pages/SettingsPage"), "SettingsPage") },
  ],
};
