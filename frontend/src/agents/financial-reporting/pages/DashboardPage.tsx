import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Circle } from "lucide-react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ErrorState, PageHeader } from "@/components/common";
import { Alert, Button, Card, CardContent, CardHeader, CardTitle, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/utils";
import { FR_API, frPath } from "../api";
import { Amount, Counts, Kpi, RunStatus } from "../components/common";
import type { MappingsResponse, Overview } from "../types";

const INK = "var(--color-primary)";
const MUTED = "var(--color-muted-foreground)";
const GRID = "var(--color-border)";
// Recharts needs numbers to draw; the exact figures are always shown as text in the tooltip and the tables.
const num = (v: string | null) => (v == null ? null : Number(v));
const compact = (v: number) => new Intl.NumberFormat("en-KE", { notation: "compact", maximumFractionDigits: 1 }).format(v);

function TrendTip({ active, payload, label, field }: { active?: boolean; payload?: { payload: Record<string, string | null> }[]; label?: string; field: string }) {
  if (!active || !payload?.length) return null;
  return <div className="rounded-md border border-border bg-card px-3 py-2 text-xs shadow-sm"><p className="font-medium">Period ending {label}</p><p className="num">{formatMoney(payload[0].payload[field])}</p></div>;
}

function Trend({ data }: { data: Overview["trend"] }) {
  if (data.length < 2) return <p className="text-sm text-muted-foreground">Trends appear once there are runs for two or more periods.</p>;
  const rows = data.map((d) => ({ ...d, assets: num(d.total_assets), surplus: num(d.net_surplus) }));
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <figure aria-label="Total assets by period end">
        <figcaption className="mb-2 text-sm font-medium">Total assets</figcaption>
        <div className="h-48"><ResponsiveContainer><LineChart data={rows} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="period_end" tick={{ fontSize: 11, fill: MUTED }} tickLine={false} axisLine={{ stroke: GRID }} />
          <YAxis tickFormatter={compact} tick={{ fontSize: 11, fill: MUTED }} tickLine={false} axisLine={false} width={48} />
          <Tooltip content={<TrendTip field="total_assets" />} cursor={{ stroke: MUTED, strokeDasharray: "3 3" }} />
          <Line dataKey="assets" stroke={INK} strokeWidth={2} dot={{ r: 4, fill: INK, stroke: "var(--color-card)", strokeWidth: 2 }} activeDot={{ r: 5 }} isAnimationActive={false} />
        </LineChart></ResponsiveContainer></div>
      </figure>
      <figure aria-label="Net surplus or deficit by period">
        <figcaption className="mb-2 text-sm font-medium">Net surplus/(deficit) for each period</figcaption>
        <div className="h-48"><ResponsiveContainer><BarChart data={rows} margin={{ top: 8, right: 12, left: 4, bottom: 0 }} barCategoryGap="35%">
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="period_end" tick={{ fontSize: 11, fill: MUTED }} tickLine={false} axisLine={{ stroke: GRID }} />
          <YAxis tickFormatter={compact} tick={{ fontSize: 11, fill: MUTED }} tickLine={false} axisLine={false} width={48} />
          <ReferenceLine y={0} stroke={MUTED} />
          <Tooltip content={<TrendTip field="net_surplus" />} cursor={{ fill: "var(--color-muted)" }} />
          <Bar dataKey="surplus" radius={[4, 4, 0, 0]} isAnimationActive={false}>
            {rows.map((r) => <Cell key={r.period_end} fill={INK} fillOpacity={(r.surplus ?? 0) < 0 ? 0.45 : 1} />)}
          </Bar>
        </BarChart></ResponsiveContainer></div>
        <p className="text-xs text-muted-foreground">Lighter bars are deficits.</p>
      </figure>
    </div>);
}

