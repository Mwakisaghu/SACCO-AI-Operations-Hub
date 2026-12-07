import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Download, Pencil, Trash2 } from "lucide-react";
import { Fragment, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ConfirmDialog, ErrorState, PageHeader } from "@/components/common";
import { MappingEditor, mappingProblems } from "@/components/ingestion/MappingEditor";
import { ValidationReport } from "@/components/ingestion/ValidationReport";
import {
  Alert, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Field, Input, Spinner, Table, TBody, TD,
  TH, THead, TR,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { BR, PERM, type ImportDetail, type ImportRow, type MappingConfig, type Page, type TargetSchema } from "@/lib/types";
import { cn, formatDate, formatDateTime, formatMoney } from "@/lib/utils";
import { BR_API, brPath } from "../api";
import { StatementPanel } from "../components/StatementPanel";
import { KIND_LABEL, STATUS_BADGE } from "./ImportCentrePage";

const ROW_TABS = ["all", "rejected", "warning", "valid", "skipped"] as const;
const ROW_TONE = { valid: "success", warning: "warning", rejected: "danger", skipped: "neutral" } as const;

function Balances({ b }: { b: ImportDetail }) {
  const s = b.summary;
  if (!s || s.total_debits === undefined) return null;
  const cur = b.context.currency;
  const items = [
    ["Opening balance", s.opening_balance], [b.kind === "bank_statement" ? "Credits (money in)" : "Debits (increase)", b.kind === "bank_statement" ? s.total_credits : s.total_debits],
    [b.kind === "bank_statement" ? "Debits (money out)" : "Credits (decrease)", b.kind === "bank_statement" ? s.total_debits : s.total_credits],
    ["Closing balance", s.closing_balance],
  ] as const;
  return (
    <div className="grid gap-3 sm:grid-cols-4">
      {items.map(([label, v]) => (
        <Card key={label}><CardContent className="py-3">
          <p className="text-xs text-muted-foreground">{label}</p>
          <p className="num mt-0.5 text-lg font-semibold">{formatMoney(v ?? null, cur)}</p>
        </CardContent></Card>
      ))}
    </div>
  );
}

function MappingPanel({ b, onDone }: { b: ImportDetail; onDone: () => void }) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const schemas = useQuery({ queryKey: ["ingestion-schemas"], queryFn: () => api.get<TargetSchema[]>("/api/v1/ingestion/schemas") });
  const [cfg, setCfg] = useState<MappingConfig>(b.mapping ?? b.suggested_mapping!);
  const [saveMode, setSaveMode] = useState<"none" | "new" | "version">(b.profile ? "none" : "new");
  const [name, setName] = useState(b.profile?.name ?? `${b.context.bank_name} ${KIND_LABEL[b.kind].toLowerCase()}`);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const schema = schemas.data?.find((s) => s.code === b.target_schema);
  if (!schema) return <Card><Spinner /></Card>;
  const problems = mappingProblems(cfg, schema, b.table.headers);
  const canSave = can(PERM.MAPPING_MANAGE);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Map columns</CardTitle>
        <CardDescription>
          Tell the system which column holds each standard field. {b.profile ? `Currently using profile "${b.profile.name}" v${b.profile.version}.` : "Save the mapping as a profile so files with the same layout are mapped automatically next time."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        {b.table.preamble.length > 0 && (
          <div className="rounded-md bg-muted/60 px-3 py-2 text-xs text-muted-foreground">
            <p className="mb-1 font-medium text-foreground">Text above the header row</p>
            {b.table.preamble.slice(0, 6).map((l, i) => <p key={i} className="truncate">{l}</p>)}
          </div>
        )}
        <MappingEditor schema={schema} headers={b.table.headers} value={cfg} onChange={setCfg} preview={b.preview} sheetNames={b.table.sheet_names} />
        {canSave && (
          <div className="space-y-3 rounded-md border border-border p-4">
            <p className="text-sm font-medium">Reusable profile</p>
            <div className="flex flex-wrap gap-4 text-sm">
              <label className="flex items-center gap-2"><input type="radio" checked={saveMode === "new"} onChange={() => setSaveMode("new")} />Save as a new profile</label>
              {b.profile && <label className="flex items-center gap-2"><input type="radio" checked={saveMode === "version"} onChange={() => setSaveMode("version")} />Save as version {b.profile.version + 1} of “{b.profile.name}”</label>}
              <label className="flex items-center gap-2"><input type="radio" checked={saveMode === "none"} onChange={() => setSaveMode("none")} />Use for this file only</label>
            </div>
            {saveMode === "new" && <Field label="Profile name" htmlFor="pname"><Input id="pname" value={name} onChange={(e) => setName(e.target.value)} /></Field>}
            {saveMode === "version" && <Field label="What changed? (recorded)" htmlFor="pnote"><Input id="pnote" value={note} onChange={(e) => setNote(e.target.value)} /></Field>}
          </div>
        )}
        {error && <Alert tone="danger">{error}</Alert>}
        <div className="flex justify-end gap-2">
          {b.mapping && <Button variant="outline" onClick={onDone}>Cancel</Button>}
          <Button loading={busy} disabled={problems.length > 0 || (saveMode === "new" && name.trim().length < 2) || (saveMode === "version" && note.trim().length < 3)}
            onClick={async () => {
              setBusy(true); setError(null);
              try {
                await api.post(`${BR_API}/imports/${b.id}/mapping`, {
                  config: cfg,
                  save_as: canSave && saveMode === "new" ? name.trim() : null,
                  update_profile_key: canSave && saveMode === "version" ? b.profile?.profile_key : null,
                  note: saveMode === "version" ? note.trim() : null,
                });
                await qc.invalidateQueries({ queryKey: ["import", b.id] });
                await qc.invalidateQueries({ queryKey: ["import-rows", b.id] });
                onDone();
              } catch (e) { setError(e instanceof ApiError ? e.message : "Validation failed"); } finally { setBusy(false); }
            }}>Validate file</Button>
        </div>
      </CardContent>
    </Card>
  );
}

