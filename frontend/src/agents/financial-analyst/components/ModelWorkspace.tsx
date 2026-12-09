import { CheckCircle2, RefreshCw, XCircle } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Can } from "@/components/common";
import { Alert, Badge, Button, Input, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { FA_API, faPath } from "../api";
import { FA, type Check, type Line, type ModelData, type Num, type RunDetail } from "../types";
import { Fig, ResultChartView, Section, Tabs } from "./shared";

type Tab = "assumptions" | "income" | "position" | "cash" | "schedules" | "scenarios" | "checks";
const TABS: [Tab, string][] = [["assumptions", "Assumptions"], ["income", "Income Statement"], ["position", "Financial Position"],
  ["cash", "Cash Flow"], ["schedules", "Supporting Schedules"], ["scenarios", "Scenarios"], ["checks", "Model Checks"]];
const MODEL_CODES = new Set(["balance_sheet", "cash_flow_identity", "cash_flow_total", "cash_continuity", "cash_link", "retained_earnings",
  "model_total", "model_shape", "balancing_figure"]);

type Row = { label: string; values: Num[]; kind?: "header" | "line" | "total" | "grand" };
const lines = (ls: Line[]): Row[] => ls.map((l) => ({ label: l.label, values: l.values, kind: l.kind }));

function Statement({ model, rows, title }: { model: ModelData; rows: Row[]; title: string }) {
  return (
    <div className="overflow-x-auto rounded-md border border-border">
      <Table aria-label={title}>
        <THead><TR><TH className="sticky left-0 z-10 min-w-56 bg-muted">{model.currency}</TH>
          {model.periods.map((p) => <TH key={p.label} className="whitespace-nowrap text-right">{p.label}<span className={cn("ml-1 text-[10px] font-normal", p.kind === "actual" ? "text-foreground" : "text-muted-foreground")}>{p.kind === "actual" ? "A" : "P"}</span></TH>)}</TR></THead>
        <TBody>{rows.map((r, i) => (
          <TR key={i} className={cn(r.kind === "grand" && "bg-muted/50")}>
            <TD className={cn("sticky left-0 bg-card py-1.5", r.kind === "line" ? "pl-7" : "font-semibold", r.kind === "grand" && "bg-muted")}>{r.label}</TD>
            {model.periods.map((_, j) => <TD key={j} className={cn("py-1.5 text-right", r.kind !== "line" && "font-semibold", r.kind === "grand" && "border-t-2 border-border")}>{r.kind === "header" ? null : <Fig v={r.values[j]} />}</TD>)}
          </TR>))}</TBody>
      </Table>
    </div>);
}

/** Period-by-period link tests, recomputed in the browser from the figures shown (the server checks the same). */
function linkTests(m: ModelData) {
  const n = m.periods.length;
  const fp = m.financial_position, cf = m.cash_flow;
  const ok = (a: Num | undefined, b: Num | undefined) => a != null && b != null && Math.abs(a - b) <= 1;
  const rows: { test: string; results: (boolean | null)[] }[] = [
    { test: "Assets = liabilities + equity", results: Array.from({ length: n }, (_, t) => fp.total_assets[t] == null ? null : ok(fp.total_assets[t], (fp.total_liabilities[t] ?? 0) + (fp.total_equity[t] ?? 0))) },
    { test: "Closing cash = balance sheet cash", results: Array.from({ length: n }, (_, t) => cf.closing_cash[t] == null || m.links.cash_balance_sheet[t] == null ? null : ok(cf.closing_cash[t], m.links.cash_balance_sheet[t])) },
    { test: "Opening + net change = closing cash", results: Array.from({ length: n }, (_, t) => cf.opening_cash[t] == null ? null : ok((cf.opening_cash[t] ?? 0) + (cf.net_change[t] ?? 0), cf.closing_cash[t])) },
    { test: "Opening cash = previous closing", results: Array.from({ length: n }, (_, t) => t === 0 || cf.opening_cash[t] == null ? null : ok(cf.opening_cash[t], cf.closing_cash[t - 1])) },
  ];
  return rows;
}

export function ModelWorkspace({ run, model }: { run: RunDetail; model: ModelData }) {
  const [tab, setTab] = useState<Tab>("income");
  const fp = model.financial_position, cf = model.cash_flow;
  const checks = run.checks.filter((c) => MODEL_CODES.has(c.code) || c.where.includes("model"));
  const position: Row[] = useMemo(() => [
    { label: "Assets", values: [], kind: "header" }, ...lines(fp.assets), { label: "Total assets", values: fp.total_assets, kind: "grand" },
    { label: "Liabilities", values: [], kind: "header" }, ...lines(fp.liabilities), { label: "Total liabilities", values: fp.total_liabilities, kind: "grand" },
    { label: "Equity", values: [], kind: "header" }, ...lines(fp.equity), { label: "Total equity", values: fp.total_equity, kind: "grand" },
    { label: "Total liabilities and equity", values: fp.total_assets.map((_, t) => (fp.total_liabilities[t] ?? 0) + (fp.total_equity[t] ?? 0)), kind: "grand" },
  ], [fp]);
  const cash: Row[] = useMemo(() => [
    { label: "Operating activities", values: [], kind: "header" }, ...lines(cf.operating), { label: "Net cash from operating activities", values: cf.net_operating, kind: "grand" },
    { label: "Investing activities", values: [], kind: "header" }, ...lines(cf.investing), { label: "Net cash from investing activities", values: cf.net_investing, kind: "grand" },
    { label: "Financing activities", values: [], kind: "header" }, ...lines(cf.financing), { label: "Net cash from financing activities", values: cf.net_financing, kind: "grand" },
    { label: "Net change in cash", values: cf.net_change, kind: "grand" }, { label: "Opening cash", values: cf.opening_cash, kind: "total" },
    { label: "Closing cash", values: cf.closing_cash, kind: "grand" },
  ], [cf]);
  const tests = linkTests(model);
  const allPass = tests.every((r) => r.results.every((x) => x !== false)) && !checks.some((c) => c.severity === "error");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <Badge tone={allPass ? "success" : "warning"}>{allPass ? "Model balances and links" : "Model checks need attention"}</Badge>
        <span className="capitalize">{model.frequency}</span> · {model.periods.length} periods · A = actual, P = projected
      </div>
      <Tabs value={tab} onChange={setTab} tabs={TABS} label="Three-statement model" />
      {tab === "assumptions" && <AssumptionsEditor run={run} />}
      {tab === "income" && <Statement model={model} title="Statement of comprehensive income" rows={lines(model.income_statement).map((r) => ({ ...r, kind: r.kind === "total" ? "grand" : "line" }))} />}
      {tab === "position" && <Statement model={model} title="Statement of financial position" rows={position} />}
      {tab === "cash" && <div className="space-y-4">
        <ResultChartView c={{ title: "Closing cash", type: "line", unit: "KES", x: model.periods.map((p) => p.label), series: [{ name: "Closing cash", values: cf.closing_cash }] }} height={200} />
        <Statement model={model} title="Statement of cash flows" rows={cash} /></div>}
      {tab === "schedules" && (model.schedules.length ? <div className="space-y-4">{model.schedules.map((s) => (
        <Section key={s.key + s.title} title={s.title}><Statement model={model} title={s.title} rows={lines(s.lines).map((r) => ({ ...r, kind: r.kind === "total" ? "grand" : "line" }))} /></Section>))}</div>
        : <p className="text-sm text-muted-foreground">No supporting schedules in this model.</p>)}
      {tab === "scenarios" && <Scenarios model={model} />}
      {tab === "checks" && <ModelChecks model={model} tests={tests} checks={checks} />}
    </div>);
}

