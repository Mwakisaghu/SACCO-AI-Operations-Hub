import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileBarChart, Play } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Can, EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Alert, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import { FR_API, frPath } from "../api";
import { Amount, Counts, RunStatus } from "../components/common";
import { FR, type Dataset, type Portfolio, type Register, type Run, type RunDetail } from "../types";

interface Preset { code: string; label: string; start: string; end: string }
const DIM_LABEL: Record<string, string> = { branch: "Branch", department: "Department", cost_centre: "Cost centre", dimension_1: "Global dimension 1", dimension_2: "Global dimension 2" };

function dayBefore(iso: string) {
  const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10);
}

/** Picks the comparative: the dataset ending the day before the period starts, else the latest one ending earlier. */
export function suggestComparative(current: Dataset | undefined, all: Dataset[]): string {
  if (!current) return "";
  const earlier = all.filter((d) => d.kind === "actual" && d.id !== current.id && d.period_end < current.period_start && d.has_closing);
  const prev = earlier.find((d) => d.period_end === dayBefore(current.period_start) && d.has_movements) ?? earlier.find((d) => d.has_movements) ?? earlier[0];
  return prev?.id ?? "";
}

export function NewRunForm({ datasets, registers, portfolios }: { datasets: Dataset[]; registers: Register[]; portfolios: Portfolio[] }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const presets = useQuery({ queryKey: ["fr-presets"], queryFn: () => api.get<{ presets: Preset[] }>(`${FR_API}/periods/presets`) });
  const actual = datasets.filter((d) => d.kind === "actual");
  const [preset, setPreset] = useState("");
  const [datasetId, setDatasetId] = useState(actual[0]?.id ?? "");
  const [compId, setCompId] = useState("");
  const [budgetId, setBudgetId] = useState("");
  const [regId, setRegId] = useState("");
  const [portId, setPortId] = useState("");
  const [name, setName] = useState("");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const p = presets.data?.presets.find((x) => x.code === preset);
  const shown = p ? actual.filter((d) => d.period_start === p.start && d.period_end === p.end) : actual;
  const current = actual.find((d) => d.id === datasetId);
  const detail = useQuery({ queryKey: ["fr-dataset", datasetId], enabled: !!current?.dimensions.length,
    queryFn: () => api.get<Dataset & { dimension_values: Record<string, string[]> }>(`${FR_API}/datasets/${datasetId}`) });
  useEffect(() => {
    if (!current) return;
    setCompId(suggestComparative(current, datasets));
    setBudgetId(datasets.find((d) => d.kind === "budget" && d.period_start === current.period_start && d.period_end === current.period_end)?.id ?? "");
    setRegId(registers.find((x) => x.period_start === current.period_start && x.period_end === current.period_end)?.id ?? "");
    setPortId(portfolios.find((x) => x.as_at === current.period_end)?.id ?? "");
    setFilters({});
  }, [datasetId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (p && !shown.some((d) => d.id === datasetId)) setDatasetId(shown[0]?.id ?? ""); }, [preset]); // eslint-disable-line react-hooks/exhaustive-deps
  const earlier = useMemo(() => actual.filter((d) => current && d.id !== current.id && d.period_end < current.period_start), [actual, current]);

  return (
    <Card>
      <CardHeader><CardTitle>New reporting run</CardTitle>
        <CardDescription>Choose the period and the data to use. A run never changes once created; generate a new run after correcting data or mappings.</CardDescription></CardHeader>
      <CardContent className="space-y-4">
        {error && <Alert tone="danger" title="Could not create the run">{error}</Alert>}
        <div className="grid gap-4 md:grid-cols-3">
          <Field label="Reporting period" htmlFor="preset" hint="Presets follow the financial year in Settings">
            <NativeSelect id="preset" value={preset} onChange={(e) => setPreset(e.target.value)}>
              <option value="">Any period (custom)</option>
              {presets.data?.presets.map((x) => <option key={x.code} value={x.code}>{x.label}: {x.start} to {x.end}</option>)}
            </NativeSelect>
          </Field>
          <Field label="Dataset (actual figures)" htmlFor="ds" className="md:col-span-2"
            hint={p && !shown.length ? "No dataset covers exactly this period. Import a trial balance or G/L entries for it." : undefined}>
            <NativeSelect id="ds" value={datasetId} onChange={(e) => setDatasetId(e.target.value)}>
              <option value="">Choose…</option>
              {shown.map((d) => <option key={d.id} value={d.id}>{d.label} ({d.period_start} to {d.period_end}, {d.account_count} accounts)</option>)}
            </NativeSelect>
          </Field>
          <Field label="Comparative period" htmlFor="comp"><NativeSelect id="comp" value={compId} onChange={(e) => setCompId(e.target.value)}>
            <option value="">None</option>{earlier.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}</NativeSelect></Field>
          <Field label="Budget" htmlFor="bud"><NativeSelect id="bud" value={budgetId} onChange={(e) => setBudgetId(e.target.value)}>
            <option value="">None</option>{datasets.filter((d) => d.kind === "budget").map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}</NativeSelect></Field>
          <Field label="Run name (optional)" htmlFor="rname"><Input id="rname" value={name} maxLength={150} onChange={(e) => setName(e.target.value)} placeholder={current?.label} /></Field>
          <Field label="Fixed asset register" htmlFor="reg"><NativeSelect id="reg" value={regId} onChange={(e) => setRegId(e.target.value)}>
            <option value="">None</option>{registers.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</NativeSelect></Field>
          <Field label="Loan portfolio" htmlFor="port"><NativeSelect id="port" value={portId} onChange={(e) => setPortId(e.target.value)}>
            <option value="">None</option>{portfolios.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</NativeSelect></Field>
          {Object.entries(detail.data?.dimension_values ?? {}).map(([dim, values]) => (
            <Field key={dim} label={`${DIM_LABEL[dim] ?? dim} filter`} htmlFor={`f-${dim}`} hint="Blank: consolidated">
              <NativeSelect id={`f-${dim}`} value={filters[dim] ?? ""} onChange={(e) => setFilters((f) => ({ ...f, [dim]: e.target.value }))}>
                <option value="">All (consolidated)</option>{values.map((v) => <option key={v}>{v}</option>)}</NativeSelect>
            </Field>))}
        </div>
        <Button disabled={!datasetId} loading={busy} onClick={async () => {
          setBusy(true); setError(null);
          try {
            const run = await api.post<RunDetail>(`${FR_API}/runs`, {
              dataset_id: datasetId, comparative_dataset_id: compId || null, budget_dataset_id: budgetId || null,
              asset_register_id: regId || null, loan_portfolio_id: portId || null, name: name || null,
              filters: Object.fromEntries(Object.entries(filters).filter(([, v]) => v)) });
            await qc.invalidateQueries({ queryKey: ["fr-runs"] });
            await qc.invalidateQueries({ queryKey: ["fr-overview"] });
            nav(frPath(`/runs/${run.id}`));
          } catch (e) { setError(e instanceof ApiError ? e.message : "Failed"); } finally { setBusy(false); }
        }}><Play className="size-4" />Generate statements</Button>
      </CardContent>
    </Card>);
}

export function RunsPage() {
  const runs = useQuery({ queryKey: ["fr-runs"], queryFn: () => api.get<Run[]>(`${FR_API}/runs`) });
  const datasets = useQuery({ queryKey: ["fr-datasets"], queryFn: () => api.get<Dataset[]>(`${FR_API}/datasets`) });
  const registers = useQuery({ queryKey: ["fr-registers"], queryFn: () => api.get<Register[]>(`${FR_API}/asset-registers`) });
  const portfolios = useQuery({ queryKey: ["fr-portfolios"], queryFn: () => api.get<Portfolio[]>(`${FR_API}/loan-portfolios`) });
  return (
    <div className="space-y-6">
      <PageHeader title="Reporting runs" description="Configure the period and inputs, generate the statements, then review, analyse and export. Every run is kept unchanged as a record of what was reported." />
      <Can perm={FR.RUN}>
        {datasets.isLoading ? <Spinner /> : datasets.data && datasets.data.some((d) => d.kind === "actual")
          ? <NewRunForm datasets={datasets.data} registers={registers.data ?? []} portfolios={portfolios.data ?? []} />
          : <Alert tone="info" title="No data yet">Import a trial balance or G/L entries in <Link className="underline" to={frPath("/imports")}>Data imports</Link> first.</Alert>}
      </Can>
      <Card>
        <CardHeader><CardTitle>Run history</CardTitle></CardHeader>
        <CardContent>
          {runs.isLoading && <Spinner />}
          {runs.isError && <ErrorState error={runs.error} />}
          {runs.data && !runs.data.length && <EmptyState icon={FileBarChart} title="No runs yet">Generate the first set of statements above.</EmptyState>}
          {!!runs.data?.length && (
            <Table>
              <THead><tr><TH>Run</TH><TH>Period</TH><TH className="text-right">Total assets</TH><TH className="text-right">Net surplus</TH><TH>Exceptions</TH><TH>Status</TH><TH>Created</TH></tr></THead>
              <TBody>{runs.data.map((r) => (
                <TR key={r.id}>
                  <TD><Link className="font-medium text-primary hover:underline" to={frPath(`/runs/${r.id}`)}>Run {r.run_number}</Link><div className="text-xs text-muted-foreground">{r.name}{Object.keys(r.filters).length ? " · filtered" : ""}</div></TD>
                  <TD className="whitespace-nowrap">{r.period_start} to {r.period_end}</TD>
                  <TD className="text-right"><Amount v={r.summary.total_assets} /></TD><TD className="text-right"><Amount v={r.summary.net_surplus} /></TD>
                  <TD><Counts c={r.exception_counts} /></TD><TD><RunStatus run={r} /></TD>
                  <TD className="text-xs">{formatDateTime(r.created_at)}<br />{r.created_by}</TD>
                </TR>))}</TBody>
            </Table>)}
        </CardContent>
      </Card>
    </div>
  );
}