function RowsTable({ b, focus }: { b: ImportDetail; focus: number[] | null }) {
  const [tab, setTab] = useState<(typeof ROW_TABS)[number]>(b.summary?.rejected ? "rejected" : "all");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const limit = 100;
  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset), ...(tab !== "all" && { status: tab }) });
  const rows = useQuery({ queryKey: ["import-rows", b.id, qs.toString()], queryFn: () => api.get<Page<ImportRow>>(`${BR_API}/imports/${b.id}/rows?${qs}`) });
  const dateKey = b.kind === "bank_statement" ? "transaction_date" : "posting_date";
  const refKey = b.kind === "bank_statement" ? "reference" : "document_no";
  const counts = b.summary;
  const visible = focus ? rows.data?.items.filter((r) => focus.includes(r.row_number)) : rows.data?.items;

  return (
    <Card>
      <div className="flex flex-wrap items-center gap-1 border-b border-border px-4 py-3" role="tablist">
        {ROW_TABS.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => { setTab(t); setOffset(0); }}
            className={cn("rounded-md px-3 py-1.5 text-sm", tab === t ? "bg-accent font-medium text-primary" : "text-muted-foreground hover:bg-muted")}>
            {t === "all" ? "All rows" : t[0].toUpperCase() + t.slice(1)}{counts && t !== "all" ? ` (${counts[t as "valid"]})` : ""}
          </button>
        ))}
        {focus && <Badge tone="info" className="ml-2">Showing rows from the selected check on this page</Badge>}
      </div>
      {rows.isLoading ? <Spinner /> : rows.isError ? <div className="p-4"><ErrorState error={rows.error} /></div> : (
        <Table>
          <THead><tr><TH className="w-16">Row</TH><TH>Status</TH><TH>Date</TH><TH>Reference</TH><TH>Description</TH><TH className="text-right">Debit</TH><TH className="text-right">Credit</TH><TH className="text-right">Signed</TH><TH>Issues</TH></tr></THead>
          <TBody>{visible?.map((r) => (
            <Fragment key={r.id}>
              <TR className="cursor-pointer" onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
                <TD className="num text-xs text-muted-foreground">{r.row_number}</TD>
                <TD><Badge tone={ROW_TONE[r.status]}>{r.status}</Badge></TD>
                <TD className="whitespace-nowrap text-sm">{r.normalised[dateKey] ?? "—"}</TD>
                <TD className="text-sm">{r.normalised[refKey] ?? "—"}</TD>
                <TD className="max-w-xs truncate text-sm">{r.normalised.description ?? Object.values(r.raw).join(" · ")}</TD>
                <TD className="num text-right text-sm">{r.normalised.debit && r.normalised.debit !== "0.00" ? formatMoney(r.normalised.debit) : ""}</TD>
                <TD className="num text-right text-sm">{r.normalised.credit && r.normalised.credit !== "0.00" ? formatMoney(r.normalised.credit) : ""}</TD>
                <TD className="num text-right text-sm">{formatMoney(r.normalised.signed_amount ?? null)}</TD>
                <TD className="max-w-sm text-xs">{r.issues.map((i, k) => (
                  <p key={k} className={cn(i.level === "error" ? "text-destructive" : i.level === "warning" ? "text-warning" : "text-muted-foreground")}>{i.message}</p>
                ))}</TD>
              </TR>
              {open === r.id && (
                <tr><td colSpan={9} className="bg-muted/40 px-4 py-3">
                  <div className="grid gap-4 md:grid-cols-2 text-xs">
                    <div><p className="mb-1 font-semibold">Original values (as in the file)</p><pre className="whitespace-pre-wrap">{JSON.stringify(r.raw, null, 2)}</pre></div>
                    <div><p className="mb-1 font-semibold">Normalised values</p><pre className="whitespace-pre-wrap">{JSON.stringify(r.normalised, null, 2)}</pre></div>
                  </div>
                </td></tr>
              )}
            </Fragment>
          ))}</TBody>
        </Table>
      )}
      <div className="flex items-center justify-between border-t border-border px-4 py-3 text-sm">
        <span className="text-muted-foreground">{rows.data ? `${rows.data.total} row(s)` : ""}</span>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>Previous</Button>
          <Button variant="outline" size="sm" disabled={!rows.data || offset + limit >= rows.data.total} onClick={() => setOffset(offset + limit)}>Next</Button>
        </div>
      </div>
    </Card>
  );
}

