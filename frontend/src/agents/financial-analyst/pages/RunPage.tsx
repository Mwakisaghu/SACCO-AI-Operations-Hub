import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Download, FileSpreadsheet, FileText, GitCompare, Lightbulb, RefreshCw } from "lucide-react";
import { Fragment, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Can, ErrorState } from "@/components/common";
import { Alert, Badge, Button, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { cn, formatDateTime } from "@/lib/utils";
import { FA_API, faPath } from "../api";
import { ModelWorkspace } from "../components/ModelWorkspace";
import { BasisBadge, DataTable, Fig, Paragraphs, ResultChartView, RunStatus, Section, StageTimeline, Tabs, isActive } from "../components/shared";
import { FA, type AnalysisResult, type CashForecast, type Report, type RunDetail } from "../types";

const SEV = { high: "danger", medium: "warning", low: "neutral" } as const;

export function RunPage() {
  const { id } = useParams();
  const q = useQuery({
    queryKey: ["fa-run", id], queryFn: () => api.get<RunDetail>(`${FA_API}/runs/${id}`),
    refetchInterval: (query) => (isActive(query.state.data?.status) ? 1500 : false),
  });
  const [tab, setTab] = useState<"results" | "model" | "audit">("results");
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const run = q.data!;
  const r = run.result;
  const tabs: ["results" | "model" | "audit", string][] = [["results", "Results"]];
  if (r?.model?.periods?.length) tabs.push(["model", "Three-statement model"]);
  tabs.push(["audit", "Checks and audit"]);

  return (
    <div className="space-y-5">
      <Link to={faPath("/workspace")} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />Workspace</Link>
      <header className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Analysis #{run.run_number} · {run.trigger}{run.period ? ` · ${run.period}` : ""}</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{run.title}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <RunStatus s={run.status} />{run.skills.join(" · ")}
            {run.revised && <Badge tone="info">revised after checks</Badge>}
          </p>
        </div>
        {!isActive(run.status) && <RunActions run={run} />}
      </header>

      {isActive(run.status) && (
        <div className="grid gap-5 lg:grid-cols-[360px_minmax(0,1fr)]">
          <Section title="Progress"><StageTimeline stages={run.stages} /></Section>
          <Section title="Your request"><p className="whitespace-pre-wrap text-sm">{run.request}</p>
            <p className="mt-4 text-xs text-muted-foreground">You can leave this page: the analysis carries on and appears in the history.</p></Section>
        </div>)}
      {run.status === "failed" && <Alert tone="danger" title="The analysis did not complete">{run.message}</Alert>}
      {run.status === "skipped" && <Alert tone="info" title="Skipped">{run.message}</Alert>}
      {run.status === "completed_with_issues" && <Alert tone="warning" title="Some integrity checks failed">{run.message} See Checks and audit.</Alert>}

      {r && <>
        <Tabs value={tab} onChange={setTab} tabs={tabs} label="Analysis views" />
        {tab === "results" && <Results r={r} />}
        {tab === "model" && r.model && <ModelWorkspace run={run} model={r.model} />}
        {tab === "audit" && <Audit run={run} />}
      </>}
      {!r && !isActive(run.status) && <Audit run={run} />}
    </div>);
}

function RunActions({ run }: { run: RunDetail }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const reports = useQuery({ queryKey: ["fa-reports", run.id], queryFn: () => api.get<Report[]>(`${FA_API}/runs/${run.id}/reports`) });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const done = run.status === "completed" || run.status === "completed_with_issues";

  async function exportAs(kind: "xlsx" | "pdf") {
    setBusy(kind); setError(null);
    try {
      const rep = await api.post<Report>(`${FA_API}/runs/${run.id}/reports`, { kind });
      await api.download(`${FA_API}/reports/${rep.id}/download`, rep.file_name);
      qc.invalidateQueries({ queryKey: ["fa-reports", run.id] });
    } catch (e) { setError(e instanceof ApiError ? e.message : "Export failed"); }
    setBusy(null);
  }
  async function rerun() {
    setBusy("rerun"); setError(null);
    try { const r = await api.post<RunDetail>(`${FA_API}/runs/${run.id}/rerun`, {}); nav(faPath(`/runs/${r.id}`)); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Could not start the analysis"); setBusy(null); }
  }
  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap gap-2">
        {done && <Can perm={FA.REPORT}>
          <Button variant="outline" size="sm" onClick={() => exportAs("xlsx")} disabled={!!busy}><FileSpreadsheet className="size-4" />{busy === "xlsx" ? "Preparing…" : "Excel"}</Button>
          <Button variant="outline" size="sm" onClick={() => exportAs("pdf")} disabled={!!busy}><FileText className="size-4" />{busy === "pdf" ? "Preparing…" : "PDF"}</Button>
        </Can>}
        <Can perm={FA.RUN}><Button variant="outline" size="sm" onClick={rerun} disabled={!!busy}><RefreshCw className="size-4" />Run again</Button></Can>
        <Button variant="outline" size="sm" asChild><Link to={faPath(`/history?compare=${run.id}`)}><GitCompare className="size-4" />Compare</Link></Button>
      </div>
      {error && <p className="text-xs text-destructive">{error}</p>}
      {!!reports.data?.length && <p className="text-xs text-muted-foreground">{reports.data.length} report(s) generated · latest {formatDateTime(reports.data[0].created_at)}</p>}
    </div>);
}

function Results({ r }: { r: AnalysisResult }) {
  return (
    <div className="space-y-5">
      <Section title="Executive summary"><Paragraphs text={r.executive_summary} /></Section>
      {r.key_metrics.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {r.key_metrics.map((m) => (
            <div key={m.name} className="rounded-lg border border-border bg-card p-4" title={m.formula ?? m.note ?? undefined}>
              <div className="flex items-start justify-between gap-2"><p className="text-xs text-muted-foreground">{m.name}</p><BasisBadge basis={m.basis} /></div>
              <p className="mt-1 text-xl font-semibold"><Fig v={m.value} unit={m.unit} /></p>
              {m.comparative != null && <p className="mt-0.5 text-xs text-muted-foreground">{m.comparative_label ?? "Comparative"}: <Fig v={m.comparative} unit={m.unit} /></p>}
              {m.note && <p className="mt-1 text-xs text-muted-foreground">{m.note}</p>}
            </div>))}
        </div>)}
      {r.sections.map((s) => (
        <Section key={s.key + s.title} title={s.title}>
          <div className="space-y-5"><Paragraphs text={s.narrative} />
            {s.charts.map((c, i) => <ResultChartView key={i} c={c} />)}
            {s.tables.map((t, i) => <DataTable key={i} t={t} />)}</div>
        </Section>))}
      {r.ratios.length > 0 && (
        <Section title="Financial ratios">
          <div className="overflow-x-auto"><Table>
            <THead><TR><TH>Ratio</TH><TH className="text-right">Value</TH><TH className="text-right">Comparative</TH><TH>Formula</TH><TH>Benchmark</TH><TH>Assessment</TH></TR></THead>
            <TBody>{r.ratios.map((x) => (
              <TR key={x.name}><TD className="font-medium">{x.name}{x.annualised && <span className="ml-1 text-xs text-muted-foreground">(annualised)</span>}</TD>
                <TD className="text-right">{x.available ? <Fig v={x.value} unit={x.unit} strong /> : <span className="text-xs text-muted-foreground">not assessable</span>}</TD>
                <TD className="text-right"><Fig v={x.comparative} unit={x.unit} /></TD>
                <TD className="text-xs text-muted-foreground">{x.formula}{x.numerator != null && <> · <Fig v={x.numerator} /> ÷ <Fig v={x.denominator} /></>}</TD>
                <TD className="text-xs">{x.benchmark}</TD><TD className="text-xs">{x.assessment}</TD></TR>))}</TBody>
          </Table></div>
        </Section>)}
      {r.budget_variances.length > 0 && (
        <Section title="Budget vs actual">
          <div className="overflow-x-auto"><Table>
            <THead><TR><TH>Line</TH><TH className="text-right">Actual</TH><TH className="text-right">Budget</TH><TH className="text-right">Variance</TH><TH className="text-right">%</TH><TH>Explanation</TH></TR></THead>
            <TBody>{r.budget_variances.map((v) => (
              <TR key={v.line}><TD className="font-medium">{v.line}</TD><TD className="text-right"><Fig v={v.actual} /></TD><TD className="text-right"><Fig v={v.budget} /></TD>
                <TD className={cn("text-right", v.favourable === false && "text-destructive", v.favourable && "text-success")}><Fig v={v.variance} /></TD>
                <TD className="text-right"><Fig v={v.variance_pct} unit="%" /></TD><TD className="max-w-md text-xs">{v.explanation}</TD></TR>))}</TBody>
          </Table></div>
          <p className="mt-2 text-xs text-muted-foreground">Green: favourable; red: unfavourable.</p>
        </Section>)}
      {r.cash_forecast && r.cash_forecast.scenarios.length > 0 && <CashForecastView cf={r.cash_forecast} />}
      {r.risks.length > 0 && (
        <Section title="Risks and opportunities">
          <ul className="space-y-3">{r.risks.map((x) => (
            <li key={x.title} className="rounded-md border border-border p-3">
              <p className="flex flex-wrap items-center gap-2 text-sm font-medium"><Badge tone={x.kind === "opportunity" ? "success" : SEV[x.severity]}>{x.kind === "opportunity" ? "opportunity" : x.severity}</Badge>{x.title}{x.area && <span className="text-xs font-normal text-muted-foreground">{x.area}</span>}</p>
              <p className="mt-1 text-sm">{x.description}</p>
              {x.evidence.length > 0 && <ul className="mt-1 list-disc pl-5 text-xs text-muted-foreground">{x.evidence.map((e) => <li key={e}>{e}</li>)}</ul>}
              {x.mitigation && <p className="mt-1 text-xs"><span className="font-medium">Mitigation:</span> {x.mitigation}</p>}
            </li>))}</ul>
        </Section>)}
      {r.recommendations.length > 0 && (
        <Section title="Recommendations">
          <ol className="grid gap-3 lg:grid-cols-2">{r.recommendations.map((x, i) => (
            <li key={x.title} className="rounded-md border border-border p-4">
              <p className="flex items-start gap-2 text-sm font-semibold"><Lightbulb className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />{i + 1}. {x.title}<Badge tone={SEV[x.priority]} className="ml-auto">{x.priority}</Badge></p>
              <dl className="mt-2 grid grid-cols-[110px_1fr] gap-x-3 gap-y-1 text-xs">
                {(["observation", "evidence", "implication", "action", "uncertainty"] as const).map((k) => x[k] ? <Fragment key={k}><dt className="capitalize text-muted-foreground">{k}</dt><dd>{x[k]}</dd></Fragment> : null)}
              </dl>
            </li>))}</ol>
        </Section>)}
      {(r.limitations.length > 0 || r.hypotheses.length > 0) && (
        <div className="grid gap-5 lg:grid-cols-2">
          {r.limitations.length > 0 && <Section title="Data limitations"><ul className="list-disc space-y-1 pl-5 text-sm">{r.limitations.map((x) => <li key={x}>{x}</li>)}</ul></Section>}
          {r.hypotheses.length > 0 && <Section title="Hypotheses (interpretation, not facts)"><ul className="list-disc space-y-1 pl-5 text-sm">{r.hypotheses.map((x) => <li key={x}>{x}</li>)}</ul></Section>}
        </div>)}
      <p className="text-xs text-muted-foreground">Prepared by AI (Claude) from your organisation's data and checked automatically. Review before relying on it.</p>
    </div>);
}

