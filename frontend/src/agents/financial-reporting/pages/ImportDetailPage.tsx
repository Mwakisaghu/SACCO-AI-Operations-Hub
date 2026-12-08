import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Can, ConfirmDialog, ErrorState, PageHeader } from "@/components/common";
import { MappingEditor, mappingProblems } from "@/components/ingestion/MappingEditor";
import { ValidationReport } from "@/components/ingestion/ValidationReport";
import { Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Spinner, Table, TBody, TD, TH, THead, TR } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PERM, type ImportRow, type MappingConfig, type Page, type TargetSchema } from "@/lib/types";
import { formatDateTime, formatMoney } from "@/lib/utils";
import { FR_API, frPath } from "../api";
import { KIND_LABEL, Tabs } from "../components/common";
import { FR, type FrImportDetail } from "../types";
import { STATUS_BADGE } from "./ImportsPage";

function Mapping({ b, onDone }: { b: FrImportDetail; onDone: () => void }) {
  const { can } = useAuth();
  const [cfg, setCfg] = useState<MappingConfig>(b.mapping ?? b.suggested_mapping!);
  const [save, setSave] = useState(!b.profile);
  const [name, setName] = useState(b.profile?.name ?? `${KIND_LABEL[b.kind]} layout`);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const schema = { ...b.schema, agent_code: "financial_reporting", default_skip_patterns: [] } as unknown as TargetSchema;
  const problems = mappingProblems(cfg, schema, b.table.headers);
  return (
    <Card>
      <CardHeader><CardTitle>Map columns</CardTitle>
        <CardDescription>Which column holds each field. {b.profile ? `Using the saved layout "${b.profile.name}" v${b.profile.version}.` : "Save the layout so the next export from the same system is mapped automatically."} Amount columns not in the file can stay unmapped: any two of opening balance, movements and closing balance are enough for a trial balance.</CardDescription></CardHeader>
      <CardContent className="space-y-4">
        {b.table.preamble.length > 0 && <div className="rounded-md bg-muted/60 px-3 py-2 text-xs text-muted-foreground"><p className="font-medium text-foreground">Text above the headings</p>{b.table.preamble.slice(0, 5).map((l, i) => <p key={i}>{l}</p>)}</div>}
        <MappingEditor schema={schema} headers={b.table.headers} value={cfg} onChange={setCfg} preview={b.preview} sheetNames={b.table.sheet_names} />
        {can(PERM.MAPPING_MANAGE) && !b.profile && (
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} />Save as a reusable layout</label>
            {save && <Field label="Layout name" htmlFor="pname"><Input id="pname" value={name} onChange={(e) => setName(e.target.value)} maxLength={150} /></Field>}
          </div>)}
        {error && <Alert tone="danger">{error}</Alert>}
        <Button disabled={problems.length > 0} loading={busy} onClick={async () => {
          setBusy(true); setError(null);
          try {
            await api.post(`${FR_API}/imports/${b.id}/mapping`, { config: cfg, save_as: save && !b.profile && can(PERM.MAPPING_MANAGE) ? name : null });
            onDone();
          } catch (e) { setError(e instanceof ApiError ? e.message : "Could not apply the mapping"); } finally { setBusy(false); }
        }}>Apply mapping and validate</Button>
      </CardContent>
    </Card>);
}

function Rows({ id }: { id: string }) {
  const [status, setStatus] = useState("all");
  const q = useQuery({ queryKey: ["fr-import-rows", id, status], queryFn: () => api.get<Page<ImportRow>>(`${FR_API}/imports/${id}/rows?limit=200${status !== "all" ? `&status=${status}` : ""}`) });
  return (
    <Card><CardHeader><CardTitle>Source rows</CardTitle><CardDescription>Every row of the file is kept with its status and reasons, including skipped and rejected rows.</CardDescription></CardHeader>
      <CardContent className="space-y-3">
        <Tabs label="Row status" value={status} onChange={setStatus} tabs={[["all", "All"], ["rejected", "Rejected"], ["warning", "Warnings"], ["valid", "Valid"], ["skipped", "Skipped"]]} />
        {q.isLoading ? <Spinner /> : <div className="max-h-[50vh] overflow-auto"><Table>
          <THead><tr><TH>Row</TH><TH>Status</TH><TH>Values in the file</TH><TH>Issues</TH></tr></THead>
          <TBody>{q.data?.items.map((r) => (
            <TR key={r.id}><TD>{r.row_number}</TD><TD><Badge tone={{ valid: "success", warning: "warning", rejected: "danger", skipped: "neutral" }[r.status] as "success"}>{r.status}</Badge></TD>
              <TD className="font-mono text-xs">{Object.entries(r.raw).map(([k, v]) => `${k}: ${v}`).join(" · ")}</TD>
              <TD className="text-xs">{r.issues.map((i, n) => <p key={n}>{i.message}</p>)}</TD></TR>))}</TBody></Table>
          {q.data && q.data.total > q.data.items.length && <p className="mt-2 text-xs text-muted-foreground">First {q.data.items.length} of {q.data.total} rows.</p>}
        </div>}
      </CardContent></Card>);
}

