import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileUp, Upload } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Can, EmptyState, ErrorState, PageHeader } from "@/components/common";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, NativeSelect, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import type { Page } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";
import { FR_API, frPath } from "../api";
import { KIND_LABEL, Tabs } from "../components/common";
import { FR, type Dataset, type FrImport, type FrImportKind, type ImportType } from "../types";

export const STATUS_BADGE = {
  uploaded: { tone: "neutral", label: "Uploaded" }, needs_mapping: { tone: "warning", label: "Needs mapping" },
  validated: { tone: "info", label: "Validated" }, accepted: { tone: "success", label: "Accepted" }, discarded: { tone: "neutral", label: "Discarded" },
} as const;

const NEEDS_PERIOD: FrImportKind[] = ["trial_balance", "gl_entries", "fixed_assets"];

function UploadCard({ types, datasets }: { types: ImportType[]; datasets: Dataset[] }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [kind, setKind] = useState<FrImportKind>("chart_of_accounts");
  const [file, setFile] = useState<File | null>(null);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [asAt, setAsAt] = useState("");
  const [datasetKind, setDatasetKind] = useState("actual");
  const [label, setLabel] = useState("");
  const [opening, setOpening] = useState<"none" | "history" | "dataset">("none");
  const [openingId, setOpeningId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const t = types.find((x) => x.kind === kind);
  const openingChoices = datasets.filter((d) => d.kind === "actual" && d.has_closing);
  return (
    <Card>
      <CardHeader><CardTitle>Upload accounting data</CardTitle>
        <CardDescription>Excel (.xlsx, .xls) or CSV exports from Business Central, NAV or another accounting system. Each file is mapped and validated before anything is accepted. Upload only what the report you need requires.</CardDescription></CardHeader>
      <CardContent>
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault(); setError(null);
          if (!file) { setError("Choose a file"); return; }
          const form = new FormData();
          form.set("kind", kind); form.set("file", file);
          if (label) form.set("label", label);
          if (NEEDS_PERIOD.includes(kind)) { form.set("period_start", start); form.set("period_end", end); }
          if (kind === "trial_balance") form.set("dataset_kind", datasetKind);
          if (kind === "gl_entries") { if (opening === "history") form.set("includes_history", "true"); if (opening === "dataset") form.set("opening_dataset_id", openingId); }
          if (kind === "loan_portfolio") form.set("as_at", asAt);
          setBusy(true);
          try {
            const b = await api.upload<FrImport>(`${FR_API}/imports`, form);
            await qc.invalidateQueries({ queryKey: ["fr-imports"] });
            nav(frPath(`/imports/${b.id}`));
          } catch (err) { setError(err instanceof ApiError ? err.message : "Upload failed"); } finally { setBusy(false); }
        }}>
          {error && <Alert tone="danger" title="Upload refused">{error}</Alert>}
          <div className="grid gap-4 md:grid-cols-3">
            <Field label="What are you uploading?" htmlFor="fr-kind">
              <NativeSelect id="fr-kind" value={kind} onChange={(e) => setKind(e.target.value as FrImportKind)}>
                {types.map((x) => <option key={x.kind} value={x.kind}>{KIND_LABEL[x.kind]}</option>)}
              </NativeSelect>
            </Field>
            {kind === "trial_balance" && <Field label="Figures" htmlFor="fr-dk"><NativeSelect id="fr-dk" value={datasetKind} onChange={(e) => setDatasetKind(e.target.value)}>
              <option value="actual">Actual (current, comparative or opening balances)</option><option value="budget">Budget</option></NativeSelect></Field>}
            {NEEDS_PERIOD.includes(kind) && <>
              <Field label="Period start" htmlFor="fr-start"><Input id="fr-start" type="date" required value={start} onChange={(e) => setStart(e.target.value)} /></Field>
              <Field label="Period end" htmlFor="fr-end"><Input id="fr-end" type="date" required value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
            </>}
            {kind === "loan_portfolio" && <Field label="Portfolio date" htmlFor="fr-asat"><Input id="fr-asat" type="date" required value={asAt} onChange={(e) => setAsAt(e.target.value)} /></Field>}
            {kind === "gl_entries" && <Field label="Opening balances" htmlFor="fr-open" className="md:col-span-2"
              hint="Without opening balances only the income statement can be prepared from G/L entries">
              <NativeSelect id="fr-open" value={opening} onChange={(e) => setOpening(e.target.value as typeof opening)}>
                <option value="none">None</option><option value="history">The file includes earlier entries (dated before the period)</option>
                <option value="dataset">From a dataset ending the day before the period</option></NativeSelect></Field>}
            {kind === "gl_entries" && opening === "dataset" && <Field label="Opening balances dataset" htmlFor="fr-oid">
              <NativeSelect id="fr-oid" value={openingId} onChange={(e) => setOpeningId(e.target.value)}><option value="">Choose…</option>
                {openingChoices.map((d) => <option key={d.id} value={d.id}>{d.label} (to {d.period_end})</option>)}</NativeSelect></Field>}
            {kind !== "chart_of_accounts" && kind !== "account_mapping" && <Field label="Label (optional)" htmlFor="fr-label"><Input id="fr-label" maxLength={150} value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Trial balance Q1 2026" /></Field>}
            <Field label="File" htmlFor="fr-file" className="md:col-span-3">
              <Input id="fr-file" type="file" accept=".csv,.xlsx,.xls,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </Field>
          </div>
          {t && <div className="rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
            <p className="font-medium text-foreground">{t.description}</p>
            <ul className="ml-4 mt-1 list-disc">{t.template_notes.map((n) => <li key={n}>{n}</li>)}</ul>
            <div className="mt-2 flex gap-2">
              {(["xlsx", "csv"] as const).map((fmt) => <Button key={fmt} type="button" size="sm" variant="outline"
                onClick={() => api.download(`${FR_API}/templates/${kind}.${fmt}`, `${kind}_template.${fmt}`)}><Download className="size-3.5" />Template ({fmt})</Button>)}
            </div>
          </div>}
          <Button type="submit" loading={busy}><Upload className="size-4" />Upload and check</Button>
        </form>
      </CardContent>
    </Card>);
}

