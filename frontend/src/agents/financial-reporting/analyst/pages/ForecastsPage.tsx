import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LineChart as LineIcon } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Can, EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FR_API, frPath } from "../../api";
import { Amount } from "../../components/common";
import { FR, type Run } from "../../types";
import { FA_API, type ForecastBrief, type ForecastDetail } from "../types";

export function ForecastsPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const list = useQuery({ queryKey: ["fa", "forecasts"], queryFn: () => api.get<ForecastBrief[]>(`${FA_API}/forecasts`) });
  const runs = useQuery({ queryKey: ["fr-runs"], queryFn: () => api.get<Run[]>(`${FR_API}/runs`) });
  const [form, setForm] = useState({ name: "", base_run_id: "", frequency: "monthly", periods: "12", basis: "actual" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const create = async () => {
    setBusy(true); setError(null);
    try {
      const f = await api.post<ForecastDetail>(`${FA_API}/forecasts`, { name: form.name || null, base_run_id: form.base_run_id || null,
        frequency: form.frequency, periods: Number(form.periods), basis: form.basis });
      await qc.invalidateQueries({ queryKey: ["fa"] });
      navigate(frPath(`/forecasts/${f.id}`));
    } catch (e) { setError(e instanceof ApiError ? e.message : "The forecast could not be prepared"); } finally { setBusy(false); }
  };
  const unfiltered = (runs.data ?? []).filter((r) => !Object.keys(r.filters ?? {}).length);
  return (
    <div className="space-y-6">
      <PageHeader title="Forecasts and scenarios" description="Integrated three-statement projections: income statement, financial position and cash flow, linked period by period. Every assumption is shown with the calculation it came from, and is saved with the forecast." />
      <Can perm={FR.ANALYST_RUN}>
        <Card><CardHeader><CardTitle>New forecast</CardTitle><CardDescription>Assumptions are derived from the base run automatically. You can change any of them afterwards; each change saves a new version.</CardDescription></CardHeader>
          <CardContent className="space-y-3">
            <div className="grid gap-3 md:grid-cols-5">
              <Field label="Name" htmlFor="fc-name"><Input id="fc-name" value={form.name} maxLength={150} placeholder="Optional" onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <Field label="Base reporting run" htmlFor="fc-run"><NativeSelect id="fc-run" value={form.base_run_id} onChange={(e) => setForm({ ...form, base_run_id: e.target.value })}>
                <option value="">Latest run</option>{unfiltered.map((r) => <option key={r.id} value={r.id}>Run {r.run_number}: {r.period_start} to {r.period_end}</option>)}</NativeSelect></Field>
              <Field label="Periods" htmlFor="fc-freq"><NativeSelect id="fc-freq" value={form.frequency} onChange={(e) => setForm({ ...form, frequency: e.target.value })}>
                <option value="monthly">Monthly</option><option value="quarterly">Quarterly</option><option value="annual">Annual</option></NativeSelect></Field>
              <Field label="Number of periods" htmlFor="fc-n"><Input id="fc-n" type="number" min={1} max={36} value={form.periods} onChange={(e) => setForm({ ...form, periods: e.target.value })} /></Field>
              <Field label="Income and expenses based on" htmlFor="fc-basis"><NativeSelect id="fc-basis" value={form.basis} onChange={(e) => setForm({ ...form, basis: e.target.value })}>
                <option value="actual">Actual run-rate</option><option value="budget">The run's budget</option></NativeSelect></Field>
            </div>
            <p className="text-xs text-muted-foreground">Three scenarios are prepared: base, optimistic and pessimistic. The optimistic and pessimistic inputs are illustrative, not established facts.</p>
            {error && <Alert tone="danger">{error}</Alert>}
            <Button loading={busy} onClick={create}>Prepare forecast</Button>
          </CardContent></Card>
      </Can>
      <Card><CardHeader><CardTitle>Saved forecasts</CardTitle></CardHeader><CardContent>
        {list.isLoading ? <Spinner /> : list.isError ? <ErrorState error={list.error} /> : !(list.data ?? []).length ?
          <EmptyState icon={LineIcon} title="No forecasts yet">Prepare one from the latest reporting run above.</EmptyState> :
          <Table><THead><tr><TH>Forecast</TH><TH>Base run</TH><TH className="text-right">Base: projected surplus</TH><TH className="text-right">Base: closing cash</TH><TH>Checks</TH><TH>Created</TH></tr></THead>
            <TBody>{list.data!.map((f) => { const b = f.summary.base; return (
              <TR key={f.id}><TD><Link className="font-medium text-primary hover:underline" to={frPath(`/forecasts/${f.id}`)}>{f.number}. {f.name}</Link> <Badge tone="neutral">v{f.version}</Badge>
                {f.monitored && <Badge tone="info" className="ml-1">Monitored</Badge>}<div className="text-xs text-muted-foreground">{f.periods} {f.frequency} · {f.basis}</div></TD>
                <TD>{f.base_run ? `Run ${f.base_run.number} (${f.base_run.period_end})` : "—"}</TD>
                <TD className="text-right"><Amount v={b?.total_net_surplus} /></TD><TD className="text-right"><Amount v={b?.closing_cash} /></TD>
                <TD>{Object.values(f.summary).every((s) => s.all_checks_passed) ? <Badge tone="success">Passed</Badge> : <Badge tone="danger">Failed</Badge>}</TD>
                <TD className="text-xs">{formatDateTime(f.created_at)}<br />{f.created_by}</TD></TR>); })}</TBody></Table>}
      </CardContent></Card>
    </div>);
}