function CashForecastView({ cf }: { cf: CashForecast }) {
  const [sc, setSc] = useState(cf.scenarios[0].scenario);
  const labels = cf.scenarios[0].periods.map((p) => p.label);
  const chart = { title: "Projected closing cash by scenario", type: "line" as const, unit: "KES", x: labels,
    series: cf.scenarios.map((s) => ({ name: s.scenario, values: s.periods.map((p) => p.closing) })) };
  const current = cf.scenarios.find((s) => s.scenario === sc) ?? cf.scenarios[0];
  return (
    <Section title={`Cash flow forecast${cf.horizon_months ? ` (${cf.horizon_months} months)` : ""}`}>
      <div className="space-y-4">
        <ResultChartView c={chart} height={240} />
        {cf.shortfalls.map((s, i) => <Alert key={i} tone="warning" title={`Potential shortfall: ${s.period} (${s.scenario})`}><Fig v={s.amount} /> · {s.description}</Alert>)}
        {cf.scenarios.length > 1 && <Tabs small value={sc} onChange={setSc} tabs={cf.scenarios.map((s) => [s.scenario, s.scenario])} label="Scenario" />}
        <div className="overflow-x-auto"><Table>
          <THead><TR><TH>Period</TH><TH className="text-right">Opening</TH><TH className="text-right">Inflows</TH><TH className="text-right">Outflows</TH><TH className="text-right">Closing</TH></TR></THead>
          <TBody>{current.periods.map((p) => (
            <TR key={p.label}><TD>{p.label} {p.kind === "actual" && <Badge>actual</Badge>}</TD><TD className="text-right"><Fig v={p.opening} /></TD>
              <TD className="text-right"><Fig v={p.inflows} /></TD><TD className="text-right"><Fig v={p.outflows} /></TD>
              <TD className={cn("text-right", (p.closing ?? 0) < 0 && "text-destructive")}><Fig v={p.closing} strong /></TD></TR>))}</TBody>
        </Table></div>
      </div>
    </Section>);
}

