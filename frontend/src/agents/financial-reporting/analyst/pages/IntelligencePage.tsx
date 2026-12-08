import { useQuery } from "@tanstack/react-query";
import { ArrowRight, MessageSquareText } from "lucide-react";
import { Link } from "react-router-dom";
import { Can, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { api } from "@/lib/api";
import { frPath } from "../../api";
import { Amount, Kpi } from "../../components/common";
import { FR } from "../../types";
import { Freshness, KpiTable, MoneyLines, ObservationList, RunAnalysisButton } from "../components/shared";
import { FA_API, type Observation, type Overview } from "../types";

const GROUPS: [string, string, (o: Observation) => boolean][] = [
  ["Emerging financial risks", "Risks from the latest analysis, with the figures behind them.", (o) => o.direction === "risk" && !["budget", "liquidity"].includes(o.category)],
  ["Liquidity concerns", "Cash, deposits, funding and liquidity indicators.", (o) => o.direction === "risk" && o.category === "liquidity"],
  ["Budget exceptions", "Lines materially away from budget.", (o) => o.category === "budget" && o.direction === "risk"],
  ["Positive developments", "Improvements against the comparative period or budget.", (o) => o.direction === "positive"],
  ["Data quality and other notes", "Things that limit how far the figures can be relied on.", (o) => o.direction === "info"],
];

export function IntelligencePage() {
  const q = useQuery({ queryKey: ["fa", "overview"], queryFn: () => api.get<Overview>(`${FA_API}/overview`) });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const o = q.data!;
  const a = o.analysis;
  const r = a?.results;
  const f = r?.figures ?? {};
  const fig = (k: string) => f[k]?.current ?? null;
  const comp = (k: string) => f[k]?.comparative ?? null;
  const newKeys = new Set(r?.changes?.new ?? []);
  const trend: Record<string, string | null>[] = o.trend.map((t) => ({ label: t.period_end, total_income: t.total_income,
    total_expenditure: t.total_expenditure, net_surplus: t.net_surplus, cash: t.cash, net_operating_cash_flow: t.net_operating_cash_flow }));
  return (
    <div className="space-y-6">
      <PageHeader title="Financial intelligence"
        description="Continuous analysis of your financial data: performance, budget, liquidity and risks, with forecasts. Figures come from the reporting engine and the analysis rules, not from AI."
        actions={<div className="flex flex-wrap items-start gap-2">
          <Link to={frPath("/analyst")}><Button variant="outline"><MessageSquareText className="size-4" />Ask the analyst</Button></Link>
          <Can perm={FR.ANALYST_RUN}><RunAnalysisButton /></Can></div>} />

      <Card><CardHeader><CardTitle>Monitoring</CardTitle></CardHeader><CardContent className="space-y-3">
        <Freshness m={o.monitoring} />
        {o.monitoring.last_check && o.monitoring.last_check.status !== "completed" &&
          <Alert tone="info" title={`Latest check (analysis ${o.monitoring.last_check.number})`}>{o.monitoring.last_check.message}</Alert>}
        {o.monitoring.job && <Alert tone="info">An analysis is {o.monitoring.job.status}{o.monitoring.job.progress_message ? `: ${o.monitoring.job.progress_message}` : ""}.</Alert>}
        <Link className="text-sm text-primary hover:underline" to={frPath("/monitoring")}>Analysis history, observations and schedule<ArrowRight className="ml-1 inline size-3" /></Link>
      </CardContent></Card>

      {!a ? (
        <Alert tone="info" title="No analysis yet">Import data and generate a reporting run, then choose Analyse now. With scheduled monitoring switched on, new data is analysed automatically.</Alert>
      ) : <>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Analysis {a.number} of run <Link className="font-medium text-primary hover:underline" to={frPath(`/runs/${r!.run.id}`)}>{r!.run.number}</Link> · {r!.headline.period_start} to {r!.headline.period_end} ({r!.headline.period_kind})</span>
          {a.summary.preliminary ? <Badge tone="warning">Preliminary figures</Badge> : <Badge tone="success">No high-severity exceptions</Badge>}
          <Link className="text-primary hover:underline" to={frPath(`/analyses/${a.id}`)}>Open the analysis and reports</Link>
        </div>
        <section aria-label="Financial overview" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Kpi label={`Total assets (${r!.headline.currency})`} value={<Amount v={fig("total_assets")} />} sub={comp("total_assets") ? <>Comparative <Amount v={comp("total_assets")} /></> : undefined} />
          <Kpi label="Total liabilities" value={<Amount v={fig("total_liabilities")} />} />
          <Kpi label="Institutional capital" value={<Amount v={fig("institutional_capital")} />} sub="Statutory reserve and grants" />
          <Kpi label="Members' deposits and savings" value={<Amount v={fig("member_deposits")} />} sub={f.member_deposits?.opening ? <>Start of period <Amount v={f.member_deposits.opening} /></> : undefined} />
          <Kpi label="Total income" value={<Amount v={fig("total_income")} />} sub={comp("total_income") ? <>Comparative <Amount v={comp("total_income")} /></> : undefined} />
          <Kpi label="Total expenditure" value={<Amount v={fig("total_expenditure")} />} sub={comp("total_expenditure") ? <>Comparative <Amount v={comp("total_expenditure")} /></> : undefined} />
          <Kpi label="Net surplus/(deficit)" value={<Amount v={fig("net_surplus")} />} sub={comp("net_surplus") ? <>Comparative <Amount v={comp("net_surplus")} /></> : undefined} />
          <Kpi label="Cash and cash equivalents" value={<Amount v={fig("cash")} />} sub={f.cash?.opening ? <>Start of period <Amount v={f.cash.opening} /></> : undefined} />
        </section>

        <Card><CardHeader><CardTitle>Financial performance</CardTitle><CardDescription>One point per reporting period (the latest unfiltered run for each). Compare periods of the same length.</CardDescription></CardHeader>
          <CardContent>{trend.length < 2 ? <p className="text-sm text-muted-foreground">Trends appear once runs exist for two or more periods.</p> :
            <div className="grid gap-6 lg:grid-cols-2">
              <MoneyLines label="Income and expenditure by period" x="label" data={trend} series={[{ key: "total_income", name: "Total income" }, { key: "total_expenditure", name: "Total expenditure" }]} />
              <MoneyLines label="Net surplus/(deficit) by period" x="label" data={trend} series={[{ key: "net_surplus", name: "Net surplus" }]} zeroLine />
              <MoneyLines label="Cash at each period end" x="label" data={trend} series={[{ key: "cash", name: "Cash" }]} />
              <MoneyLines label="Net cash from operating activities" x="label" data={trend} series={[{ key: "net_operating_cash_flow", name: "Operating cash flow" }]} zeroLine />
            </div>}</CardContent></Card>

        <div className="grid gap-6 2xl:grid-cols-2">
          <Card><CardHeader><CardTitle>Budget performance</CardTitle></CardHeader><CardContent>
            {!r!.budget.available ? <p className="text-sm text-muted-foreground">{r!.budget.reason}</p> :
              <Table><THead><tr><TH>Line</TH><TH className="text-right">Actual</TH><TH className="text-right">Budget</TH><TH className="text-right">Variance</TH></tr></THead>
                <TBody>{r!.budget.lines.filter((x) => x.kind === "total" || x.significant).slice(0, 10).map((x) => (
                  <TR key={x.code}><TD className={x.kind === "total" ? "font-medium" : ""}>{x.label}{x.significant && <Badge tone={x.favourable ? "success" : "danger"} className="ml-1">{x.favourable ? "Favourable" : "Unfavourable"}</Badge>}</TD>
                    <TD className="text-right"><Amount v={x.actual} /></TD><TD className="text-right"><Amount v={x.budget} /></TD><TD className="text-right"><Amount v={x.variance} strong /></TD></TR>))}</TBody></Table>}
            {r!.budget.full_year?.lines.find((x) => x.code === "NET_SURPLUS") && (() => {
              const s = r!.budget.full_year!.lines.find((x) => x.code === "NET_SURPLUS")!;
              return <Alert tone={s.on_track ? "success" : "warning"} title="Annual surplus target">Year to date <Amount v={s.ytd_actual} /> against an annual budget of <Amount v={s.annual_budget} />; straight-line projection <Amount v={s.projected_year_end} />.</Alert>;
            })()}
          </CardContent></Card>
          <Card><CardHeader><CardTitle>Indicators</CardTitle><CardDescription>Configurable formulas; unverified indicators are illustrative, not SASRA returns.</CardDescription></CardHeader>
            <CardContent><KpiTable kpis={r!.kpis.filter((k) => ["roa", "roe", "net_interest_margin", "cost_to_income", "liquidity", "loan_to_deposit", "par30", "npl_ratio"].includes(k.code))} /></CardContent></Card>
        </div>

        <Card><CardHeader><CardTitle>Management insights</CardTitle>
          <CardDescription>{a.summary.new ?? 0} new, {a.summary.continuing ?? 0} continuing and {a.summary.resolved ?? 0} resolved since the previous analysis.</CardDescription></CardHeader>
          <CardContent className="grid gap-6 lg:grid-cols-2">
            {GROUPS.map(([title, desc, pred]) => {
              const items = r!.observations.filter(pred);
              if (!items.length) return null;
              return <section key={title} aria-label={title}><h3 className="text-sm font-semibold">{title}</h3><p className="mb-2 text-xs text-muted-foreground">{desc}</p>
                <ObservationList items={items} newKeys={newKeys} /></section>;
            })}
            {(r!.changes?.resolved?.length ?? 0) > 0 && <section aria-label="Resolved"><h3 className="text-sm font-semibold">Resolved observations</h3>
              <ul className="ml-4 list-disc text-sm">{r!.changes.resolved.map((k) => <li key={k}>{k}</li>)}</ul></section>}
          </CardContent></Card>
      </>}

      <Card><CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div><CardTitle>Forecasting</CardTitle><CardDescription>Projections from documented assumptions, prepared by the same engine as the actual statements. Not actual results.</CardDescription></div>
        <Link to={frPath("/forecasts")}><Button variant="outline">Forecasts and scenarios<ArrowRight className="size-4" /></Button></Link></CardHeader>
        <CardContent>{!o.forecast ? <p className="text-sm text-muted-foreground">No forecast yet. Create one from the latest reporting run in Forecasts and scenarios.</p> : (() => {
          const fc = o.forecast!;
          const codes = Object.keys(fc.scenarios);
          const labels = fc.scenarios[codes[0]].periods.map((p) => p.label);
          const cash = labels.map((l, i) => Object.fromEntries([["label", l], ...codes.map((c) => [c, fc.scenarios[c].periods[i].closing_cash])]));
          return <div className="space-y-4">
            <p className="text-sm">{fc.name} (v{fc.version}) · {fc.periods} {fc.frequency} periods from run {fc.base_run?.number}{fc.monitored && <Badge tone="info" className="ml-2">Watched by monitoring</Badge>}</p>
            <div className="grid gap-6 lg:grid-cols-2">
              <MoneyLines label="Projected closing cash by scenario" x="label" data={cash} series={codes.map((c) => ({ key: c, name: fc.scenarios[c].name }))} zeroLine />
              <Table><THead><tr><TH>Scenario</TH><TH className="text-right">Projected surplus</TH><TH className="text-right">Closing cash</TH><TH className="text-right">Lowest cash</TH></tr></THead>
                <TBody>{codes.map((c) => { const s = fc.scenarios[c].summary; return (
                  <TR key={c}><TD>{fc.scenarios[c].name}{s.cash_shortfall && <Badge tone="danger" className="ml-1">Shortfall</Badge>}</TD><TD className="text-right"><Amount v={s.total_net_surplus} /></TD>
                    <TD className="text-right"><Amount v={s.closing_cash} /></TD><TD className="text-right"><Amount v={s.min_cash} /><div className="text-xs text-muted-foreground">{s.min_cash_period}</div></TD></TR>); })}</TBody></Table>
            </div>
            <details className="text-sm"><summary className="cursor-pointer font-medium">Base-case assumptions</summary>
              <ul className="mt-2 grid gap-1 sm:grid-cols-2">{fc.assumptions.map((x) => <li key={x.code}>{x.label}: <span className="num">{x.value}</span> {x.unit} <span className="text-xs text-muted-foreground">({x.source})</span></li>)}</ul></details>
          </div>;
        })()}</CardContent></Card>
    </div>);
}