export function ImportDetailPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["import", id], queryFn: () => api.get<ImportDetail>(`${BR_API}/imports/${id}`) });
  const [editing, setEditing] = useState(false);
  const [discarding, setDiscarding] = useState(false);
  const [accepting, setAccepting] = useState(false);
  const [focus, setFocus] = useState<number[] | null>(null);
  const [notice, setNotice] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const b = q.data;
  useEffect(() => { if (b?.status === "needs_mapping") setEditing(true); }, [b?.status]);

  if (q.isLoading) return <Spinner />;
  if (q.isError || !b) return <ErrorState error={q.error} />;
  const canImport = can(BR.IMPORT);
  const open = b.status === "needs_mapping" || b.status === "validated";
  const st = STATUS_BADGE[b.status];

  return (
    <>
      <Link to={brPath("/imports")} className="mb-3 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" />Import Centre</Link>
      <PageHeader title={b.file.name}
        description={`${KIND_LABEL[b.kind]} · ${b.context.bank_name} ${b.context.account_number} · ${b.context.period_start} to ${b.context.period_end} · uploaded ${formatDateTime(b.created_at)} by ${b.created_by ?? "—"}`}
        actions={<>
          {b.file.purged_at
            ? <span className="text-sm text-muted-foreground">Original file deleted {formatDate(b.file.purged_at)} after the retention period; its rows are kept.</span>
            : <Button variant="outline" onClick={() => api.download(`${BR_API}/imports/${b.id}/file`, b.file.name)}><Download />Original file</Button>}
          {canImport && open && b.mapping && !editing && <Button variant="outline" onClick={() => setEditing(true)}><Pencil />Edit mapping</Button>}
          {canImport && open && <Button variant="outline" onClick={() => setDiscarding(true)}><Trash2 />Discard</Button>}
          {canImport && b.status === "validated" && <Button disabled={!!b.blocking} onClick={() => setAccepting(true)}><CheckCircle2 />Accept import</Button>}
        </>} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Badge tone={st.tone}>{st.label}</Badge>
        {b.profile && <Badge tone="info">Profile: {b.profile.name} v{b.profile.version}</Badge>}
        <Badge>{b.file.format.toUpperCase()} · {(b.file.size / 1024).toFixed(1)} KB</Badge>
        <span className="font-mono text-[11px] text-muted-foreground" title="SHA-256 of the original file">sha256 {b.file.sha256.slice(0, 16)}…</span>
      </div>
      <div className="space-y-6">
        {notice && <Alert tone={notice.tone}>{notice.text}</Alert>}
        {b.status === "accepted" && <Alert tone="success" title="Accepted">Accepted {formatDateTime(b.accepted_at)} by {b.accepted_by}. Its transactions are available for reconciliation.</Alert>}
        {b.status === "discarded" && <Alert tone="warning" title="Discarded">Discarded {formatDateTime(b.discarded_at)} by {b.discarded_by}: {b.discard_reason}</Alert>}
        {editing && canImport && open ? <MappingPanel b={b} onDone={() => setEditing(false)} /> : null}
        {b.status === "needs_mapping" && !canImport && <Alert tone="info">This file is waiting for its columns to be mapped.</Alert>}
        {!editing && <StatementPanel b={b} />}
        {b.report && !editing && <>
          <Balances b={b} />
          <ValidationReport report={b.report} onShowRows={setFocus} />
          <RowsTable b={b} focus={focus} />
        </>}
      </div>
      <ConfirmDialog open={discarding} onOpenChange={setDiscarding} destructive requireReason title="Discard this import?"
        confirmLabel="Discard import" description="The file and its rows are kept for the audit trail but will not be used."
        onConfirm={async (reason) => {
          await api.post(`${BR_API}/imports/${b.id}/discard`, { reason });
          await qc.invalidateQueries({ queryKey: ["import", id] });
          await qc.invalidateQueries({ queryKey: ["imports"] });
        }} />
      <ConfirmDialog open={accepting} onOpenChange={setAccepting} title="Accept this import?" confirmLabel="Accept"
        description={`${(b.summary?.valid ?? 0) + (b.summary?.warning ?? 0)} transactions will be recorded for ${b.context.bank_name} ${b.context.account_number}, ${b.context.period_start} to ${b.context.period_end}. Accepted imports cannot be changed or discarded.`}
        onConfirm={async () => {
          await api.post(`${BR_API}/imports/${b.id}/accept`);
          await qc.invalidateQueries({ queryKey: ["import", id] });
          await qc.invalidateQueries({ queryKey: ["imports"] });
          await qc.invalidateQueries({ queryKey: ["statements"] });
          setNotice({ tone: "success", text: "Import accepted." });
        }} />
    </>
  );
}
