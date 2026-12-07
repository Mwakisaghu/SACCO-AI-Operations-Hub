import { type ReactNode } from "react";
import { Badge } from "@/components/ui";
import { cn, formatMoney } from "@/lib/utils";
import type { ExceptionCounts, FrException, Run } from "../types";

export function Tabs<T extends string>({ value, onChange, tabs, label }: { value: T; onChange: (v: T) => void; tabs: [T, string][]; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-1 border-b border-border">
      {tabs.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={value === k} type="button" onClick={() => onChange(k)}
          className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium", value === k ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>{l}</button>
      ))}
    </div>
  );
}

/** Money in accounting style: negatives in brackets. Never parsed into a float. */
export function Amount({ v, strong, className }: { v: string | null | undefined; strong?: boolean; className?: string }) {
  return <span className={cn("num whitespace-nowrap", strong && "font-semibold", className)}>{v == null ? "—" : formatMoney(v)}</span>;
}

export function Pct({ v, note }: { v: string | null | undefined; note?: string | null }) {
  if (v == null) return <span className="text-xs text-muted-foreground" title={note ?? undefined}>{note ? "n/m" : "—"}</span>;
  return <span className="num whitespace-nowrap">{v}%</span>;
}

export const SEVERITY_TONE = { high: "danger", medium: "warning", low: "neutral" } as const;
export function SeverityBadge({ s }: { s: FrException["severity"] }) {
  return <Badge tone={SEVERITY_TONE[s]}>{s}</Badge>;
}

export function RunStatus({ run }: { run: Pick<Run, "status" | "exception_counts"> }) {
  return run.status === "completed"
    ? <Badge tone="success">Completed</Badge>
    : <Badge tone="warning">Preliminary: {run.exception_counts.high} high exception{run.exception_counts.high === 1 ? "" : "s"}</Badge>;
}

export function Counts({ c }: { c: ExceptionCounts }) {
  return <span className="flex gap-1"><Badge tone="danger">{c.high} high</Badge><Badge tone="warning">{c.medium} medium</Badge><Badge tone="neutral">{c.low} low</Badge></span>;
}

export function Kpi({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-card p-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="num mt-1 text-xl font-semibold">{value}</p>
      {sub && <p className="mt-1 text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}

export const KIND_LABEL: Record<string, string> = {
  chart_of_accounts: "Chart of accounts", trial_balance: "Trial balance / budget", gl_entries: "G/L entries",
  fixed_assets: "Fixed asset register", loan_portfolio: "Loan portfolio", account_mapping: "Account mappings",
};

export function periodLabel(start: string, end: string) {
  return `${start} to ${end}`;
}