function GettingStarted({ o, m }: { o: Overview; m?: MappingsResponse }) {
  const steps: [boolean, string, string][] = [
    [o.chart_accounts > 0, "Import the chart of accounts", "/imports"],
    [o.datasets > 0, "Import a trial balance or G/L entries", "/imports"],
    [!!m && m.stats.accounts > 0 && m.stats.unmapped === 0 && m.stats.suggested === 0, "Map every account to a report line", "/mapping"],
    [o.run_count > 0, "Generate the statements", "/runs"],
  ];
  if (steps.every((s) => s[0])) return null;
  return (
    <Card><CardHeader><CardTitle>Getting started</CardTitle></CardHeader>
      <CardContent><ol className="space-y-2 text-sm">{steps.map(([done, label, to]) => (
        <li key={label} className="flex items-center gap-2">{done ? <CheckCircle2 className="size-4 text-success" /> : <Circle className="size-4 text-muted-foreground" />}
          <Link to={frPath(to)} className={done ? "text-muted-foreground line-through" : "hover:underline"}>{label}</Link></li>))}</ol></CardContent></Card>);
}

export function FrDashboardPage() {
  const q = useQuery({ queryKey: ["fr-overview"], queryFn: () => api.get<Overview>(`${FR_API}/overview`) });
  const m = useQuery({ queryKey: ["fr-mappings"], queryFn: () => api.get<MappingsResponse>(`${FR_API}/mappings`) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const o = q.data!;
  const lr = o.latest_run;
  const s = lr?.summary;
  return (
    <div className="space-y-6">
      <PageHeader title="Financial reporting" description="Statements, schedules and analysis from your accounting data. Figures come from the reporting engine and can be traced to the imported rows."
        actions={<Link to={frPath("/runs")}><Button>New reporting run<ArrowRight className="size-4" /></Button></Link>} />
      <GettingStarted o={o} m={m.data} />
      {lr ? <>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Latest run: <Link className="font-medium text-primary hover:underline" to={frPath(`/runs/${lr.id}`)}>Run {lr.run_number}</Link> · {lr.period_start} to {lr.period_end}</span>
          <RunStatus run={{ status: lr.status as "completed", exception_counts: s!.exceptions ?? { high: 0, medium: 0, low: 0, total: 0 } }} />
          {Object.keys(lr.filters).length > 0 && <span className="text-xs text-muted-foreground">(filtered)</span>}
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label={`Total assets (${lr.currency})`} value={<Amount v={s!.total_assets} />} sub={s!.comparative.total_assets ? <>Comparative <Amount v={s!.comparative.total_assets} /></> : undefined} />
          <Kpi label="Total liabilities" value={<Amount v={s!.total_liabilities} />} />
          <Kpi label="Total equity" value={<Amount v={s!.total_equity} />} />
          <Kpi label="Net surplus/(deficit)" value={<Amount v={s!.net_surplus} />} sub={s!.comparative.net_surplus ? <>Comparative <Amount v={s!.comparative.net_surplus} /></> : undefined} />
        </div>
      </> : <Alert tone="info">No reporting runs yet.</Alert>}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi label="Reporting runs" value={o.run_count} sub={`${o.completed_count} without high exceptions`} />
        <Kpi label="Outstanding exceptions (latest run)" value={o.outstanding_exceptions.total} sub={<Counts c={o.outstanding_exceptions} />} />
        <Kpi label="Current reporting period" value={lr ? <span className="text-base">{lr.period_start} to {lr.period_end}</span> : "—"} />
        <Kpi label="Imports waiting" value={o.imports_pending} sub={<Link className="underline" to={frPath("/imports")}>Data imports</Link>} />
      </div>
      <Card><CardHeader><CardTitle>Trends</CardTitle></CardHeader><CardContent><Trend data={o.trend} /></CardContent></Card>
      {o.key_movements.length > 0 && <Card><CardHeader><CardTitle>Key movements in the latest run</CardTitle></CardHeader><CardContent>
        <Table><THead><tr><TH>Account</TH><TH>Report line</TH><TH className="text-right">Current</TH><TH className="text-right">Comparative</TH><TH className="text-right">Change</TH></tr></THead>
          <TBody>{o.key_movements.map((k) => <TR key={k.account_no}><TD>{k.account_no} {k.name}</TD><TD>{k.line_label}</TD><TD className="text-right"><Amount v={k.current} /></TD>
            <TD className="text-right"><Amount v={k.comparative} /></TD><TD className="text-right"><Amount v={k.change} strong /></TD></TR>)}</TBody></Table>
      </CardContent></Card>}
    </div>);
}
