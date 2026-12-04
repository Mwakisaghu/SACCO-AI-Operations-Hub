import type { LucideIcon } from "lucide-react";
import type { ReactElement } from "react";

export interface AgentNavItem { path: string; label: string; icon: LucideIcon; perm?: string }
export interface AgentRoute { path: string; element: ReactElement; perm?: string }

/**
 * Frontend half of an agent. The backend manifest decides whether the agent is
 * enabled and permitted; this decides how it appears in the hub. Routes are
 * mounted under /agents/<slug>/.
 */
export interface AgentUiManifest {
  code: string;
  slug: string;
  nav: AgentNavItem[];
  routes: AgentRoute[];
}
