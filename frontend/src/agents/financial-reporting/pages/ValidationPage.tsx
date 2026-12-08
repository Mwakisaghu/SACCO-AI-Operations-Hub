import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorState, PageHeader } from "@/components/common";
import { Alert, Field, NativeSelect, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { FR_API, frPath } from "../api";
import { Counts } from "../components/common";
import { DrilldownDialog } from "../components/Drilldown";
import { ExceptionsPanel } from "../components/ExceptionsPanel";
import type { Run } from "../types";

export function ValidationPage() {
  const runs = useQuery({ queryKey: ["fr-runs"], queryFn: () => api.get<Run[]>(`${FR_API}/runs`) });
  const [runId, setRunId] = useState("");
  const [account, setAccount] = useState<string | null>(null);
  useEffect(() => { if (!runId && runs.data?.length) setRunId(runs.data[0].id); }, [runs.data, runId]);
  if (runs.isLoading) return <Spinner />;
  if (runs.isError) return <ErrorState error={runs.error} />;
  const run = runs.data?.find((r) => r.id === runId);
  return (
    <div className="space-y-5">
      <PageHeader title="Validation centre" description="Financial controls on each reporting run: trial balance and balance sheet checks, mappings, opening balances, roll-forward, cash flow reconciliation, supporting schedules and unusual balances. Import checks are on each import's page." />
      {!runs.data?.length ? <Alert tone="info">No runs yet. <Link className="underline" to={frPath("/runs")}>Generate statements</Link> first.</Alert> : <>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Reporting run" htmlFor="vr"><NativeSelect id="vr" value={runId} onChange={(e) => setRunId(e.target.value)}>
            {runs.data.map((r) => <option key={r.id} value={r.id}>Run {r.run_number}: {r.name} ({r.period_start} to {r.period_end})</option>)}</NativeSelect></Field>
          {run && <Counts c={run.exception_counts} />}
          {run && <Link className="text-sm underline" to={frPath(`/runs/${run.id}`)}>Open the run</Link>}
        </div>
        {run && <ExceptionsPanel runId={run.id} onAccount={setAccount} />}
        {run && <DrilldownDialog datasetId={run.dataset_id} accountNo={account} onClose={() => setAccount(null)} />}
      </>}
    </div>);
}
