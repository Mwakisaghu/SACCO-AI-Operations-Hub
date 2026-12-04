import {
  Blocks, LayoutDashboard, ListChecks, LogOut, Menu, Settings, ShieldCheck, TableProperties, Users, X,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { AGENT_UIS } from "@/agents/registry";
import { useAgents } from "@/lib/agents";
import { useAuth } from "@/lib/auth";
import { PERM } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button, NativeSelect } from "../ui";

export interface NavItem { to: string; label: string; icon: LucideIcon; perm?: string }
export interface NavSection { title: string | null; items: NavItem[] }

export const HUB_NAV: NavItem[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/operations", label: "Operations Centre", icon: Blocks },
];

// Shared platform services available to every agent.
export const PLATFORM_NAV: NavItem[] = [
  { to: "/mapping", label: "Mapping Studio", icon: TableProperties, perm: PERM.MAPPING_VIEW },
  { to: "/audit", label: "Audit Trail", icon: ListChecks, perm: PERM.AUDIT_VIEW },
  { to: "/admin", label: "Administration", icon: Users, perm: PERM.USER_VIEW },
  { to: "/settings", label: "Settings", icon: Settings },
];

/** Builds the sidebar: hub, then one section per enabled + permitted agent, then platform services. */
export function useNavSections(): NavSection[] {
  const { can } = useAuth();
  const agents = useAgents();
  const allowed = (i: NavItem) => !i.perm || can(i.perm);
  const agentSections: NavSection[] = (agents.data ?? [])
    .filter((a) => a.available)
    .flatMap((a) => {
      const ui = AGENT_UIS.find((u) => u.code === a.code);
      if (!ui) return [];
      return [{ title: a.name, items: ui.nav.map((n) => ({ to: `/agents/${ui.slug}${n.path}`, label: n.label, icon: n.icon, perm: n.perm })).filter(allowed) }];
    });
  return [
    { title: null, items: HUB_NAV.filter(allowed) },
    ...agentSections,
    { title: "Platform", items: PLATFORM_NAV.filter(allowed) },
  ];
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { user, membership, selectOrganisation, logout } = useAuth();
  const sections = useNavSections();
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 px-5 py-5">
        <div className="grid size-8 place-items-center rounded-md bg-primary text-primary-foreground"><ShieldCheck className="size-4" /></div>
        <div className="leading-tight">
          <p className="text-sm font-semibold">SACCO AI Operations Hub</p>
          <p className="text-[11px] text-muted-foreground">{membership?.organisation_name}</p>
        </div>
      </div>
      {user && user.memberships.length > 1 && (
        <div className="px-4 pb-3">
          <label htmlFor="org-switch" className="sr-only">Organisation</label>
          <NativeSelect id="org-switch" value={membership?.organisation_id ?? ""} onChange={(e) => selectOrganisation(e.target.value)}>
            {user.memberships.map((m) => <option key={m.organisation_id} value={m.organisation_id}>{m.organisation_name}</option>)}
          </NativeSelect>
        </div>
      )}
      <nav aria-label="Primary" className="flex-1 space-y-4 overflow-y-auto px-3 pb-4">
        {sections.filter((s) => s.items.length).map((s) => (
          <div key={s.title ?? "hub"}>
            {s.title && <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{s.title}</p>}
            <div className="space-y-0.5">
              {s.items.map(({ to, label, icon: Icon }) => (
                <NavLink key={to} to={to} end={to === "/"} onClick={onNavigate}
                  className={({ isActive }) => cn("flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium",
                    isActive ? "bg-accent text-primary" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
                  <Icon className="size-4" aria-hidden />{label}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>
      <div className="border-t border-border p-4">
        <p className="truncate text-sm font-medium">{user?.full_name}</p>
        <p className="truncate text-xs text-muted-foreground">{membership?.role_name} · {membership?.organisation_code}</p>
        <Button variant="ghost" size="sm" className="mt-2 w-full justify-start px-2" onClick={logout}><LogOut />Sign out</Button>
      </div>
    </div>
  );
}

export function AppShell() {
  const { membership } = useAuth();
  const [open, setOpen] = useState(false);
  return (
    <div className="flex h-full">
      <aside className="hidden w-64 shrink-0 border-r border-border bg-card lg:block"><Sidebar /></aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-card shadow-lg">
            <Button variant="ghost" size="icon" className="absolute right-2 top-4" onClick={() => setOpen(false)} aria-label="Close menu"><X /></Button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-border bg-card px-4 py-3 lg:hidden">
          <Button variant="ghost" size="icon" onClick={() => setOpen(true)} aria-label="Open menu"><Menu /></Button>
          <span className="text-sm font-semibold">SACCO AI Operations Hub</span>
        </header>
        {membership?.is_sample_data && (
          <div className="border-b border-warning/30 bg-warning-bg px-6 py-2 text-xs font-medium text-warning" role="note">
            SAMPLE DATA — this organisation contains synthetic demonstration records only.
          </div>
        )}
        <main className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8"><Outlet /></div>
        </main>
      </div>
    </div>
  );
}
