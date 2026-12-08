import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSpreadsheet, FileText, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Can, ErrorState, PageHeader } from "@/components/common";
import { useAiHistory, useAiStatus, useRunAiTask } from "@/components/ai/useAi";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FR_AGENT, FR_API, frPath } from "../../api";
import { Amount, Tabs } from "../../components/common";
import { FR } from "../../types";
import { KpiTable, ObservationList } from "../components/shared";
import { FA_ANALYSIS, FA_API, type AnalysisDetail, type AnalystReport, type Commentary, type ForecastBrief } from "../types";

type View = "overview" | "budget" | "commentary" | "reports";

function Section({ c, analysisId }: { c: Commentary; analysisId: string }) {
  const qc = useQueryClient();
  const [body, setBody] = useState(c.body);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setBody(c.body), [c.body]);
  const save = async () => {
    setBusy(true); setErr(null);
    try { await api.put(`${FA_API}/analyses/${analysisId}/commentary/${c.section}`, { body }); await qc.invalidateQueries({ queryKey: ["fa", "commentary", analysisId] }); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "Could not save"); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2"><label htmlFor={`c-${c.section}`} className="text-sm font-medium">{c.title}</label>
        {c.origin_label && <Badge tone={c.origin === "user" ? "neutral" : "info"}>{c.origin_label}</Badge>}
        {c.updated_by && <span className="text-xs text-muted-foreground">{c.updated_by} · {formatDateTime(c.updated_at)}</span>}</div>
      <Can perm={FR.ANALYST_RUN} fallback={<p className="whitespace-pre-line text-sm">{c.body || "—"}</p>}>
        <Textarea id={`c-${c.section}`} rows={4} maxLength={8000} value={body} onChange={(e) => setBody(e.target.value)} />
        <Button size="sm" variant="outline" disabled={body === c.body} loading={busy} onClick={save}>Save</Button>
      </Can>
      {err && <Alert tone="danger">{err}</Alert>}
    </div>);
}

function CommentaryPanel({ a }: { a: AnalysisDetail }) {
  const qc = useQueryClient();
  const { status } = useAiStatus();
  const q = useQuery({ queryKey: ["fa", "commentary", a.id], queryFn: () => api.get<Commentary[]>(`${FA_API}/analyses/${a.id}/commentary`) });
  const hist = useAiHistory<{ title: string; sections: Record<string, string> }>(FA_ANALYSIS, a.id, "analysis_commentary");
  const { run, busy, error, errorTone } = useRunAiTask(FR_AGENT, FA_ANALYSIS, a.id);
  const latest = hist.data?.[0];
  const take = async (overwrite: boolean) => {
    if (!latest) return;
    await api.post(`${FA_API}/analyses/${a.id}/commentary/from-ai`, { ai_analysis_id: latest.id, overwrite });
    await qc.invalidateQueries({ queryKey: ["fa", "commentary", a.id] });
  };
  return (
    <Card><CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
      <div><CardTitle>Management commentary</CardTitle><CardDescription>Shown in the management reports with its origin. An AI draft is only a starting point: review and edit it before use.</CardDescription></div>
      <Can perm={FR.ANALYST_RUN}><div className="flex flex-wrap gap-2">
        {status.data?.available && <Button size="sm" variant="outline" loading={busy === "analysis_commentary"} onClick={() => run("analysis_commentary")}><Sparkles className="size-4" />Draft with AI</Button>}
        {latest?.status === "completed" && <><Button size="sm" variant="outline" onClick={() => take(false)}>Fill empty sections from the AI draft</Button>
          <Button size="sm" variant="ghost" onClick={() => take(true)}>Replace all with the AI draft</Button></>}</div></Can></CardHeader>
      <CardContent className="space-y-4">
        {error && <Alert tone={errorTone}>{error}</Alert>}
        {latest && <p className="text-xs text-muted-foreground"><Badge tone="info">AI draft</Badge> {formatDateTime(latest.created_at)}{latest.warnings.length ? ` · ${latest.warnings.join(" ")}` : ""}</p>}
        {q.isLoading ? <Spinner /> : q.isError ? <ErrorState error={q.error} /> : q.data!.map((c) => <Section key={c.section} c={c} analysisId={a.id} />)}
      </CardContent></Card>);
}

