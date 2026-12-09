import { CheckCircle2, Circle, CircleDashed, Loader2, MinusCircle, PlugZap, XCircle } from "lucide-react";
import { type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Badge, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { cn } from "@/lib/utils";
import type { Connection, Num, ResultChart, ResultTable, RunStatusCode, Stage } from "../types";

/* Formatting ---------------------------------------------------------------------------------------------------- */
const money = new Intl.NumberFormat("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const compactFmt = new Intl.NumberFormat("en-KE", { notation: "compact", maximumFractionDigits: 1 });

/** A figure in accounting style (negatives in brackets). Percentages and multiples keep their unit. */
export function fmt(v: Num | string | undefined, unit = "KES"): string {
  if (v == null || v === "") return "—";
  if (typeof v === "string") return v;
  if (unit === "%") return `${v.toFixed(2)}%`;
  if (unit === "x") return `${v.toFixed(2)}x`;
  if (unit === "count" || unit === "months" || unit === "days") return `${v.toLocaleString("en-KE")} ${unit === "count" ? "" : unit}`.trim();
  const s = money.format(Math.abs(v));
  return v < 0 ? `(${s})` : s;
}
export const compact = (v: number) => compactFmt.format(v);

export function Fig({ v, unit, strong, className }: { v: Num | string | undefined; unit?: string; strong?: boolean; className?: string }) {
  return <span className={cn("num whitespace-nowrap", strong && "font-semibold", typeof v === "number" && v < 0 && "text-foreground", className)}>{fmt(v, unit)}</span>;
}

/* Tabs --------------------------------------------------------------------------------------------------------- */
export function Tabs<T extends string>({ value, onChange, tabs, label, small }: { value: T; onChange: (v: T) => void; tabs: [T, string][]; label: string; small?: boolean }) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-1 border-b border-border">
      {tabs.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={value === k} type="button" onClick={() => onChange(k)}
          className={cn("-mb-px border-b-2 font-medium", small ? "px-2.5 py-1.5 text-xs" : "px-3 py-2 text-sm",
            value === k ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>{l}</button>
      ))}
    </div>
  );
}

/* Status ------------------------------------------------------------------------------------------------------- */
const STATUS: Record<RunStatusCode, [string, "success" | "warning" | "danger" | "info" | "neutral"]> = {
  queued: ["Queued", "info"], running: ["Running", "info"], completed: ["Completed", "success"],
  completed_with_issues: ["Check issues", "warning"], failed: ["Failed", "danger"], skipped: ["Skipped", "neutral"],
};
export function RunStatus({ s }: { s: RunStatusCode }) {
  const [label, tone] = STATUS[s] ?? [s, "neutral"];
  return <Badge tone={tone}>{label}</Badge>;
}
export const isActive = (s?: string) => s === "queued" || s === "running";

export function BasisBadge({ basis }: { basis?: string | null }) {
  if (!basis) return null;
  const tone = basis === "actual" ? "neutral" : basis === "projected" || basis === "estimate" ? "info" : "warning";
  return <Badge tone={tone} className="capitalize">{basis}</Badge>;
}

export function ConnectionChip({ c }: { c: Connection }) {
  return c.available
    ? <span className="inline-flex items-center gap-1.5 rounded-full border border-success/30 bg-success-bg px-2.5 py-1 text-xs font-medium text-success">
        <span className="size-1.5 rounded-full bg-success" aria-hidden />Connected · {c.model}</span>
    : <span className="inline-flex items-center gap-1.5 rounded-full border border-warning/30 bg-warning-bg px-2.5 py-1 text-xs font-medium text-warning" title={c.reason ?? undefined}>
        <PlugZap className="size-3.5" aria-hidden />Claude not available</span>;
}

/* Stages ------------------------------------------------------------------------------------------------------- */
function elapsed(a?: string, b?: string) {
  if (!a) return null;
  const ms = (b ? Date.parse(b) : Date.now()) - Date.parse(a);
  return ms < 1000 ? "<1s" : ms < 60000 ? `${Math.round(ms / 1000)}s` : `${Math.floor(ms / 60000)}m ${Math.round((ms % 60000) / 1000)}s`;
}
const STAGE_ICON = {
  pending: <Circle className="size-4 text-muted-foreground/60" aria-hidden />,
  running: <Loader2 className="size-4 animate-spin text-primary" aria-hidden />,
  done: <CheckCircle2 className="size-4 text-success" aria-hidden />,
  failed: <XCircle className="size-4 text-destructive" aria-hidden />,
  skipped: <MinusCircle className="size-4 text-muted-foreground/50" aria-hidden />,
};
export function StageTimeline({ stages }: { stages: Stage[] }) {
  return (
    <ol className="space-y-0" aria-label="Execution stages">
      {stages.map((s, i) => (
        <li key={s.key} className="relative flex gap-3 pb-4 last:pb-0">
          {i < stages.length - 1 && <span className="absolute left-[7px] top-5 h-[calc(100%-12px)] w-px bg-border" aria-hidden />}
          <span className="relative mt-0.5">{STAGE_ICON[s.status] ?? <CircleDashed className="size-4" />}</span>
          <div className="min-w-0 flex-1">
            <p className={cn("text-sm", s.status === "running" ? "font-medium text-foreground" : s.status === "pending" || s.status === "skipped" ? "text-muted-foreground" : "")}>
              {s.label}{s.status === "skipped" && <span className="text-xs"> (not needed)</span>}
              {s.started_at && <span className="ml-2 text-xs text-muted-foreground">{elapsed(s.started_at, s.finished_at)}</span>}
            </p>
            {s.detail && <p className="truncate text-xs text-muted-foreground" title={s.detail}>{s.detail}</p>}
          </div>
        </li>))}
    </ol>);
}