function Audit({ run }: { run: RunDetail }) {
  const du = run.data_used || {};
  const used: [string, string | undefined][] = [
    ["Current period", du.current?.label], ["Comparative", du.comparative?.label], ["Budget", du.budget?.label], ["Annual budget", du.annual_budget?.label],
    ["History", du.history?.length ? `${du.history.length} period(s)` : undefined], ["Loan portfolio", du.loan_portfolio?.label],
    ["Fixed assets", du.fixed_assets?.label], ["Uploaded files", du.uploads?.map((u) => u.file_name).join(", ") || undefined]];
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Section title={`Integrity checks (${run.checks.length})`} className="lg:col-span-2">
        {!run.checks.length ? <p className="text-sm text-success">{run.result ? "All arithmetic, statement-link, traceability and completeness checks passed." : "No result to check."}</p> : (
          <Table><THead><TR><TH>Severity</TH><TH>Where</TH><TH>Finding</TH></TR></THead>
            <TBody>{run.checks.map((c, i) => <TR key={i}><TD><Badge tone={c.severity === "error" ? "danger" : "warning"}>{c.severity}</Badge></TD><TD className="text-xs">{c.where}</TD><TD className="text-sm">{c.message}</TD></TR>)}</TBody></Table>)}
      </Section>
      <Section title="Request">
        <p className="whitespace-pre-wrap text-sm">{run.request}</p>
        <dl className="mt-3 grid grid-cols-[130px_1fr] gap-y-1 text-xs">
          <dt className="text-muted-foreground">Requested by</dt><dd>{run.created_by ?? "—"}</dd>
          <dt className="text-muted-foreground">Started</dt><dd>{formatDateTime(run.started_at)}</dd>
          <dt className="text-muted-foreground">Finished</dt><dd>{formatDateTime(run.finished_at)}</dd>
          <dt className="text-muted-foreground">Model</dt><dd>{run.model ?? "—"}</dd>
          <dt className="text-muted-foreground">Tokens</dt><dd className="num">{(run.input_tokens ?? 0).toLocaleString()} in · {(run.output_tokens ?? 0).toLocaleString()} out</dd>
          {run.error && <><dt className="text-muted-foreground">Error</dt><dd className="text-destructive">{run.error}</dd></>}
        </dl>
      </Section>
      <Section title="Data used">
        <dl className="grid grid-cols-[130px_1fr] gap-y-1 text-sm">{used.filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt className="text-muted-foreground">{k}</dt><dd>{v}</dd></Fragment>)}</dl>
        {run.data_fingerprint && <p className="mt-3 break-all text-xs text-muted-foreground">Data fingerprint {run.data_fingerprint}</p>}
      </Section>
      <Section title="Instructions and skills">
        <ul className="space-y-1 text-sm">{run.skills_used.map((s) => <li key={s.name}>{s.title} <Badge tone={s.source === "organisation" ? "info" : "neutral"}>{s.source === "organisation" ? `your version ${s.version}` : "built-in"}</Badge> <span className="break-all text-xs text-muted-foreground">sha256 {s.sha256.slice(0, 16)}…</span></li>)}</ul>
        {run.instructions_sha256 && <p className="mt-2 text-xs text-muted-foreground">Global instructions: {du.instructions?.source === "organisation" ? `your version ${du.instructions.version}` : "built-in"} · sha256 {run.instructions_sha256.slice(0, 16)}…</p>}
      </Section>
      <Section title={`Data look-ups by Claude (${run.tool_calls.length})`}>
        {!run.tool_calls.length ? <p className="text-sm text-muted-foreground">None: the facts supplied were sufficient.</p> : (
          <ul className="space-y-1 text-xs">{run.tool_calls.map((t, i) => (
            <li key={i} className="flex gap-2"><Download className="mt-0.5 size-3 shrink-0 text-muted-foreground" /><span className="font-medium">{t.name}</span>
              <span className="truncate text-muted-foreground">{JSON.stringify(t.input)}</span>{!t.ok && <span className="text-destructive">{t.error}</span>}</li>))}</ul>)}
      </Section>
    </div>);
}
