import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, Save, Sparkles } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Can, ErrorState, PageHeader } from "@/components/common";
import { useAiHistory, useAiStatus, useRunAiTask } from "@/components/ai/useAi";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { cn, formatDateTime } from "@/lib/utils";
import { FR_AGENT, frPath } from "../../api";
import { Amount, Tabs } from "../../components/common";
import { FR } from "../../types";
import { MoneyLines } from "../components/shared";
import { FA_API, FA_FORECAST, type ForecastDetail, type ProjectedPeriod, type StatementRow } from "../types";

type View = "summary" | "assumptions" | "statements" | "checks";

function Statement({ rows, actual, periods, st, actualLabel }: { rows: StatementRow[]; actual: StatementRow[]; periods: ProjectedPeriod[]; st: "sci" | "sfp"; actualLabel: string }) {
  const act = Object.fromEntries(actual.map((r) => [r.code, r.amount]));
  return (
    <div className="overflow-x-auto"><Table>
      <THead><tr><TH>Line</TH><TH className="text-right">Actual<div className="text-[10px] font-normal normal-case">{actualLabel.replace(/^Actual /, "")}</div></TH>{periods.map((p) => <TH key={p.index} className="text-right">{p.label}<div className="text-[10px] font-normal">projected</div></TH>)}</tr></THead>
      <TBody>{rows.map((ln, i) => ln.kind === "header" ? (
        <tr key={ln.code}><td colSpan={periods.length + 2} className="px-4 pt-3 text-xs font-semibold uppercase text-muted-foreground">{ln.label}</td></tr>) : (
        <TR key={ln.code}><TD className={cn(ln.kind === "total" && "font-semibold")} style={{ paddingLeft: `${1 + ln.level * 0.75}rem` }}>{ln.label}</TD>
          <TD className="text-right"><Amount v={act[ln.code]} strong={ln.kind === "total"} /></TD>
          {periods.map((p) => <TD key={p.index} className="text-right"><Amount v={p[st][i].amount} strong={ln.kind === "total"} /></TD>)}</TR>))}</TBody>
    </Table></div>);
}

function CashFlow({ periods }: { periods: ProjectedPeriod[] }) {
  const rows: [string, string][] = [["net_operating", "Net cash from operating activities"], ["net_investing", "Net cash from investing activities"],
    ["net_financing", "Net cash from financing activities"], ["net_change", "Net change in cash"], ["opening_cash", "Cash at the start"], ["closing_cash_reported", "Cash at the end"]];
  return (
    <div className="overflow-x-auto"><Table><THead><tr><TH>Statement of cash flows</TH>{periods.map((p) => <TH key={p.index} className="text-right">{p.label}</TH>)}</tr></THead>
      <TBody>{rows.map(([k, l]) => <TR key={k}><TD className={k.startsWith("net_change") || k === "closing_cash_reported" ? "font-semibold" : ""}>{l}</TD>
        {periods.map((p) => <TD key={p.index} className="text-right"><Amount v={p.cash_flow[k] as string} /></TD>)}</TR>)}</TBody></Table></div>);
}

function Commentary({ f, available }: { f: ForecastDetail; available: boolean }) {
  const hist = useAiHistory<{ overview: string; scenarios: { scenario: string; summary: string }[]; key_assumptions_to_validate: { statement: string }[]; risks: { statement: string }[] }>(FA_FORECAST, f.id, "forecast_commentary");
  const { run, busy, error, errorTone } = useRunAiTask(FR_AGENT, FA_FORECAST, f.id);
  const a = hist.data?.[0];
  return (
    <Card><CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
      <div><CardTitle>Explanation</CardTitle><CardDescription>AI explanation of what drives the scenarios and which assumptions to validate.</CardDescription></div>
      {available && <Button size="sm" variant="outline" loading={busy === "forecast_commentary"} onClick={() => run("forecast_commentary")}><Sparkles className="size-4" />{a ? "Explain again" : "Explain"}</Button>}</CardHeader>
      <CardContent className="space-y-2 text-sm">
        {error && <Alert tone={errorTone}>{error}</Alert>}
        {!a ? <p className="text-muted-foreground">{available ? "Nothing generated yet." : "AI assistance is not available."}</p> : <>
          <p className="text-xs text-muted-foreground"><Badge tone="info">AI-generated</Badge> {formatDateTime(a.created_at)}. All figures are projections from the saved assumptions.</p>
          {a.warnings.map((w) => <Alert key={w} tone="warning">{w}</Alert>)}
          {a.output && <><p>{a.output.overview}</p>
            <ul className="ml-4 list-disc">{a.output.scenarios.map((s) => <li key={s.scenario}><b>{s.scenario}</b>: {s.summary}</li>)}</ul>
            {a.output.key_assumptions_to_validate.length > 0 && <><h4 className="font-medium">Assumptions to validate</h4><ul className="ml-4 list-disc">{a.output.key_assumptions_to_validate.map((x, i) => <li key={i}>{x.statement}</li>)}</ul></>}
            {a.output.risks.length > 0 && <><h4 className="font-medium">Risks</h4><ul className="ml-4 list-disc">{a.output.risks.map((x, i) => <li key={i}>{x.statement}</li>)}</ul></>}</>}
        </>}
      </CardContent></Card>);
}