function Scenarios({ model }: { model: ModelData }) {
  if (!model.scenarios.length) return <p className="text-sm text-muted-foreground">No scenarios in this model.</p>;
  const keys = [...new Set(model.scenarios.flatMap((s) => Object.keys(s.results)))];
  return (
    <div className="space-y-4">
      <div className="overflow-x-auto"><Table>
        <THead><TR><TH>Result</TH>{model.scenarios.map((s) => <TH key={s.name} className="text-right capitalize">{s.name}</TH>)}</TR></THead>
        <TBody>{keys.map((k) => <TR key={k}><TD className="capitalize">{k.replace(/_/g, " ")}</TD>{model.scenarios.map((s) => <TD key={s.name} className="text-right"><Fig v={s.results[k]} /></TD>)}</TR>)}</TBody>
      </Table></div>
      <div className="grid gap-3 md:grid-cols-3">{model.scenarios.map((s) => (
        <div key={s.name} className="rounded-md border border-border p-3 text-sm"><p className="font-medium capitalize">{s.name}</p>
          {s.description && <p className="mt-1 text-xs text-muted-foreground">{s.description}</p>}
          {s.changes.length > 0 && <ul className="mt-2 list-disc pl-4 text-xs">{s.changes.map((c) => <li key={c}>{c}</li>)}</ul>}</div>))}</div>
      <p className="text-xs text-muted-foreground">Scenario assumptions are illustrative inputs, not facts.</p>
    </div>);
}