function Summary({ b }: { b: FrImportDetail }) {
  const s = (b.summary ?? {}) as Record<string, unknown>;
  const totals = (s.totals ?? {}) as Record<string, string>;
  const items: [string, string][] = [];
  for (const k of ["account_count", "entry_count", "asset_count", "loan_count", "mapping_count"]) if (s[k] != null) items.push([k.replace("_count", "s").replace("_", " "), String(s[k])]);
  for (const [k, v] of Object.entries(totals)) items.push([k.replace(/_/g, " "), formatMoney(v)]);
  if (s.gross) items.push(["gross portfolio", formatMoney(String(s.gross))]);
  if (!items.length) return null;
  return <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-4">{items.map(([l, v]) => (
    <div key={l} className="rounded-md border border-border bg-card px-3 py-2"><p className="text-xs capitalize text-muted-foreground">{l}</p><p className="num font-semibold">{v}</p></div>))}</div>;
}

export function ImportDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["fr-import", id], queryFn: () => api.get<FrImportDetail>(`${FR_API}/imports/${id}`) });
  const [discard, setDiscard] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState error={q.error} />;
  const b = q.data!;
  const refresh = async () => { await qc.invalidateQueries({ queryKey: ["fr-import", id] }); await qc.invalidateQueries({ queryKey: ["fr-import-rows", id] }); };
  const ctx = b.context;
  return (
    <div className="space-y-5">
      <Link to={frPath("/imports")} className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />Data imports</Link>
      <PageHeader title={b.file.name} description={`${KIND_LABEL[b.kind]}${ctx.dataset_kind === "budget" ? " (budget)" : ""}${ctx.period_start ? ` · ${ctx.period_start} to ${ctx.period_end}` : ""}${ctx.as_at ? ` · at ${ctx.as_at}` : ""}${ctx.label ? ` · ${ctx.label}` : ""} · uploaded ${formatDateTime(b.created_at)} by ${b.created_by ?? "—"}`}
        actions={<Badge tone={STATUS_BADGE[b.status].tone}>{STATUS_BADGE[b.status].label}</Badge>} />
      {b.file.purged_at && <Alert tone="info">The original file was deleted after the retention period. Its rows and the data created from it are kept.</Alert>}
      {b.status === "discarded" && <Alert tone="info" title="Discarded">{b.discard_reason}</Alert>}
      {result && <Alert tone="success" title="Accepted">The data is ready to use. {result.dataset_id ? <Link className="underline" to={frPath("/runs")}>Create a reporting run</Link> : null}{b.kind === "chart_of_accounts" && <> Next: <Link className="underline" to={frPath("/mapping")}>map the accounts</Link>.</>}</Alert>}
      {b.status === "accepted" && !result && <Alert tone="success">Accepted {formatDateTime(b.accepted_at)} by {b.accepted_by}.</Alert>}
      {(b.status === "needs_mapping" || b.status === "validated") && <Can perm={FR.IMPORT}><Mapping key={b.status} b={b} onDone={refresh} /></Can>}
      {b.report && <Card><CardHeader><CardTitle>Validation</CardTitle><CardDescription>Nothing is accepted while an error remains. Warnings are kept with the data and shown again in reporting runs.</CardDescription></CardHeader>
        <CardContent className="space-y-4"><Summary b={b} /><ValidationReport report={b.report} /></CardContent></Card>}
      {error && <Alert tone="danger">{error}</Alert>}
      {b.status === "validated" && <Can perm={FR.IMPORT}><div className="flex flex-wrap gap-2">
        <Button disabled={!!b.blocking} loading={busy} onClick={async () => {
          setBusy(true); setError(null);
          try { const r = await api.post<{ result: Record<string, unknown> }>(`${FR_API}/imports/${id}/accept`); setResult(r.result); await refresh();
            await qc.invalidateQueries({ queryKey: ["fr-datasets"] }); await qc.invalidateQueries({ queryKey: ["fr-mappings"] }); }
          catch (e) { setError(e instanceof ApiError ? e.message : "Could not accept"); } finally { setBusy(false); }
        }}><CheckCircle2 className="size-4" />Accept</Button>
        <Button variant="outline" onClick={() => setDiscard(true)}><Trash2 className="size-4" />Discard</Button>
        {b.blocking && <span className="self-center text-sm text-destructive">Correct the errors (or the mapping) before accepting.</span>}
      </div></Can>}
      {b.status === "needs_mapping" && <Can perm={FR.IMPORT}><Button variant="outline" onClick={() => setDiscard(true)}><Trash2 className="size-4" />Discard</Button></Can>}
      {b.status !== "needs_mapping" && b.status !== "uploaded" && <Rows id={id} />}
      <ConfirmDialog open={discard} onOpenChange={setDiscard} title="Discard this import?" description="The file and its rows are kept for the audit trail but nothing is created from them." confirmLabel="Discard" destructive requireReason
        onConfirm={async (reason) => { await api.post(`${FR_API}/imports/${id}/discard`, { reason }); await refresh(); }} />
    </div>);
}