export function ForecastDetailPage() {
  const { id } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { status } = useAiStatus();
  const q = useQuery({ queryKey: ["fa", "forecast", id], queryFn: () => api.get<ForecastDetail>(`${FA_API}/forecasts/${id}`) });
  const [view, setView] = useState<View>("summary");
  const [scenario, setScenario] = useState("base");
  const [edits, setEdits] = useState<Record<string, Record<string, string>>>({});   // scenario code ("*" = all) -> code -> value
  const [newScenario, setNewScenario] = useState({ name: "", preset: "base" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const f = q.data;
  const codes = useMemo(() => (f ? f.scenarios.map((s) => s.code) : []), [f]);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const fc = f!;
  const sc = fc.results.scenarios;
  const periods = sc[scenario]?.periods ?? [];
  const labels = sc[codes[0]].periods.map((p) => p.label);
  const series = (key: "closing_cash" | "net_surplus") => labels.map((l, i) => Object.fromEntries([["label", l], ...codes.map((c) => [c, sc[c].periods[i].key[key]])]));
  const byScenario = Object.fromEntries(fc.scenarios.map((s) => [s.code, Object.fromEntries(s.assumptions.map((a) => [a.code, a]))]));
  const dirty = Object.values(edits).some((e) => Object.keys(e).length);
  const save = async (extraScenario = false) => {
    setBusy(true); setError(null);
    try {
      const scenarios: Record<string, unknown>[] = fc.scenarios.map((s) => ({ code: s.code, name: s.name, preset: s.preset, description: s.description,
        adjustments: s.adjustments, overrides: { ...s.overrides, ...(edits[s.code] ?? {}) } }));
      if (extraScenario && newScenario.name.trim()) scenarios.push({ code: `custom_${scenarios.length + 1}`, name: newScenario.name.trim(),
        preset: newScenario.preset, description: "Management-defined scenario", overrides: {} });
      const r = await api.post<ForecastDetail>(`${FA_API}/forecasts/${fc.id}/revise`, {
        base_overrides: { ...fc.results.base_overrides, ...(edits["*"] ?? {}) }, scenarios });
      setEdits({}); setNewScenario({ name: "", preset: "base" });
      await qc.invalidateQueries({ queryKey: ["fa"] });
      navigate(frPath(`/forecasts/${r.id}`));
    } catch (e) { setError(e instanceof ApiError ? e.message : "The new version could not be prepared"); } finally { setBusy(false); }
  };
  const watch = async () => {
    try { await api.put(`${FA_API}/forecast-watch`, { forecast_id: fc.monitored ? null : fc.id }); await qc.invalidateQueries({ queryKey: ["fa"] }); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Could not change the monitored forecast"); }
  };
  const setEdit = (s: string, code: string, v: string) => setEdits((e) => ({ ...e, [s]: { ...(e[s] ?? {}), [code]: v } }));
  return (
    <div className="space-y-6">
      <PageHeader title={`${fc.name} (v${fc.version})`}
        description={`${fc.periods} ${fc.frequency} periods projected from run ${fc.base_run?.number} (${fc.base_run?.period_start} to ${fc.base_run?.period_end}); income and expenses based on the ${fc.basis} period. Projections, not actual results.`}
        actions={<Can perm={FR.ANALYST_MANAGE}><Button variant="outline" onClick={watch}><Eye className="size-4" />{fc.monitored ? "Stop monitoring this forecast" : "Monitor this forecast"}</Button></Can>} />
      {fc.versions.length > 1 && <p className="text-sm">Versions: {fc.versions.map((v) => v.id === fc.id ? <Badge key={v.id} tone="info" className="mr-1">v{v.version}</Badge> :
        <Link key={v.id} className="mr-2 text-primary hover:underline" to={frPath(`/forecasts/${v.id}`)}>v{v.version}</Link>)}</p>}
      {fc.note && <p className="text-sm text-muted-foreground">Note: {fc.note}</p>}
      {fc.limitations.length > 0 && <Alert tone="info" title="Limitations of this forecast"><ul className="ml-4 list-disc">{fc.limitations.map((l) => <li key={l}>{l}</li>)}</ul></Alert>}
      <Tabs label="Forecast views" value={view} onChange={setView} tabs={[["summary", "Scenarios"], ["assumptions", "Assumptions"], ["statements", "Three statements"], ["checks", "Integrity checks"]]} />
      {view === "summary" && <>
        <div className="grid gap-3 md:grid-cols-3">{fc.scenarios.map((s) => { const x = sc[s.code].summary; return (
          <Card key={s.code}><CardHeader><CardTitle className="text-base">{s.name}</CardTitle><CardDescription>{s.description}</CardDescription></CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 text-sm">
              <div><p className="text-xs text-muted-foreground">Projected net surplus</p><Amount v={x.total_net_surplus} strong /></div>
              <div><p className="text-xs text-muted-foreground">Closing cash</p><Amount v={x.closing_cash} strong /></div>
              <div><p className="text-xs text-muted-foreground">Lowest cash ({x.min_cash_period})</p><Amount v={x.min_cash} />{x.cash_shortfall && <Badge tone="danger" className="ml-1">Shortfall</Badge>}</div>
              <div><p className="text-xs text-muted-foreground">Closing liquidity</p><span className="num">{x.closing_liquidity ?? "—"}%</span></div>
              <div><p className="text-xs text-muted-foreground">Gross loans</p><Amount v={x.closing_gross_loans} /></div>
              <div><p className="text-xs text-muted-foreground">Deposits and savings</p><Amount v={x.closing_member_deposits} /></div>
            </CardContent></Card>); })}</div>
        <Card><CardContent className="grid gap-6 pt-6 lg:grid-cols-2">
          <MoneyLines label="Projected closing cash" x="label" data={series("closing_cash")} series={fc.scenarios.map((s) => ({ key: s.code, name: s.name }))} zeroLine />
          <MoneyLines label="Projected net surplus per period" x="label" data={series("net_surplus")} series={fc.scenarios.map((s) => ({ key: s.code, name: s.name }))} zeroLine />
        </CardContent></Card>
        <Commentary f={fc} available={!!status.data?.available} />
      </>}
      {view === "assumptions" && <Card><CardHeader><CardTitle>Assumptions</CardTitle>
        <CardDescription>Base values come from the actual period (the basis says how). Change the first column to apply to every scenario, or a scenario column for that scenario only. Saving prepares a new version; this one stays as it is.</CardDescription></CardHeader>
        <CardContent className="space-y-3"><div className="overflow-x-auto"><Table>
          <THead><tr><TH>Assumption</TH><TH>All scenarios (base)</TH>{fc.scenarios.map((s) => <TH key={s.code}>{s.name}</TH>)}<TH>Basis of the base value</TH></tr></THead>
          <TBody>{fc.base_assumptions.map((a) => (
            <TR key={a.code}><TD><div className="font-medium">{a.label}</div><div className="text-xs text-muted-foreground">{a.unit}</div></TD>
              <TD><Can perm={FR.ANALYST_RUN} fallback={<span className="num">{a.value}</span>}>
                <Input aria-label={`${a.label}, all scenarios`} className="w-28" value={edits["*"]?.[a.code] ?? a.value} onChange={(e) => setEdit("*", a.code, e.target.value)} /></Can></TD>
              {fc.scenarios.map((s) => { const v = byScenario[s.code][a.code]; const changed = v.source === "scenario" || v.source === "user"; return (
                <TD key={s.code}><Can perm={FR.ANALYST_RUN} fallback={<span className="num">{v.value}</span>}>
                  <Input aria-label={`${a.label}, ${s.name}`} className={cn("w-28", changed && "border-info")} value={edits[s.code]?.[a.code] ?? v.value} onChange={(e) => setEdit(s.code, a.code, e.target.value)} /></Can>
                  {changed && <div className="text-[10px] text-info">{v.source === "user" ? "set by a person" : "scenario input"}</div>}</TD>); })}
              <TD className="max-w-sm text-xs text-muted-foreground">{a.basis}</TD></TR>))}</TBody></Table></div>
          <Can perm={FR.ANALYST_RUN}><div className="flex flex-wrap items-end gap-3">
            <Button disabled={!dirty} loading={busy} onClick={() => save(false)}><Save className="size-4" />Save as a new version</Button>
            <Field label="Add a management scenario" htmlFor="fc-new"><Input id="fc-new" maxLength={80} value={newScenario.name} placeholder="For example: Withdrawals rise" onChange={(e) => setNewScenario({ ...newScenario, name: e.target.value })} /></Field>
            <Field label="Starting from" htmlFor="fc-preset"><NativeSelect id="fc-preset" value={newScenario.preset} onChange={(e) => setNewScenario({ ...newScenario, preset: e.target.value })}>
              {Object.entries(fc.presets).map(([k, p]) => <option key={k} value={k}>{p.name}</option>)}</NativeSelect></Field>
            <Button variant="outline" disabled={!newScenario.name.trim() || fc.scenarios.length >= 6} loading={busy} onClick={() => save(true)}>Add scenario</Button>
          </div></Can>
          {error && <Alert tone="danger">{error}</Alert>}
        </CardContent></Card>}
      {view === "statements" && <Card><CardHeader className="flex flex-row flex-wrap items-end justify-between gap-2">
        <div><CardTitle>Integrated three-statement model</CardTitle><CardDescription>The actual base period, then each projected period. Net surplus closes into retained earnings; depreciation and impairment are added back in the cash flow; cash is the result of the postings.</CardDescription></div>
        <Field label="Scenario" htmlFor="fc-sc"><NativeSelect id="fc-sc" value={scenario} onChange={(e) => setScenario(e.target.value)}>{fc.scenarios.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}</NativeSelect></Field></CardHeader>
        <CardContent className="space-y-6">
          <section aria-label="Statement of comprehensive income"><h3 className="mb-2 text-sm font-semibold">Statement of comprehensive income</h3><Statement rows={periods[0].sci} actual={fc.results.actual.sci} periods={periods} st="sci" actualLabel={fc.results.actual.label} /></section>
          <section aria-label="Statement of financial position"><h3 className="mb-2 text-sm font-semibold">Statement of financial position</h3><Statement rows={periods[0].sfp} actual={fc.results.actual.sfp} periods={periods} st="sfp" actualLabel={fc.results.actual.label} /></section>
          <section aria-label="Statement of cash flows"><h3 className="mb-2 text-sm font-semibold">Statement of cash flows</h3><CashFlow periods={periods} /></section>
        </CardContent></Card>}
      {view === "checks" && <Card><CardHeader><CardTitle>Integrity checks</CardTitle><CardDescription>Every projected period is prepared by the reporting engine, which checks these.</CardDescription></CardHeader>
        <CardContent><Table><THead><tr><TH>Scenario</TH><TH>Period</TH><TH>Trial balance</TH><TH>Financial position</TH><TH>Cash flow reconciles</TH><TH>Cash agrees</TH></tr></THead>
          <TBody>{fc.scenarios.flatMap((s) => sc[s.code].periods.map((p) => (
            <TR key={`${s.code}-${p.index}`}><TD>{s.name}</TD><TD>{p.label}</TD>
              {[p.checks.tb_balanced, p.checks.sfp_balanced, p.checks.cash_flow_reconciled, p.checks.cash_matches_balance_sheet].map((ok, i) =>
                <TD key={i}>{ok ? <Badge tone="success">Yes</Badge> : <Badge tone="danger">No</Badge>}</TD>)}</TR>)))}</TBody></Table></CardContent></Card>}
    </div>);
}