function DatasetsTable({ datasets }: { datasets: Dataset[] }) {
  if (!datasets.length) return <p className="text-sm text-muted-foreground">No accepted datasets yet.</p>;
  return (
    <Table><THead><tr><TH>Dataset</TH><TH>Kind</TH><TH>Period</TH><TH>Contains</TH><TH className="text-right">Accounts</TH><TH className="text-right">Runs</TH></tr></THead>
      <TBody>{datasets.map((d) => (
        <TR key={d.id}><TD className="font-medium">{d.label}<div className="text-xs text-muted-foreground">{d.source === "gl_entries" ? `${d.entry_count} G/L entries` : "Trial balance"}{d.dimensions.length ? ` · dimensions: ${d.dimensions.join(", ")}` : ""}</div></TD>
          <TD><Badge tone={d.kind === "budget" ? "info" : "neutral"}>{d.kind}</Badge></TD><TD className="whitespace-nowrap">{d.period_start} to {d.period_end}</TD>
          <TD className="text-xs">{[d.has_opening && "opening", d.has_movements && "movements", d.has_closing && "closing"].filter(Boolean).join(", ")}</TD>
          <TD className="text-right">{d.account_count}</TD><TD className="text-right">{d.run_count}</TD></TR>))}</TBody></Table>);
}

export function ImportsPage() {
  const [tab, setTab] = useState<"imports" | "datasets">("imports");
  const types = useQuery({ queryKey: ["fr-import-types"], queryFn: () => api.get<ImportType[]>(`${FR_API}/import-types`) });
  const imports = useQuery({ queryKey: ["fr-imports"], queryFn: () => api.get<Page<FrImport>>(`${FR_API}/imports?limit=100`) });
  const datasets = useQuery({ queryKey: ["fr-datasets"], queryFn: () => api.get<Dataset[]>(`${FR_API}/datasets`) });
  return (
    <div className="space-y-6">
      <PageHeader title="Data imports" description="Upload, map and validate the chart of accounts, trial balances, budgets, G/L entries, the fixed asset register and the loan portfolio." />
      <Can perm={FR.IMPORT}>{types.data ? <UploadCard types={types.data} datasets={datasets.data ?? []} /> : <Spinner />}</Can>
      <Tabs label="Imports" value={tab} onChange={setTab} tabs={[["imports", "Imports"], ["datasets", "Accepted datasets"]]} />
      {tab === "imports" && <Card><CardContent className="pt-4">
        {imports.isLoading && <Spinner />}{imports.isError && <ErrorState error={imports.error} />}
        {imports.data && !imports.data.items.length && <EmptyState icon={FileUp} title="Nothing imported yet">Start with the chart of accounts, then a trial balance.</EmptyState>}
        {!!imports.data?.items.length && <Table>
          <THead><tr><TH>File</TH><TH>Type</TH><TH>Period</TH><TH>Status</TH><TH>Checks</TH><TH>Uploaded</TH></tr></THead>
          <TBody>{imports.data.items.map((b) => (
            <TR key={b.id}><TD><Link className="font-medium text-primary hover:underline" to={frPath(`/imports/${b.id}`)}>{b.file.name}</Link></TD>
              <TD>{KIND_LABEL[b.kind]}{b.context.dataset_kind === "budget" && " (budget)"}</TD>
              <TD className="whitespace-nowrap text-xs">{b.context.period_start ? `${b.context.period_start} to ${b.context.period_end}` : (b.context.as_at as string) ?? "—"}</TD>
              <TD><Badge tone={STATUS_BADGE[b.status].tone}>{STATUS_BADGE[b.status].label}</Badge></TD>
              <TD className="text-xs">{b.error_count != null ? `${b.error_count} errors, ${b.warning_count} warnings` : "—"}</TD>
              <TD className="text-xs">{formatDateTime(b.created_at)}<br />{b.created_by}</TD></TR>))}</TBody>
        </Table>}
      </CardContent></Card>}
      {tab === "datasets" && <Card><CardContent className="pt-4">{datasets.isLoading ? <Spinner /> : <DatasetsTable datasets={datasets.data ?? []} />}</CardContent></Card>}
    </div>);
}