function ReportsPanel({ a }: { a: AnalysisDetail }) {
  const qc = useQueryClient();
  const kinds = useQuery({ queryKey: ["fa", "report-kinds"], queryFn: () => api.get<{ kind: string; label: string; needs_forecast: boolean }[]>(`${FA_API}/report-kinds`) });
  const forecasts = useQuery({ queryKey: ["fa", "forecasts"], queryFn: () => api.get<ForecastBrief[]>(`${FA_API}/forecasts`) });
  const hist = useQuery({ queryKey: ["fa", "reports", a.id], queryFn: () => api.get<AnalystReport[]>(`${FA_API}/analyses/${a.id}/reports`) });
  const [forecast, setForecast] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const gen = async (kind: string) => {
    setBusy(kind); setError(null);
    try {
      const r = await api.post<AnalystReport>(`${FA_API}/analyses/${a.id}/reports`, { kind, forecast_id: forecast || null });
      await qc.invalidateQueries({ queryKey: ["fa", "reports"] });
      await api.download(`${FR_API}/reports/${r.id}/download`, r.file_name);
    } catch (e) { setError(e instanceof ApiError ? e.message : "Could not generate the report"); } finally { setBusy(null); }
  };
  return (
    <div className="space-y-4">
      {a.summary.preliminary && <Alert tone="warning" title="Preliminary">The reporting run has high-severity validation exceptions. Reports are marked PRELIMINARY on every page.</Alert>}
      <Field label="Forecast to include" htmlFor="rp-fc" hint="Forecast and scenario reports and the three-statement model need one; by default the monitored or latest forecast is used.">
        <NativeSelect id="rp-fc" value={forecast} onChange={(e) => setForecast(e.target.value)}><option value="">Monitored or latest forecast</option>
          {(forecasts.data ?? []).map((f) => <option key={f.id} value={f.id}>{f.number}. {f.name} (v{f.version})</option>)}</NativeSelect></Field>
      <Can perm={FR.ANALYST_RUN}><div className="grid gap-2 md:grid-cols-2">{(kinds.data ?? []).map((k) => (
        <div key={k.kind} className="flex items-center justify-between gap-3 rounded-md border border-border bg-card p-3">
          <div className="flex items-start gap-2">{k.kind.endsWith("workbook") ? <FileSpreadsheet className="mt-0.5 size-4 text-primary" /> : <FileText className="mt-0.5 size-4 text-primary" />}
            <div><p className="text-sm font-medium">{k.label}</p>{k.needs_forecast && <p className="text-xs text-muted-foreground">Includes a forecast</p>}</div></div>
          <Button size="sm" loading={busy === k.kind} disabled={k.needs_forecast && !(forecasts.data ?? []).length} onClick={() => gen(k.kind)}>Generate</Button></div>))}</div></Can>
      {error && <Alert tone="danger">{error}</Alert>}
      <h3 className="text-sm font-semibold">Generated from this analysis</h3>
      {hist.isLoading ? <Spinner /> : !(hist.data ?? []).length ? <p className="text-sm text-muted-foreground">No reports yet.</p> :
        <Table><THead><tr><TH>File</TH><TH>Generated</TH><TH>SHA-256</TH><TH /></tr></THead>
          <TBody>{hist.data!.map((r) => <TR key={r.id}><TD><div className="font-medium">{r.file_name}</div><div className="text-xs text-muted-foreground">{r.kind_label}</div>
            {r.out_of_date && <Badge tone="warning">Commentary changed since</Badge>}</TD><TD className="text-xs">{formatDateTime(r.created_at)}<br />{r.created_by}</TD>
            <TD className="font-mono text-[11px] text-muted-foreground">{r.sha256.slice(0, 16)}…</TD>
            <TD><Button size="sm" variant="outline" onClick={() => api.download(`${FR_API}/reports/${r.id}/download`, r.file_name)}><Download />Download</Button></TD></TR>)}</TBody></Table>}
    </div>);
}