function ModelChecks({ model, tests, checks }: { model: ModelData; tests: ReturnType<typeof linkTests>; checks: Check[] }) {
  return (
    <div className="space-y-4">
      <div className="overflow-x-auto rounded-md border border-border"><Table>
        <THead><TR><TH className="min-w-56">Link test</TH>{model.periods.map((p) => <TH key={p.label} className="text-center">{p.label}</TH>)}</TR></THead>
        <TBody>{tests.map((t) => (
          <TR key={t.test}><TD>{t.test}</TD>{t.results.map((r, i) => <TD key={i} className="text-center">
            {r == null ? <span className="text-muted-foreground">–</span> : r ? <CheckCircle2 aria-label="passes" className="mx-auto size-4 text-success" /> : <XCircle aria-label="fails" className="mx-auto size-4 text-destructive" />}</TD>)}</TR>))}</TBody>
      </Table></div>
      {checks.length ? <ul className="space-y-1 text-sm">{checks.map((c, i) => <li key={i}><Badge tone={c.severity === "error" ? "danger" : "warning"}>{c.severity}</Badge> <span className="text-muted-foreground">{c.where}:</span> {c.message}</li>)}</ul>
        : <p className="text-sm text-success">The server's model checks passed (totals, balance sheet, cash flow identities, links, no balancing figures).</p>}
    </div>);
}

function AssumptionsEditor({ run }: { run: RunDetail }) {
  const nav = useNavigate();
  const initial = run.result?.assumptions ?? [];
  // Raw text while editing (so "3." can become "3.5"); converted to numbers when the analysis is re-run.
  const [drafts, setDrafts] = useState<string[]>(initial.map((a) => (a.value == null ? "" : String(a.value))));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const changed = drafts.some((d, i) => d.trim() !== String(initial[i]?.value ?? ""));
  if (!initial.length) return <p className="text-sm text-muted-foreground">This model lists no assumptions.</p>;
  const rows = initial;

  function value(d: string): number | string | null {
    if (d.trim() === "") return null;
    const n = Number(d.replace(/,/g, ""));
    return Number.isFinite(n) ? n : d.trim();
  }
  function set(i: number, v: string) { setDrafts(drafts.map((d, j) => (j === i ? v : d))); }
  async function rerun() {
    setBusy(true); setError(null);
    try {
      const r = await api.post<RunDetail>(`${FA_API}/runs/${run.id}/rerun`, {
        assumptions: rows.map(({ key, name, unit, scenario }, i) => ({ key, name, value: value(drafts[i]), unit, scenario })) });
      nav(faPath(`/runs/${r.id}`));
    } catch (e) { setError(e instanceof ApiError ? e.message : "Could not start the analysis"); setBusy(false); }
  }
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-md border border-border"><Table>
        <THead><TR><TH>Assumption</TH><TH className="w-40">Value</TH><TH>Unit</TH><TH>Scenario</TH><TH>Basis</TH></TR></THead>
        <TBody>{rows.map((a, i) => (
          <TR key={a.key + a.scenario}><TD className="font-medium">{a.name || a.key}</TD>
            <TD><Input aria-label={`Value of ${a.name || a.key}`} className="h-8 text-right" value={drafts[i]} onChange={(e) => set(i, e.target.value)} /></TD>
            <TD className="text-xs">{a.unit}</TD><TD className="text-xs capitalize">{a.scenario}</TD><TD className="text-xs text-muted-foreground">{a.basis}</TD></TR>))}</TBody>
      </Table></div>
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">Change values and run again: Claude rebuilds the model with your assumptions as a new analysis; this one stays unchanged.</p>
        <Can perm={FA.RUN}><Button onClick={rerun} disabled={!changed || busy}><RefreshCw className="size-4" />{busy ? "Starting…" : "Re-run with these assumptions"}</Button></Can>
      </div>
    </div>);
}
