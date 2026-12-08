import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FR_API, frPath } from "../api";
import { AiPanel } from "../components/AiPanel";
import { Amount, Counts, Kpi, RunStatus, Tabs } from "../components/common";
import { DrilldownDialog } from "../components/Drilldown";
import { ExceptionsPanel } from "../components/ExceptionsPanel";
import { ReportsPanel } from "../components/ReportsPanel";
import { CashFlowView, EquityView, SchedulesView, TrialBalanceView, VarianceView } from "../components/RunViews";
import { StatementTable } from "../components/StatementTable";
import type { RunDetail } from "../types";

type Tab = "statements" | "schedules" | "variance" | "validation" | "ai" | "reports";
type Stmt = "sfp" | "sci" | "cf" | "soce" | "tb";

export function RunWorkspacePage() {
  const { id = "" } = useParams();
  const q = useQuery({ queryKey: ["fr-run", id], queryFn: () => api.get<RunDetail>(`${FR_API}/runs/${id}`) });
  const [tab, setTab] = useState<Tab>("statements");
  const [stmt, setStmt] = useState<Stmt>("sfp");
  const [account, setAccount] = useState<string | null>(null);
  if (q.isLoading) return <Spinner label="Loading run" />;
  if (q.isError) return <ErrorState error={q.error} />;
  const run = q.data!;
  const r = run.results;
  const s = run.summary;
  const filters = Object.entries(run.filters);
  return (
    <div className="space-y-5">
      <Link to={frPath("/runs")} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />Reporting runs</Link>
      <PageHeader title={`Run ${run.run_number}: ${run.name}`}
        description={`${r.period.start} to ${r.period.end} · ${run.currency} · template ${run.template_version} · created ${formatDateTime(run.created_at)} by ${run.created_by ?? "—"}`}
        actions={<RunStatus run={run} />} />
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span>Dataset: {run.inputs.dataset}</span>
        {run.inputs.comparative && <span>· Comparative: {run.inputs.comparative}</span>}
        {run.inputs.budget && <span>· Budget: {run.inputs.budget}</span>}
        {run.inputs.asset_register && <span>· {run.inputs.asset_register}</span>}
        {run.inputs.loan_portfolio && <span>· {run.inputs.loan_portfolio}</span>}
        {filters.length > 0 && <Badge tone="info">Filtered: {filters.map(([k, v]) => `${k} = ${v}`).join(", ")}</Badge>}
        {run.same_inputs_as.length > 0 && <Badge tone="neutral">Same inputs as run {run.same_inputs_as.join(", ")}</Badge>}
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Kpi label="Total assets" value={<Amount v={s.total_assets} />} sub={s.comparative.total_assets ? <>Comparative <Amount v={s.comparative.total_assets} /></> : undefined} />
        <Kpi label="Total liabilities" value={<Amount v={s.total_liabilities} />} />
        <Kpi label="Total equity" value={<Amount v={s.total_equity} />} />
        <Kpi label="Net surplus/(deficit)" value={<Amount v={s.net_surplus} />} sub={s.comparative.net_surplus ? <>Comparative <Amount v={s.comparative.net_surplus} /></> : undefined} />
        <Kpi label="Validation exceptions" value={run.exception_counts.total} sub={<Counts c={run.exception_counts} />} />
      </div>
      {!s.sfp_balanced && <Alert tone="warning" title="The statement of financial position does not balance">Difference <Amount v={s.sfp_difference} />. Nothing has been adjusted; see the validation exceptions.</Alert>}
      {run.mapping_counts.suggested > 0 && <Alert tone="info">{run.mapping_counts.suggested} account mapping(s) used by this run were suggestions nobody had confirmed. Review them in <Link className="underline" to={frPath("/mapping")}>Account mapping</Link> and generate a new run.</Alert>}

      <Tabs label="Run sections" value={tab} onChange={setTab} tabs={[["statements", "Statements"], ["schedules", "Supporting schedules"], ["variance", "Variance analysis"],
        ["validation", `Validation (${run.exception_counts.total})`], ["ai", "AI assistant and commentary"], ["reports", "Reports and exports"]]} />

      {tab === "statements" && <div className="space-y-4">
        <Tabs label="Statement" value={stmt} onChange={setStmt} tabs={[["sfp", "Financial position"], ["sci", "Comprehensive income"], ["cf", "Cash flows"], ["soce", "Changes in equity"], ["tb", "Trial balance"]]} />
        {stmt === "sfp" && <StatementTable lines={r.statements.sfp.lines} columns={r.columns.sfp} onAccount={setAccount} variance={false} />}
        {stmt === "sci" && <>
          <StatementTable lines={r.statements.sci.lines} columns={r.columns.sci.filter((c) => c !== "budget")} onAccount={setAccount} variance={false} />
          <p className="text-xs text-muted-foreground">Income is positive and expenses are shown in brackets. Year to date comes from the closing balances of income and expense accounts. Budget figures are under Variance analysis.</p>
        </>}
        {stmt === "cf" && <CashFlowView r={r} />}
        {stmt === "soce" && <EquityView r={r} />}
        {stmt === "tb" && <TrialBalanceView r={r} onAccount={setAccount} />}
        <p className="text-xs text-muted-foreground">Expand a line to see its accounts; select an account to see the rows of the imported file behind it.</p>
      </div>}
      {tab === "schedules" && <SchedulesView r={r} />}
      {tab === "variance" && <VarianceView r={r} onAccount={setAccount} />}
      {tab === "validation" && <ExceptionsPanel runId={run.id} onAccount={setAccount} />}
      {tab === "ai" && <AiPanel run={run} />}
      {tab === "reports" && <ReportsPanel runId={run.id} preliminary={run.status !== "completed"} />}
      <DrilldownDialog datasetId={run.dataset_id} accountNo={account} onClose={() => setAccount(null)} />
    </div>
  );
}
