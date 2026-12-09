import { useQuery } from "@tanstack/react-query";
import { BarChart3, Calculator, FileText, Gauge, HeartPulse, Layers, Scale, ShieldAlert, Sparkles, Wallet } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Can, ErrorState, PageHeader } from "@/components/common";
import { Alert, Button, Card, CardContent, CardHeader, CardTitle, Field, Label, NativeSelect, Spinner, Textarea } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, formatDateTime } from "@/lib/utils";
import { FA_API, faPath } from "../api";
import { ConnectionChip, RunStatus } from "../components/shared";
import { FA, type Overview, type Parameters, type RunDetail, type RunSummary } from "../types";

const QUICK_ICONS: Record<string, typeof BarChart3> = {
  performance: BarChart3, budget: Scale, cash_flow: Wallet, three_statement: Layers, health: HeartPulse, risk: ShieldAlert,
  management_report: FileText,
};
const QUICK_SHORT: Record<string, string> = {
  performance: "Performance analysis", budget: "Budget vs actual", cash_flow: "Cash flow forecast", three_statement: "Three-statement model",
  health: "SACCO financial health", risk: "Financial risks", management_report: "Management report",
};
const SCENARIOS = ["base", "optimistic", "pessimistic"];

export function WorkspacePage() {
  const nav = useNavigate();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["fa-overview"], queryFn: () => api.get<Overview>(`${FA_API}/status`) });
  const recent = useQuery({ queryKey: ["fa-runs", "recent"], queryFn: () => api.get<{ items: RunSummary[] }>(`${FA_API}/runs?limit=6`) });
  const [request, setRequest] = useState("");
  const [quick, setQuick] = useState<string | null>(null);
  const [rule, setRule] = useState("latest");
  const [datasetId, setDatasetId] = useState("");
  const [horizon, setHorizon] = useState("12");
  const [frequency, setFrequency] = useState("monthly");
  const [scenarios, setScenarios] = useState<string[]>(SCENARIOS);
  const [uploads, setUploads] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const o = q.data!;
  const c = o.connection;
  const latest = o.data.actuals[0];
  const forecasting = quick === "cash_flow" || quick === "three_statement" || /forecast|model|projection|scenario/i.test(request);

  async function run() {
    setError(null);
    setBusy(true);
    const parameters: Parameters = { period_rule: rule === "dataset" ? "dataset" : rule };
    if (rule === "dataset") parameters.dataset_id = datasetId;
    if (forecasting) Object.assign(parameters, { horizon_months: Number(horizon), frequency, scenarios });
    if (uploads.length) parameters.upload_ids = uploads;
    try {
      const r = await api.post<RunDetail>(`${FA_API}/runs`, { request, quick_action: quick, parameters });
      nav(faPath(`/runs/${r.id}`));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The analysis could not be started.");
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader title="Financial Analyst" description="Ask for analysis, forecasts, models and reports. Claude works from your imported accounting data and uploaded files; every result is checked and kept in the history."
        actions={<ConnectionChip c={c} />} />
      {!c.available && <Alert tone="warning" title="Claude is not available">{c.reason}{can(FA.CONFIGURE) && <> <Link className="underline" to={faPath("/settings")}>Open settings</Link></>}</Alert>}
      {o.content_problem && <Alert tone="danger" title="Instructions or skills could not be loaded">{o.content_problem}</Alert>}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="overflow-hidden">
          <div className="border-b border-border bg-gradient-to-br from-accent/60 to-card px-5 py-4">
            <h2 className="flex items-center gap-2 text-base font-semibold"><Sparkles className="size-4 text-primary" aria-hidden />What would you like to know?</h2>
            <p className="text-sm text-muted-foreground">Describe the analysis in your own words, or start from a quick action.</p>
          </div>
          <CardContent className="space-y-5">
            <div>
              <Label htmlFor="fa-request" className="sr-only">Request</Label>
              <Textarea id="fa-request" rows={4} value={request} maxLength={4000} onChange={(e) => setRequest(e.target.value)}
                placeholder="For example: Analyse November's performance against budget and explain the main variances. Or: Forecast cash for the next 12 months with a pessimistic scenario where repayments fall by 10%." />
            </div>
            <div>
              <p className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Quick actions</p>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {o.quick_actions.map((a) => {
                  const Icon = QUICK_ICONS[a.code] ?? Gauge;
                  const on = quick === a.code;
                  return (
                    <button key={a.code} type="button" aria-pressed={on} onClick={() => setQuick(on ? null : a.code)}
                      className={cn("flex items-start gap-2 rounded-md border px-3 py-2.5 text-left text-sm transition-colors",
                        on ? "border-primary bg-accent text-foreground ring-1 ring-primary" : "border-border hover:border-primary/40 hover:bg-muted/50")}>
                      <Icon className={cn("mt-0.5 size-4 shrink-0", on ? "text-primary" : "text-muted-foreground")} aria-hidden />
                      <span><span className="block font-medium">{QUICK_SHORT[a.code] ?? a.label}</span>
                        <span className="block text-xs text-muted-foreground">{a.label}</span></span>
                    </button>);
                })}
              </div>
            </div>
            <details className="rounded-md border border-border px-4 py-3">
              <summary className="cursor-pointer text-sm font-medium">Options <span className="font-normal text-muted-foreground">(period, forecast, files)</span></summary>
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                <Field label="Period" htmlFor="fa-rule">
                  <NativeSelect id="fa-rule" value={rule} onChange={(e) => setRule(e.target.value)}>
                    {o.period_rules.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}
                  </NativeSelect>
                </Field>
                {rule === "dataset" && (
                  <Field label="Dataset" htmlFor="fa-ds">
                    <NativeSelect id="fa-ds" value={datasetId} onChange={(e) => setDatasetId(e.target.value)}>
                      <option value="">Choose…</option>
                      {o.data.actuals.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
                    </NativeSelect>
                  </Field>)}
                {forecasting && <>
                  <Field label="Forecast horizon" htmlFor="fa-h">
                    <NativeSelect id="fa-h" value={horizon} onChange={(e) => setHorizon(e.target.value)}>
                      {["3", "6", "12", "24", "36"].map((h) => <option key={h} value={h}>{h} months</option>)}
                    </NativeSelect>
                  </Field>
                  <Field label="Model frequency" htmlFor="fa-f">
                    <NativeSelect id="fa-f" value={frequency} onChange={(e) => setFrequency(e.target.value)}>
                      <option value="monthly">Monthly</option><option value="quarterly">Quarterly</option><option value="annual">Annual</option>
                    </NativeSelect>
                  </Field>
                  <fieldset className="sm:col-span-2"><legend className="mb-1 text-sm font-medium">Scenarios</legend>
                    <div className="flex flex-wrap gap-4">{SCENARIOS.map((s) => (
                      <label key={s} className="flex items-center gap-2 text-sm capitalize">
                        <input type="checkbox" checked={scenarios.includes(s)} disabled={s === "base"}
                          onChange={(e) => setScenarios(e.target.checked ? [...scenarios, s] : scenarios.filter((x) => x !== s))} />{s}</label>))}
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">Describe custom scenarios in the request (for example "loan growth of 2% a month").</p>
                  </fieldset></>}
                {o.data.uploads.length > 0 && (
                  <fieldset className="sm:col-span-2"><legend className="mb-1 text-sm font-medium">Uploaded files to include</legend>
                    <div className="grid gap-1 sm:grid-cols-2">{o.data.uploads.map((u) => (
                      <label key={u.id} className="flex items-center gap-2 text-sm">
                        <input type="checkbox" checked={uploads.includes(u.id)} onChange={(e) => setUploads(e.target.checked ? [...uploads, u.id] : uploads.filter((x) => x !== u.id))} />
                        <span className="truncate">{u.file_name}</span><span className="text-xs text-muted-foreground">{u.rows} rows</span></label>))}
                    </div>
                  </fieldset>)}
              </div>
            </details>
            {error && <Alert tone="danger">{error}</Alert>}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-muted-foreground">Claude reads the data through read-only tools. It cannot change records, post journals or approve anything.</p>
              <Can perm={FA.RUN}>
                <Button onClick={run} disabled={busy || !c.available || (!request.trim() && !quick) || (rule === "dataset" && !datasetId)}>
                  <Sparkles className="size-4" aria-hidden />{busy ? "Starting…" : "Run analysis"}</Button>
              </Can>
            </div>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader><CardTitle className="text-sm">Data available</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-sm">
              {latest ? <p><span className="text-muted-foreground">Latest period</span><br /><span className="font-medium">{latest.label}</span></p>
                : <p className="text-muted-foreground">No trial balance imported yet. Import one in Financial Reporting, or upload a file.</p>}
              <ul className="space-y-1 text-muted-foreground">
                <li>{o.data.actuals.length} actual period(s) · {o.data.budgets.length} budget(s)</li>
                <li>{o.data.chart_of_accounts} accounts in the chart</li>
                <li>{o.data.loan_portfolios.length} loan portfolio(s) · {o.data.asset_registers.length} asset register(s)</li>
                <li>{o.data.uploads.length} uploaded file(s)</li>
              </ul>
              <Link to={faPath("/data")} className="inline-block text-sm text-primary hover:underline">Manage data</Link>
            </CardContent>
          </Card>
          {o.last_analysis && (
            <Card>
              <CardHeader><CardTitle className="text-sm">Last analysis</CardTitle></CardHeader>
              <CardContent className="space-y-1 text-sm">
                <Link to={faPath(`/runs/${o.last_analysis.id}`)} className="font-medium hover:underline">#{o.last_analysis.run_number} {o.last_analysis.title}</Link>
                <p className="flex items-center gap-2 text-xs text-muted-foreground"><RunStatus s={o.last_analysis.status} />{formatDateTime(o.last_analysis.finished_at)}</p>
              </CardContent>
            </Card>)}
          <Card>
            <CardHeader><CardTitle className="text-sm">Skills</CardTitle></CardHeader>
            <CardContent><ul className="space-y-1.5 text-sm">{o.skills.map((s) => <li key={s.name} title={s.description}><Calculator className="mr-1.5 inline size-3.5 text-muted-foreground" aria-hidden />{s.title}</li>)}</ul></CardContent>
          </Card>
        </div>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between"><CardTitle className="text-sm">Recent analyses</CardTitle>
          <Link to={faPath("/history")} className="text-sm text-primary hover:underline">History</Link></CardHeader>
        <CardContent className="p-0">
          {!recent.data?.items.length ? <p className="px-5 py-6 text-sm text-muted-foreground">No analyses yet.</p> : (
            <ul className="divide-y divide-border">{recent.data.items.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
                <span className="num w-10 text-muted-foreground">#{r.run_number}</span>
                <Link to={faPath(`/runs/${r.id}`)} className="min-w-0 flex-1 truncate font-medium hover:underline">{r.title}</Link>
                <span className="text-xs text-muted-foreground">{r.period}</span>
                <RunStatus s={r.status} />
                <span className="w-36 text-right text-xs text-muted-foreground">{formatDateTime(r.created_at)}</span>
              </li>))}</ul>)}
        </CardContent>
      </Card>
    </div>);
}