/* Tables ------------------------------------------------------------------------------------------------------- */
export function DataTable({ t, unit = "KES" }: { t: ResultTable; unit?: string }) {
  return (
    <figure className="space-y-1.5">
      <figcaption className="flex items-center gap-2 text-sm font-medium">{t.title}<BasisBadge basis={t.basis} /></figcaption>
      <div className="overflow-x-auto rounded-md border border-border">
        <Table>
          <THead><TR>{t.columns.map((c, i) => <TH key={i} className={i ? "text-right" : ""}>{c}</TH>)}</TR></THead>
          <TBody>{t.rows.map((r, i) => (
            <TR key={i}>{r.map((v, j) => <TD key={j} className={cn("py-2", j && "text-right")}>{typeof v === "number" ? <Fig v={v} unit={unit} /> : v ?? "—"}</TD>)}</TR>))}
          </TBody>
        </Table>
      </div>
      {t.note && <p className="text-xs text-muted-foreground">{t.note}</p>}
    </figure>);
}

/* Charts ------------------------------------------------------------------------------------------------------- */
// Categorical hues in fixed order (validated palette); never cycled: series beyond three stay in the table.
export const SERIES = ["#257de0", "#f47230", "#00b894"];
const MUTED = "var(--color-muted-foreground)";
const GRID = "var(--color-border)";

function ChartTip({ active, payload, label, unit }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string; unit: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-sm">
      <p className="mb-1 font-medium">{label}</p>
      {payload.map((p) => <p key={p.name} className="flex items-center gap-2"><span className="size-2 rounded-sm" style={{ background: p.color }} />{p.name}<span className="num ml-auto pl-3">{fmt(p.value, unit)}</span></p>)}
    </div>);
}

export function Legend({ names }: { names: string[] }) {
  if (names.length < 2) return null;
  return <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">{names.map((n, i) => <span key={n} className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: SERIES[i] }} />{n}</span>)}</div>;
}

export function ResultChartView({ c, height = 220 }: { c: ResultChart; height?: number }) {
  const series = c.series.slice(0, 3);
  if (!c.x.length || !series.length) return null;
  const data = c.x.map((x, i) => Object.fromEntries([["x", x], ...series.map((s) => [s.name, s.values[i] ?? null])]));
  const axis = { tick: { fontSize: 11, fill: MUTED }, tickLine: false };
  const common = (
    <>
      <CartesianGrid stroke={GRID} vertical={false} />
      <XAxis dataKey="x" {...axis} axisLine={{ stroke: GRID }} />
      <YAxis tickFormatter={(v: number) => (c.unit === "%" ? `${v}%` : compact(v))} {...axis} axisLine={false} width={52} />
      <Tooltip content={<ChartTip unit={c.unit} />} cursor={c.type === "bar" ? { fill: "var(--color-muted)" } : { stroke: MUTED, strokeDasharray: "3 3" }} />
    </>);
  return (
    <figure className="space-y-2" aria-label={c.title}>
      <figcaption className="text-sm font-medium">{c.title}</figcaption>
      <Legend names={series.map((s) => s.name)} />
      <div style={{ height }}>
        <ResponsiveContainer>
          {c.type === "line"
            ? <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>{common}
                {series.map((s, i) => <Line key={s.name} dataKey={s.name} name={s.name} stroke={SERIES[i]} strokeWidth={2} isAnimationActive={false} connectNulls
                  dot={{ r: 4, fill: SERIES[i], stroke: "var(--color-card)", strokeWidth: 2 }} activeDot={{ r: 5 }} />)}</LineChart>
            : <BarChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 0 }} barGap={2} barCategoryGap="30%">{common}
                {series.map((s, i) => <Bar key={s.name} dataKey={s.name} name={s.name} fill={SERIES[i]} radius={[4, 4, 0, 0]} isAnimationActive={false} />)}</BarChart>}
        </ResponsiveContainer>
      </div>
      {c.series.length > 3 && <p className="text-xs text-muted-foreground">{c.series.length - 3} further series are listed in the tables.</p>}
    </figure>);
}

export function Section({ title, children, actions, className }: { title: ReactNode; children: ReactNode; actions?: ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-lg border border-border bg-card", className)}>
      <header className="flex items-center justify-between gap-3 border-b border-border px-5 py-3">
        <h2 className="text-sm font-semibold">{title}</h2>{actions}
      </header>
      <div className="px-5 py-4">{children}</div>
    </section>);
}

export function Paragraphs({ text }: { text?: string | null }) {
  if (!text) return null;
  return <div className="space-y-2 text-sm leading-relaxed">{text.split(/\n+/).filter((p) => p.trim()).map((p, i) => <p key={i}>{p}</p>)}</div>;
}
