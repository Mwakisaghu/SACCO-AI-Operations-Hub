import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Info, TrendingUp } from "lucide-react";
import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Alert, Badge, Button, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/utils";
import { Amount, SeverityBadge } from "../../components/common";
import { FA_API, type Kpi, type MonitoringStatus, type Observation, type TrackedObservation } from "../types";

// Categorical slots in fixed order (validated reference palette: first three pass all-pairs CVD checks).
export const SERIES = ["#257de0", "#f47230", "#00b894"];
const MUTED = "var(--color-muted-foreground)";
const GRID = "var(--color-border)";
// Recharts needs numbers to draw; the exact figures are always shown as text in tooltips and tables.
export const num = (v: string | null | undefined) => (v == null ? null : Number(v));
export const compact = (v: number) => new Intl.NumberFormat("en-KE", { notation: "compact", maximumFractionDigits: 1 }).format(v);

const DIRECTION = {
  risk: { icon: AlertTriangle, label: "Risk", cls: "text-destructive" },
  positive: { icon: TrendingUp, label: "Positive", cls: "text-success" },
  info: { icon: Info, label: "Note", cls: "text-info" },
} as const;

function evidence(e: Observation["evidence"][number]) {
  if (e.unit === "money") return formatMoney(String(e.value));
  if (e.unit === "percent") return `${e.value}%`;
  return String(e.value);
}

export function ObservationList({ items, newKeys, empty = "No observations." }: { items: (Observation | TrackedObservation)[]; newKeys?: Set<string>; empty?: string }) {
  if (!items.length) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="space-y-2">
      {items.map((o) => {
        const D = DIRECTION[o.direction];
        return (
          <li key={o.key} className="rounded-md border border-border p-3">
            <div className="flex flex-wrap items-center gap-2">
              <D.icon className={`size-4 ${D.cls}`} aria-hidden />
              <span className="sr-only">{D.label}:</span>
              <span className="font-medium">{o.title}</span>
              {o.direction !== "positive" && <SeverityBadge s={o.severity} />}
              {newKeys?.has(o.key) && <Badge tone="info">New</Badge>}
              {"occurrences" in o && o.occurrences > 1 && <Badge tone="neutral">Seen in {o.occurrences} analyses</Badge>}
              {"status" in o && o.status === "resolved" && <Badge tone="success">Resolved in analysis {o.resolved_analysis}</Badge>}
            </div>
            <p className="mt-1 text-sm">{o.detail}</p>
            {o.evidence.length > 0 && (
              <p className="mt-1 text-xs text-muted-foreground">Evidence: {o.evidence.map((e) => `${e.label} ${evidence(e)}`).join(" · ")}</p>)}
            {"actions" in o && o.actions.length > 0 && <p className="mt-1 text-xs">Follow up: {o.actions.join("; ")}</p>}
          </li>);
      })}
    </ul>);
}

export function KpiTable({ kpis }: { kpis: Kpi[] }) {
  return (
    <Table>
      <THead><tr><TH>Indicator</TH><TH className="text-right">Current</TH><TH className="text-right">Comparative</TH><TH>Definition</TH></tr></THead>
      <TBody>{kpis.map((k) => (
        <TR key={k.code}>
          <TD><span className="font-medium">{k.label}</span>{k.status === "unverified" && <Badge tone="warning" className="ml-1">Unverified</Badge>}</TD>
          <TD className="num text-right">{k.value != null ? `${k.value}%` : <span className="text-xs text-muted-foreground">{k.unavailable ?? "—"}</span>}</TD>
          <TD className="num text-right">{k.comparative != null ? `${k.comparative}%` : "—"}</TD>
          <TD className="max-w-md text-xs text-muted-foreground">{k.definition}{k.notes?.length ? ` (${k.notes.join("; ")})` : ""}</TD>
        </TR>))}</TBody>
    </Table>);
}