export function AnalysisPage() {
  const { id } = useParams();
  const [view, setView] = useState<View>("overview");
  const q = useQuery({ queryKey: ["fa", "analysis", id], queryFn: () => api.get<AnalysisDetail>(`${FA_API}/analyses/${id}`) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const a = q.data!;
  if (a.status !== "completed") return <Alert tone="info" title={`Analysis ${a.number}`}>{a.message}</Alert>;
  const r = a.results;
  const b = r.budget;
  return (
    <div className="space-y-6">
      <PageHeader title={`Analysis ${a.number}`} description={`${r.headline.period_start} to ${r.headline.period_end} (${r.headline.period_kind}) · run ${r.run.number} · ${formatDateTime(a.created_at)}. ${a.message}`} />
      <p className="text-sm">Sources: <Link className="text-primary hover:underline" to={frPath(`/runs/${r.run.id}`)}>Run {r.run.number}</Link>
        {Object.entries(r.sources).filter(([k, v]) => k !== "run" && v).map(([k, v]) => <span key={k}> · {k.replace("_", " ")}: {v!.label}</span>)}</p>
      <Tabs label="Analysis views" value={view} onChange={setView} tabs={[["overview", "Figures and observations"], ["budget", "Budget"], ["commentary", "Commentary"], ["reports", "Management reports"]]} />
      {view === "overview" && <>
        <Card><CardHeader><CardTitle>Key figures ({r.headline.currency})</CardTitle></CardHeader><CardContent>
          <Table><THead><tr><TH>Figure</TH><TH className="text-right">Current</TH><TH className="text-right">Comparative</TH><TH className="text-right">Start of period</TH></tr></THead>
            <TBody>{Object.entries(r.figures).map(([k, f]) => <TR key={k}><TD>{f.label}</TD><TD className="text-right"><Amount v={f.current} /></TD>
              <TD className="text-right"><Amount v={f.comparative} /></TD><TD className="text-right"><Amount v={f.opening} /></TD></TR>)}</TBody></Table></CardContent></Card>
        <Card><CardHeader><CardTitle>Indicators</CardTitle></CardHeader><CardContent><KpiTable kpis={r.kpis} /></CardContent></Card>
        <Card><CardHeader><CardTitle>Observations</CardTitle></CardHeader><CardContent><ObservationList items={r.observations} newKeys={new Set(r.changes?.new ?? [])} /></CardContent></Card>
      </>}
      {view === "budget" && <Card><CardHeader><CardTitle>Budget versus actual</CardTitle>{b.available && <CardDescription>Significant: at least {b.threshold_pct}% and above the materiality amount. A positive variance is favourable for income and expenses alike (expenses are negative).</CardDescription>}</CardHeader>
        <CardContent className="space-y-4">{!b.available ? <p className="text-sm text-muted-foreground">{b.reason}</p> : <>
          <Table><THead><tr><TH>Line</TH><TH className="text-right">Actual</TH><TH className="text-right">Budget</TH><TH className="text-right">Variance</TH><TH className="text-right">%</TH><TH>Largest accounts</TH></tr></THead>
            <TBody>{b.lines.map((x) => <TR key={x.code}><TD className={x.kind === "total" ? "font-semibold" : ""}>{x.label}{x.significant && <Badge tone={x.favourable ? "success" : "danger"} className="ml-1">{x.favourable ? "Favourable" : "Unfavourable"}</Badge>}</TD>
              <TD className="text-right"><Amount v={x.actual} /></TD><TD className="text-right"><Amount v={x.budget} /></TD><TD className="text-right"><Amount v={x.variance} strong /></TD>
              <TD className="num text-right">{x.variance_pct ?? "—"}</TD><TD className="text-xs">{x.accounts.slice(0, 2).map((ac) => `${ac.account_no} ${ac.name ?? ""}`).join("; ")}</TD></TR>)}</TBody></Table>
          {b.full_year ? <><h3 className="text-sm font-semibold">Year to date against the annual budget ({b.full_year.budget_period.label})</h3>
            <Table><THead><tr><TH>Line</TH><TH className="text-right">Year to date</TH><TH className="text-right">Annual budget</TH><TH className="text-right">Utilisation</TH><TH className="text-right">Projected year end</TH></tr></THead>
              <TBody>{b.full_year.lines.map((x) => <TR key={x.code}><TD>{x.label}</TD><TD className="text-right"><Amount v={x.ytd_actual} /></TD><TD className="text-right"><Amount v={x.annual_budget} /></TD>
                <TD className="num text-right">{x.utilisation_pct ? `${x.utilisation_pct}%` : "—"}</TD><TD className="text-right"><Amount v={x.projected_year_end} /></TD></TR>)}</TBody></Table>
            <p className="text-xs text-muted-foreground">{b.full_year.method}</p></> :
            <p className="text-xs text-muted-foreground">Import a budget covering the full financial year to see utilisation and the year-end projection.</p>}
          {b.balance_sheet && <><h3 className="text-sm font-semibold">Balance sheet budget</h3><Table><THead><tr><TH>Item</TH><TH className="text-right">Budgeted movement</TH><TH className="text-right">Actual movement</TH></tr></THead>
            <TBody>{b.balance_sheet.map((x) => <TR key={x.label}><TD>{x.label}</TD><TD className="text-right"><Amount v={x.budget_movement} /></TD><TD className="text-right"><Amount v={x.actual_movement} /></TD></TR>)}</TBody></Table></>}
        </>}</CardContent></Card>}
      {view === "commentary" && <CommentaryPanel a={a} />}
      {view === "reports" && <Card><CardContent className="pt-6"><ReportsPanel a={a} /></CardContent></Card>}
    </div>);
}