function MoneyTip({ active, payload, label }: { active?: boolean; payload?: { name: string; color: string; payload: Record<string, unknown>; dataKey: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-sm">
      <p className="mb-1 font-medium">{label}</p>
      {payload.map((p) => (
        <p key={p.dataKey} className="flex items-center gap-2"><span className="inline-block size-2 rounded-full" style={{ background: p.color }} />
          {p.name}: <span className="num">{formatMoney(String(p.payload[`${p.dataKey}_raw`] ?? ""))}</span></p>))}
    </div>);
}

/** A money line chart with one to three series in fixed category order, a legend and an exact-value tooltip. */
export function MoneyLines({ data, series, x, label, zeroLine }: {
  data: Record<string, string | null>[]; series: { key: string; name: string }[]; x: string; label: string; zeroLine?: boolean }) {
  const rows = data.map((d) => {
    const r: Record<string, unknown> = { [x]: d[x] };
    series.forEach((s) => { r[s.key] = num(d[s.key]); r[`${s.key}_raw`] = d[s.key]; });
    return r;
  });
  return (
    <figure aria-label={label}>
      <figcaption className="mb-2 text-sm font-medium">{label}</figcaption>
      <div className="h-56"><ResponsiveContainer><LineChart data={rows} margin={{ top: 8, right: 16, left: 4, bottom: 0 }}>
        <CartesianGrid stroke={GRID} vertical={false} />
        <XAxis dataKey={x} tick={{ fontSize: 11, fill: MUTED }} tickLine={false} axisLine={{ stroke: GRID }} />
        <YAxis tickFormatter={compact} tick={{ fontSize: 11, fill: MUTED }} tickLine={false} axisLine={false} width={52} />
        {zeroLine && <ReferenceLine y={0} stroke={MUTED} />}
        <Tooltip content={<MoneyTip />} cursor={{ stroke: MUTED, strokeDasharray: "3 3" }} />
        {series.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
        {series.map((s, i) => (
          <Line key={s.key} dataKey={s.key} name={s.name} stroke={SERIES[i]} strokeWidth={2} isAnimationActive={false}
            dot={{ r: 4, fill: SERIES[i], stroke: "var(--color-card)", strokeWidth: 2 }} activeDot={{ r: 5 }} />))}
      </LineChart></ResponsiveContainer></div>
    </figure>);
}

export function Freshness({ m }: { m: MonitoringStatus }) {
  const last = m.last_successful;
  return (
    <div className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
      <div><p className="text-xs text-muted-foreground">Last successful analysis</p>
        <p className="font-medium">{last ? `Analysis ${last.number} · ${formatDateTime(last.created_at)}` : "None yet"}</p></div>
      <div><p className="text-xs text-muted-foreground">Reporting period covered</p>
        <p className="font-medium">{last?.period_start ? `${last.period_start} to ${last.period_end}` : "—"}</p></div>
      <div><p className="text-xs text-muted-foreground">Data last imported</p>
        <p className="font-medium">{m.data_last_changed ? formatDateTime(m.data_last_changed) : "—"}</p>
        {m.new_data_since_last_analysis && <Badge tone="info">New data since the last analysis</Badge>}</div>
      <div><p className="text-xs text-muted-foreground">Scheduled monitoring</p>
        <p className="font-medium">{m.schedule.enabled ? `${m.schedule.frequency} at ${m.schedule.time_of_day}` : "Off"}</p>
        {m.schedule.next_run_at && <p className="text-xs text-muted-foreground">Next: {formatDateTime(m.schedule.next_run_at)}</p>}</div>
    </div>);
}

/** Runs a monitoring analysis now and refreshes everything that shows analyses. */
export function useRunAnalysis() {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "info" | "danger"; text: string } | null>(null);
  const run = async () => {
    setBusy(true); setMessage(null);
    try {
      const r = await api.post<{ status: string; summary: { status: string; message: string } | null; error: string | null }>(`${FA_API}/analyses`, {});
      if (r.error) setMessage({ tone: "danger", text: r.error });
      else if (r.summary) setMessage({ tone: r.summary.status === "completed" ? "success" : "info", text: r.summary.message });
      else {
        // Running in the background (or waiting for a worker): follow it for up to a minute.
        setMessage({ tone: "info", text: "The analysis is running…" });
        for (let i = 0; i < 40; i++) {
          await new Promise((res) => setTimeout(res, 1500));
          const st = await api.get<MonitoringStatus>(`${FA_API}/monitoring`);
          if (!st.job) {
            const last = st.last_check;
            setMessage(last ? { tone: last.status === "completed" ? "success" : "info", text: last.message } : null);
            break;
          }
          if (i === 39) setMessage({ tone: "info", text: "The analysis is queued. It appears here when the worker has run it." });
        }
      }
      await qc.invalidateQueries({ queryKey: ["fa"] });
    } catch (e) {
      setMessage({ tone: "danger", text: e instanceof ApiError ? e.message : "The analysis could not be started" });
    } finally { setBusy(false); }
  };
  return { run, busy, message };
}

export function RunAnalysisButton({ variant = "default" }: { variant?: "default" | "outline" }) {
  const { run, busy, message } = useRunAnalysis();
  return (
    <div className="flex flex-col items-end gap-2">
      <Button variant={variant} loading={busy} onClick={run}><CheckCircle2 className="size-4" />Analyse now</Button>
      {message && <Alert tone={message.tone}>{message.text}</Alert>}
    </div>);
}

export function Money({ v }: { v: string | null | undefined }) {
  return <Amount v={v} />;
}
